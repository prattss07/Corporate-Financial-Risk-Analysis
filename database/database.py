import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "creditlens.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker      TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    sector      TEXT,
    currency    TEXT,
    period_end  TEXT
);

CREATE TABLE IF NOT EXISTS analysis_runs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id         INTEGER NOT NULL REFERENCES companies(id),
    risk_score         INTEGER CHECK (risk_score IS NULL OR risk_score BETWEEN 0 AND 100),
    ebitda_margin      REAL,
    debt_to_equity     REAL,
    current_ratio      REAL,
    interest_coverage  REAL,
    flags              TEXT NOT NULL DEFAULT '[]',
    created_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS qa_feedback (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id  INTEGER NOT NULL REFERENCES companies(id),
    question    TEXT NOT NULL,
    answer      TEXT,
    citations   TEXT NOT NULL DEFAULT '[]',
    rating      INTEGER NOT NULL CHECK (rating IN (-1, 1)),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_runs_company ON analysis_runs(company_id, id);
"""


@contextmanager
def get_connection():
    """Open a connection, commit on success, roll back on error, always close."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row            # rows behave like dicts
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite ignores foreign keys unless told to
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(SCHEMA)


def upsert_company(record: dict) -> int:
    """Insert the company, or update it if the ticker already exists. Returns its id."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO companies (ticker, name, sector, currency, period_end)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(ticker) DO UPDATE SET
                name = excluded.name,
                sector = excluded.sector,
                currency = excluded.currency,
                period_end = excluded.period_end
            """,
            (record["ticker"], record["company"], record.get("sector"),
             record.get("currency"), record.get("period_end")),
        )
        row = conn.execute(
            "SELECT id FROM companies WHERE ticker = ?", (record["ticker"],)
        ).fetchone()
        return row["id"]


def save_analysis_run(company_id: int, result: dict) -> int:
    """Store one /analyze result. Returns the new run id."""
    ratios = result.get("ratios", {})
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO analysis_runs
                (company_id, risk_score, ebitda_margin, debt_to_equity,
                 current_ratio, interest_coverage, flags)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (company_id, result.get("risk_score"),
             ratios.get("ebitda_margin"), ratios.get("debt_to_equity"),
             ratios.get("current_ratio"), ratios.get("interest_coverage"),
             json.dumps(result.get("flags", []))),
        )
        return cur.lastrowid


def get_history(ticker: str, limit: int = 10) -> list[dict]:
    """Most recent runs first, shaped like the API's HistoryItem schema."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT r.* FROM analysis_runs r
            JOIN companies c ON c.id = r.company_id
            WHERE c.ticker = ?
            ORDER BY r.id DESC
            LIMIT ?
            """,
            (ticker, limit),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "risk_score": r["risk_score"],
            "ratios": {
                "ebitda_margin": r["ebitda_margin"],
                "debt_to_equity": r["debt_to_equity"],
                "current_ratio": r["current_ratio"],
                "interest_coverage": r["interest_coverage"],
            },
            "flags": json.loads(r["flags"]),
        }
        for r in rows
    ]


def add_feedback(ticker: str, question: str, answer: str | None,
                 citations: list, rating: int) -> int:
    """Store a 👍 (+1) or 👎 (-1) on a cited answer. Used by /feedback in Phase 3."""
    with get_connection() as conn:
        row = conn.execute("SELECT id FROM companies WHERE ticker = ?", (ticker,)).fetchone()
        if row is None:
            raise ValueError(f"Unknown ticker: {ticker}")
        cur = conn.execute(
            """
            INSERT INTO qa_feedback (company_id, question, answer, citations, rating)
            VALUES (?, ?, ?, ?, ?)
            """,
            (row["id"], question, answer, json.dumps(citations), rating),
        )
        return cur.lastrowid
def get_feedback(ticker: str, limit: int = 100) -> list[dict]:
    """Rated Q&A for one company, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT f.* FROM qa_feedback f
            JOIN companies c ON c.id = f.company_id
            WHERE c.ticker = ?
            ORDER BY f.id DESC
            LIMIT ?
            """,
            (ticker, limit),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "question": r["question"],
            "answer": r["answer"],
            "citations": json.loads(r["citations"]),
            "rating": r["rating"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
def get_all_feedback(rating: int | None = None, limit: int = 500) -> list[dict]:
    """Rated Q&A across all companies, newest first. Optionally only one rating (+1 or -1)."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT f.*, c.ticker FROM qa_feedback f
            JOIN companies c ON c.id = f.company_id
            WHERE (? IS NULL OR f.rating = ?)
            ORDER BY f.id DESC
            LIMIT ?
            """,
            (rating, rating, limit),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "ticker": r["ticker"],
            "question": r["question"],
            "answer": r["answer"],
            "citations": json.loads(r["citations"]),
            "rating": r["rating"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]