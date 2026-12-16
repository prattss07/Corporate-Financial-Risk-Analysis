from typing import Optional
from pydantic import BaseModel, Field


class Ratios(BaseModel):
    ebitda_margin: Optional[float] = None
    debt_to_equity: Optional[float] = None
    current_ratio: Optional[float] = None
    interest_coverage: Optional[float] = None


class AnalyzeRequest(BaseModel):
    ticker: str = Field(..., examples=["INFY"])


class AnalyzeResponse(BaseModel):
    company: str
    ticker: Optional[str] = None
    risk_score: Optional[int] = Field(default=None, ge=0, le=100)
    ratios: Ratios
    flags: list[str] = []


class CompanyInfo(BaseModel):
    ticker: str
    company: str
    sector: str
    currency: str
    period_end: str
class HistoryItem(BaseModel):
    id: int
    created_at: str
    risk_score: Optional[int] = None
    ratios: Ratios
    flags: list[str] = []