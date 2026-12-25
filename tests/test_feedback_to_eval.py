import csv

import pytest

from analytics.feedback_to_eval import build_candidates, existing_questions, FIELDS
from analytics.io_utils import csv_safe, write_csv
from database import database as db

INFY = {"ticker": "INFY", "company": "Infosys", "sector": "Technology",
        "currency": "USD", "period_end": "2026-03-31"}


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()


def test_get_all_feedback_filters_by_rating_and_includes_ticker():
    db.upsert_company(INFY)
    db.add_feedback("INFY", "Q1?", "A", [], 1)
    db.add_feedback("INFY", "Q2?", None, [{"label": "Page 3", "page": 3}], -1)
    negative = db.get_all_feedback(rating=-1)
    assert [r["question"] for r in negative] == ["Q2?"]
    assert negative[0]["ticker"] == "INFY"
    assert len(db.get_all_feedback()) == 2


def _row(question, answer="An answer", created="2026-12-19 10:00:00", ticker="INFY"):
    return {"ticker": ticker, "question": question, "answer": answer,
            "citations": [{"label": "Page 3", "page": 3, "quote": None}], "created_at": created}


def test_build_candidates_skips_known_and_duplicate_questions():
    rows = [_row("What is X?"), _row("  what IS x? "), _row("Already here?")]
    known = {("INFY", "already here?")}
    out = build_candidates(rows, known)
    assert [c["question"] for c in out] == ["What is X?"]
    c = out[0]
    assert c["expected_keywords"] == "" and c["expected_page"] == "" and c["answerable"] == ""
    assert c["citations_given"] == "Page 3"


def test_refused_answers_are_shown_as_not_found():
    assert build_candidates([_row("Q?", answer=None)], set())[0]["answer_given"] == "Not Found"


def test_existing_questions_reads_sheet_and_tolerates_missing_file(tmp_path):
    sheet = tmp_path / "s.csv"
    sheet.write_text("ticker,question\njpm,What is  CET1?\n", encoding="utf-8")
    assert existing_questions(sheet) == {("JPM", "what is cet1?")}
    assert existing_questions(tmp_path / "missing.csv") == set()


def test_csv_output_neutralises_formulas(tmp_path):
    candidates = build_candidates([_row("=HYPERLINK(\"http://evil\")", answer="+cmd|calc")], set())
    path = write_csv(tmp_path / "out.csv", FIELDS, candidates)
    with open(path, newline="", encoding="utf-8-sig") as f:
        row = next(csv.DictReader(f))
    assert row["question"].startswith("'=")
    assert row["answer_given"].startswith("'+")


def test_csv_safe_leaves_normal_text_alone():
    assert csv_safe("Revenue rose") == "Revenue rose"
    assert csv_safe(5) == 5