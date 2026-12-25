import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from backend import engine_adapter as engine
from backend.engine_adapter import EngineUnavailable, UnknownTicker
from backend.schemas import (
    AnalyzeRequest, AnalyzeResponse, AskRequest, AskResponse, CompanyInfo,
    ErrorResponse, FeedbackRequest, FeedbackResponse, HistoryItem,
)
from database import database as db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("creditlens")

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ASK_TIMEOUT = float(os.getenv("ASK_TIMEOUT", "90"))   # seconds; the dashboard waits 120
_ask_pool = ThreadPoolExecutor(max_workers=2)

NOT_FOUND = {404: {"model": ErrorResponse, "description": "Unknown ticker"}}
UNAVAILABLE = {503: {"model": ErrorResponse, "description": "Engine, data or database unavailable"}}
TIMEOUT = {504: {"model": ErrorResponse, "description": "The engine took too long to answer"}}


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="CreditLens AI API",
    version="0.5.0",
    description="Corporate credit risk ratios, a citation-grounded Q&A over annual reports, "
                "an audit history and an Excel credit brief.",
    lifespan=lifespan,
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    logger.info("%s %s -> %s (%.0f ms)", request.method, request.url.path,
                response.status_code, (time.perf_counter() - start) * 1000)
    return response


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    # Full details go to the log only. Users never see stack traces or file paths.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server."})


def _not_found(ticker: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"Unknown ticker: {ticker}")


@app.get("/health", tags=["System"], summary="Is the API alive, and which engines are mocked?")
def health():
    return {"status": "ok", "mock_engine": engine.USE_MOCK, "mock_rag": engine.USE_MOCK_RAG}


@app.get("/companies", response_model=list[CompanyInfo], tags=["Companies"],
         summary="List the companies that can be analysed", responses=UNAVAILABLE)
def list_companies():
    try:
        records = engine.load_companies()
    except EngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))
    meta = ("ticker", "company", "sector", "currency", "period_end")
    return [
        CompanyInfo(**{k: record[k] for k in meta}, report_available=engine.report_available(ticker))
        for ticker, record in records.items()
    ]


@app.post("/analyze", response_model=AnalyzeResponse, tags=["Analysis"],
          summary="Compute ratios, risk score and flags", responses={**NOT_FOUND, **UNAVAILABLE})
def analyze(req: AnalyzeRequest):
    try:
        result = engine.analyze(req.ticker)
    except UnknownTicker:
        raise _not_found(req.ticker)
    except EngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))

    try:  # the audit log must never break the analysis
        record = engine.load_companies()[req.ticker]
        company_id = db.upsert_company(record)
        db.save_analysis_run(company_id, result)
    except Exception:
        logger.exception("Could not save analysis run for %s", req.ticker)

    return AnalyzeResponse(**{**result, "ticker": req.ticker})


@app.get("/history/{ticker}", response_model=list[HistoryItem], tags=["Analysis"],
         summary="Past analysis runs, newest first", responses=UNAVAILABLE)
def history(ticker: str, limit: int = Query(10, ge=1, le=100)):
    try:
        return db.get_history(ticker.strip().upper(), limit)
    except Exception:
        logger.exception("Could not read history for %s", ticker)
        raise HTTPException(status_code=503, detail="History is temporarily unavailable.")


@app.post("/ask", response_model=AskResponse, tags=["Q&A"],
          summary="Ask a question answered only from the report and news",
          responses={**NOT_FOUND, **UNAVAILABLE, **TIMEOUT})
def ask(req: AskRequest):
    future = _ask_pool.submit(engine.ask, req.ticker, req.question)
    try:
        return future.result(timeout=ASK_TIMEOUT)
    except FutureTimeout:
        raise HTTPException(status_code=504,
                            detail="The question took too long to answer. Please try again.")
    except UnknownTicker:
        raise _not_found(req.ticker)
    except EngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))


@app.post("/feedback", response_model=FeedbackResponse, tags=["Q&A"],
          summary="Rate an answer: +1 helpful, -1 not helpful", responses={**NOT_FOUND, **UNAVAILABLE})
def feedback(req: FeedbackRequest):
    try:
        record = engine.load_companies().get(req.ticker)
    except EngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))
    if record is None:
        raise _not_found(req.ticker)

    try:
        db.upsert_company(record)  # make sure the company row exists
        feedback_id = db.add_feedback(
            req.ticker, req.question, req.answer,
            [c.model_dump() for c in req.citations], req.rating,
        )
    except Exception:
        logger.exception("Could not save feedback for %s", req.ticker)
        raise HTTPException(status_code=503, detail="Feedback could not be saved right now.")
    return FeedbackResponse(id=feedback_id, message="Feedback saved")


@app.get("/export/{ticker}", tags=["Export"], summary="Download the Excel credit brief",
         responses={**NOT_FOUND, **UNAVAILABLE,
                    200: {"content": {XLSX_MIME: {}}, "description": "The .xlsx file"}})
def export(ticker: str):
    ticker = ticker.strip().upper()
    try:
        analysis = engine.analyze(ticker)
    except UnknownTicker:
        raise _not_found(ticker)
    except EngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))

    try:
        qa_rows = db.get_feedback(ticker)
    except Exception:  # export still works, just without the rated Q&A
        logger.exception("Could not read feedback for %s", ticker)
        qa_rows = []

    try:
        content = engine.export_excel(ticker, analysis, qa_rows)
    except EngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))

    return Response(
        content=content,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="creditlens_{ticker}.xlsx"'},
    )