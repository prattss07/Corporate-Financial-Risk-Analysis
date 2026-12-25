from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints

# Input cleaning: trim spaces, upper-case tickers, then check the length.
Ticker = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True,
                                          min_length=1, max_length=20)]
Question = Annotated[str, StringConstraints(strip_whitespace=True,
                                            min_length=3, max_length=500)]


class Ratios(BaseModel):
    ebitda_margin: Optional[float] = None
    debt_to_equity: Optional[float] = None
    current_ratio: Optional[float] = None
    interest_coverage: Optional[float] = None


class AnalyzeRequest(BaseModel):
    ticker: Ticker = Field(..., examples=["INFY"])


class BankMetrics(BaseModel):
    equity_to_assets: Optional[float] = None
    leverage_multiple: Optional[float] = None
    pretax_roa: Optional[float] = None
    nii_to_assets: Optional[float] = None


class AnalyzeResponse(BaseModel):
    company: str
    ticker: Optional[str] = None
    risk_score: Optional[int] = Field(default=None, ge=0, le=100)
    ratios: Ratios
    flags: list[str] = []
    bank_metrics: Optional[BankMetrics] = None
    data_warnings: list[str] = []
class CompanyInfo(BaseModel):
    ticker: str
    company: str
    sector: str
    currency: str
    period_end: str
    report_available: bool = True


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
    ticker: Ticker = Field(..., examples=["INFY"])
    question: Question


class AskResponse(BaseModel):
    found: bool
    answer: Optional[str] = None
    citations: list[Citation] = []


class FeedbackRequest(BaseModel):
    ticker: Ticker
    question: Question
    answer: Optional[str] = Field(default=None, max_length=5000)
    citations: list[Citation] = Field(default=[], max_length=20)
    rating: Literal[-1, 1]


class FeedbackResponse(BaseModel):
    id: int
    message: str


class ErrorResponse(BaseModel):
    detail: str