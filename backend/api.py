import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response

from backend import engine_adapter as engine
from backend.engine_adapter import EngineUnavailable, UnknownTicker
from backend.schemas import (
    AnalyzeRequest, AnalyzeResponse, AskRequest, AskResponse, CompanyInfo,
    FeedbackRequest, FeedbackResponse, HistoryItem,
)
from database import database as db

logger = logging.getLogger("creditlens")

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="CreditLens AI API", version="0.3.0", lifespan=lifespan)


def _not_found(ticker: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"Unknown ticker: {ticker}")

@app.get("/health")
def health():
    return {"status": "ok", "mock_engine": engine.USE_MOCK, "mock_rag": engine.USE_MOCK_RAG}


@app.get("/companies", response_model=list[CompanyInfo])
def list_companies():
    meta = ("ticker", "company", "sector", "currency", "period_end")
    return [
        CompanyInfo(**{k: record[k] for k in meta}, report_available=engine.report_available(ticker))
        for ticker, record in engine.load_companies().items()
    ]


@app.post("/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest):
    try:
        result = engine.analyze(req.ticker)
    except UnknownTicker:
        raise _not_found(req.ticker)

    try:  # audit log must never break the analysis
        record = engine.load_companies()[req.ticker]
        company_id = db.upsert_company(record)
        db.save_analysis_run(company_id, result)
    except Exception:
        logger.exception("Could not save analysis run for %s", req.ticker)

    return AnalyzeResponse(**{**result, "ticker": req.ticker})


@app.get("/history/{ticker}", response_model=list[HistoryItem])
def history(ticker: str, limit: int = 10):
    return db.get_history(ticker, limit)


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    try:
        return engine.ask(req.ticker, req.question)
    except UnknownTicker:
        raise _not_found(req.ticker)
    except EngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))


@app.post("/feedback", response_model=FeedbackResponse)
def feedback(req: FeedbackRequest):
    record = engine.load_companies().get(req.ticker)
    if record is None:
        raise _not_found(req.ticker)

    company_id = db.upsert_company(record)  # makes sure the company row exists
    feedback_id = db.add_feedback(
        req.ticker, req.question, req.answer,
        [c.model_dump() for c in req.citations], req.rating,
    )
    return FeedbackResponse(id=feedback_id, message="Feedback saved")


@app.get("/export/{ticker}")
def export(ticker: str):
    try:
        analysis = engine.analyze(ticker)
    except UnknownTicker:
        raise _not_found(ticker)

    qa_rows = db.get_feedback(ticker)
    content = engine.export_excel(ticker, analysis, qa_rows)
    return Response(
        content=content,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="creditlens_{ticker}.xlsx"'},
    )