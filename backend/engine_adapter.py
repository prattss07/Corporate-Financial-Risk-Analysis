import json
import logging
import os
import re
import sys
import threading
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv

from backend.excel_stub import build_workbook
from analytics.bank_metrics import compute_bank_metrics
from analytics.data_quality import check_record

load_dotenv()
logger = logging.getLogger("creditlens")

USE_MOCK = os.getenv("USE_MOCK_ENGINE", "1") == "1"      # ratios, score, flags, Excel
USE_MOCK_RAG = os.getenv("USE_MOCK_RAG", "1") == "1"     # /ask (needs Gemini key + PDFs)

BASE_DIR = Path(__file__).resolve().parent.parent
ENGINE_DIR = BASE_DIR / "engine"
DATA_PATH = ENGINE_DIR / "data" / "companies.json"   # the file Member 1's ingestion.py writes
REPORTS_DIR = ENGINE_DIR / "data" / "reports"


class UnknownTicker(Exception):
    """The ticker is not in companies.json."""


class EngineUnavailable(Exception):
    """A dependency (data file, engine, Gemini, PDF) failed. The message is safe to show users."""


def load_companies() -> dict:
    try:
        with open(DATA_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as error:
        logger.error("Cannot read %s: %s", DATA_PATH, error)
        raise EngineUnavailable(
            "Company data is not available. Run ingestion.py inside engine/ to create it."
        ) from error


def report_available(ticker: str) -> bool:
    """Can /ask answer for this company? Mock mode answers for everyone."""
    return USE_MOCK_RAG or (REPORTS_DIR / f"{ticker}.pdf").exists()


def _use_engine_path():
    # His files use `from ingestion import ...`, so engine/ must be on Python's search path.
    if str(ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(ENGINE_DIR))


def _explain(error: Exception) -> str:
    """Turn a raw engine/Gemini exception into a message that is safe and useful to show."""
    text = str(error).lower()
    if "429" in text or "resource_exhausted" in text or "quota" in text:
        return "The language-model rate limit was reached. Please wait a minute and try again."
    if "api key" in text or "api_key" in text or "401" in text or "403" in text:
        return "The Gemini API key is missing or was not accepted. Check GEMINI_API_KEY in .env."
    if "no text in this pdf" in text or "scanned" in text:
        return "This report has no readable text (it may be a scanned copy)."
    if "timed out" in text or "timeout" in text or "connection" in text or "network" in text:
        return "Could not reach the language-model service. Check your internet connection."
    return "The Q&A engine failed. Check the server log for details."


# ---------- Mock analysis (INFY is based on his real sample, the rest are placeholders) ----------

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


def _enrich(result: dict, record: dict) -> dict:
    """Attach bank metrics and data-quality warnings. A failure here must not break the analysis."""
    try:
        return {
            **result,
            "bank_metrics": compute_bank_metrics(record),
            "data_warnings": check_record(record),
        }
    except Exception:
        logger.exception("Analytics enrichment failed")
        return result


def analyze(ticker: str) -> dict:
    """Return {company, risk_score, ratios, flags, bank_metrics, data_warnings}.
    Raises UnknownTicker or EngineUnavailable."""
    records = load_companies()
    if ticker not in records:
        raise UnknownTicker(ticker)
    record = records[ticker]

    if USE_MOCK:
        return _enrich(_MOCK[ticker], record)

    try:
        _use_engine_path()
        from engine.risk_engine import CreditRiskAnalyzer
        result = CreditRiskAnalyzer(record).analyze()
    except Exception as error:
        logger.exception("Analysis engine failed for %s", ticker)
        raise EngineUnavailable("The analysis engine failed for this company.") from error
    return _enrich(result, record)

# ---------- Q&A ----------

_MOCK_QA = [
    (("lawsuit", "litigation", "legal"),
     "[MOCK ANSWER] The report mentions ongoing legal proceedings, none considered material. [Page 12]",
     [{"label": "Page 12", "page": 12, "quote": "Sample quote about legal proceedings (mock data)."}]),
    (("debt", "borrow", "loan"),
     "[MOCK ANSWER] The company reports borrowings in its liabilities note. [Page 87]",
     [{"label": "Page 87", "page": 87, "quote": "Sample quote about borrowings (mock data)."}]),
    (("risk",),
     "[MOCK ANSWER] The report lists market and regulatory risks. [Page 23]",
     [{"label": "Page 23", "page": 23, "quote": "Sample quote about risk factors (mock data)."}]),
]


def _mock_ask(question: str) -> dict:
    q = question.lower()
    for keywords, answer, citations in _MOCK_QA:
        if any(k in q for k in keywords):
            return {"found": True, "answer": answer, "citations": citations}
    return {"found": False, "answer": None, "citations": []}


def _parse_citations(answer: str) -> list[str]:
    """Pull labels like 'Page 12' / 'News 2' out of [Page 12], [Page 3, 4], [News 2]."""
    labels = []
    for bracket in re.findall(r"\[([^\]]*(?:Page|News)[^\]]*)\]", answer):
        kind = None
        for word, number in re.findall(r"(Page|News)?\s*(\d+)", bracket):
            kind = word or kind
            label = f"{kind} {number}"
            if label not in labels:
                labels.append(label)
    return labels


def _to_ask_response(result: dict) -> dict:
    """Translate Member 1's {question, answer, sources[, evidence]} into our AskResponse shape."""
    answer = (result.get("answer") or "").strip()
    if not answer or answer == "Not Found":
        return {"found": False, "answer": None, "citations": []}
    evidence = {e["label"]: e["text"] for e in result.get("evidence", [])}
    citations = []
    for label in _parse_citations(answer):
        kind, number = label.split()
        citations.append({
            "label": label,
            "page": int(number) if kind == "Page" else None,
            "quote": evidence.get(label),
        })
    return {"found": True, "answer": answer, "citations": citations}


@lru_cache(maxsize=8)
def _build_pipeline(ticker: str):
    """Build and index one pipeline per ticker. Slow the first time (model load + indexing)."""
    _use_engine_path()
    from engine.rag_pipeline import RAGPipeline
    rag = RAGPipeline(ticker)
    rag.index_report()
    return rag


_pipeline_lock = threading.Lock()


def _get_pipeline(ticker: str):
    # One build at a time: a request that timed out may still be indexing in the background.
    with _pipeline_lock:
        return _build_pipeline(ticker)


def ask(ticker: str, question: str) -> dict:
    """Return {found, answer, citations}. Raises UnknownTicker or EngineUnavailable."""
    if ticker not in load_companies():
        raise UnknownTicker(ticker)
    if USE_MOCK_RAG:
        return _mock_ask(question)

    try:
        return _to_ask_response(_get_pipeline(ticker).ask(question))
    except FileNotFoundError as error:
        raise EngineUnavailable(f"No annual report PDF found for {ticker}.") from error
    except Exception as error:
        logger.exception("Q&A engine failed for %s", ticker)
        raise EngineUnavailable(_explain(error)) from error

def raw_ask(ticker: str, question: str) -> dict:
    """Member 1's untranslated output {question, answer, sources[, evidence]}, used by the evaluator.
    It always calls the real pipeline, whatever USE_MOCK_RAG says."""
    if ticker not in load_companies():
        raise UnknownTicker(ticker)
    return _get_pipeline(ticker).ask(question)
# ---------- Excel ----------

def export_excel(ticker: str, analysis: dict, qa_rows: list[dict]) -> bytes:
    """Return the finished .xlsx file as bytes."""
    if USE_MOCK:
        return build_workbook(ticker, analysis, qa_rows)

    try:
        _use_engine_path()
        from engine.exporter import export_brief
        from engine.ingestion import fetch_news

        qa = [{"question": r["question"], "answer": r["answer"] or "Not Found"} for r in qa_rows]
        buffer = BytesIO()
        core = {k: analysis[k] for k in ("company", "risk_score", "ratios", "flags")}
        export_brief(core, buffer, qa=qa, news=fetch_news(analysis["company"]))
        return buffer.getvalue()
    except Exception as error:
        logger.exception("Excel export failed for %s", ticker)
        raise EngineUnavailable("The Excel brief could not be built.") from error