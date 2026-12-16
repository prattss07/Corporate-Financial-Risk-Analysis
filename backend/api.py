import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from backend import engine_adapter as engine
from backend.schemas import AnalyzeRequest, AnalyzeResponse, CompanyInfo, HistoryItem
from database import database as db

logger = logging.getLogger("creditlens")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()      # create tables on startup if they don't exist
    yield


app = FastAPI(title="CreditLens AI API", version="0.2.0", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/companies", response_model=list[CompanyInfo])
def list_companies():
    data = engine.load_companies()
    return [CompanyInfo(**{k: v[k] for k in CompanyInfo.model_fields}) for v in data.values()]


@app.post("/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest):
    try:
        result = engine.analyze(req.ticker)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown ticker: {req.ticker}")

    # Save to the audit log. A database problem must not break the analysis itself.
    try:
        record = engine.load_companies()[req.ticker]
        company_id = db.upsert_company(record)
        db.save_analysis_run(company_id, result)
    except Exception:
        logger.exception("Could not save analysis run for %s", req.ticker)

    return AnalyzeResponse(**{**result, "ticker": req.ticker})


@app.get("/history/{ticker}", response_model=list[HistoryItem])
def history(ticker: str, limit: int = 10):
    return db.get_history(ticker, limit)