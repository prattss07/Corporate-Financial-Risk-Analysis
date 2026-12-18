from typing import Optional
from pydantic import BaseModel, Field
from typing import Literal, Optional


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
class Citation(BaseModel):
    label: str                     # "Page 12" or "News 2"
    page: Optional[int] = None     # only for report pages
    quote: Optional[str] = None    # supporting passage, if the engine provides it
class AskRequest(BaseModel):
    ticker: str = Field(..., examples=["INFY"])
    question: str = Field(..., min_length=3, max_length=500)


class AskResponse(BaseModel):
    found: bool
    answer: Optional[str] = None
    citations: list[Citation] = []


class FeedbackRequest(BaseModel):
    ticker: str
    question: str = Field(..., min_length=3, max_length=500)
    answer: Optional[str] = None
    citations: list[Citation] = []
    rating: Literal[-1, 1]


class FeedbackResponse(BaseModel):
    id: int
    message: str
class CompanyInfo(BaseModel):
    ticker: str
    company: str
    sector: str
    currency: str
    period_end: str
    report_available: bool = True