import pytest

from database import database as db

INFY = {"ticker": "INFY", "company": "Infosys", "sector": "Technology",
        "currency": "USD", "period_end": "2026-03-31"}


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()


def test_upsert_company_is_idempotent():
    first = db.upsert_company(INFY)
    second = db.upsert_company(INFY)
    assert first == second          # same company, not a duplicate row


def test_history_newest_first_and_nulls_survive():
    cid = db.upsert_company(INFY)
    db.save_analysis_run(cid, {"risk_score": 35, "ratios": {"current_ratio": 1.98}, "flags": ["a"]})
    db.save_analysis_run(cid, {"risk_score": None, "ratios": {}, "flags": []})
    history = db.get_history("INFY")
    assert len(history) == 2
    assert history[0]["risk_score"] is None          # newest first
    assert history[1]["ratios"]["current_ratio"] == 1.98
    assert history[1]["flags"] == ["a"]


def test_feedback_rejects_bad_rating():
    db.upsert_company(INFY)
    with pytest.raises(Exception):
        db.add_feedback("INFY", "Q?", "A", [], rating=5)


def test_feedback_unknown_ticker():
    with pytest.raises(ValueError):
        db.add_feedback("NOPE", "Q?", "A", [], rating=1)


def test_feedback_saved():
    db.upsert_company(INFY)
    assert db.add_feedback("INFY", "Q?", "A", [{"page": 3, "quote": "x"}], rating=1) == 1