import json
import importlib
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

USE_MOCK = os.getenv("USE_MOCK_ENGINE", "1") == "1"
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = BASE_DIR / "data" / "companies.json"
ENGINE_DIR = BASE_DIR / "engine"


def load_companies() -> dict:
    with open(DATA_PATH, encoding="utf-8") as f:
        return json.load(f)


# Fake results in Member 1's exact output shape.
# Only INFY comes from his real sample; the other numbers are placeholders.
_MOCK = {
    "INFY": {
        "company": "Infosys",
        "risk_score": 35,
        "ratios": {"ebitda_margin": 0.25, "debt_to_equity": 0.10,
                   "current_ratio": 1.98, "interest_coverage": 96.87},
        "flags": ["Example risk flag"],
    },
    "JPM": {
        "company": "JPMorgan Chase",
        "risk_score": None,
        "ratios": {"ebitda_margin": None, "debt_to_equity": None,
                   "current_ratio": None, "interest_coverage": None},
        "flags": ["Financial company: no score. Assess with capital adequacy and "
                  "asset quality figures from the annual report."],
    },
    "AAPL": {
        "company": "Apple",
        "risk_score": 28,
        "ratios": {"ebitda_margin": 0.33, "debt_to_equity": 1.5,
                   "current_ratio": 0.9, "interest_coverage": 29.0},
        "flags": ["Liquidity risk (Current Ratio below 1)"],
    },
    "TATASTEEL.NS": {
        "company": "Tata Steel",
        "risk_score": 68,
        "ratios": {"ebitda_margin": 0.12, "debt_to_equity": 1.1,
                   "current_ratio": 0.8, "interest_coverage": 2.4},
        "flags": ["Low interest coverage (below 2.5x)",
                  "Liquidity risk (Current Ratio below 1)"],
    },
}


def analyze(ticker: str) -> dict:
    """Return {company, risk_score, ratios, flags}. Raises KeyError for unknown tickers."""
    records = load_companies()
    if ticker not in records:
        raise KeyError(ticker)

    if USE_MOCK:
        return _MOCK[ticker]

    # Real engine. His files use `from ingestion import ...`, so we add the
    # engine/ folder to Python's search path instead of editing his code.
    if str(ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(ENGINE_DIR))
    risk_engine = importlib.import_module("risk_engine")

    return risk_engine.CreditRiskAnalyzer(records[ticker]).analyze()