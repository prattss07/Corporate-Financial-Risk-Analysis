from fastapi import FastAPI, HTTPException

from backend import engine_adapter as engine
from backend.schemas import AnalyzeRequest, AnalyzeResponse, CompanyInfo

app = FastAPI(title="CreditLens AI API", version="0.1.0")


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
    return AnalyzeResponse(**{**result, "ticker": req.ticker})