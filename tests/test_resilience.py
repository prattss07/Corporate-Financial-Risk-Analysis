import time

from fastapi.testclient import TestClient

from backend import api as backend_api
from backend import engine_adapter as engine
from backend.engine_adapter import EngineUnavailable
from database import database as db


def test_ticker_is_case_insensitive(client):
    r = client.post("/analyze", json={"ticker": " infy "})
    assert r.status_code == 200
    assert r.json()["ticker"] == "INFY"


def test_whitespace_only_question_rejected(client):
    r = client.post("/ask", json={"ticker": "INFY", "question": "      "})
    assert r.status_code == 422


def test_analyze_engine_failure_returns_503(client, monkeypatch):
    def broken(ticker):
        raise EngineUnavailable("The analysis engine failed for this company.")
    monkeypatch.setattr(engine, "analyze", broken)
    r = client.post("/analyze", json={"ticker": "INFY"})
    assert r.status_code == 503
    assert "analysis engine" in r.json()["detail"]


def test_ask_timeout_returns_504(client, monkeypatch):
    monkeypatch.setattr(backend_api, "ASK_TIMEOUT", 0.05)
    monkeypatch.setattr(engine, "ask", lambda ticker, question: time.sleep(0.5))
    r = client.post("/ask", json={"ticker": "INFY", "question": "Any lawsuits?"})
    assert r.status_code == 504


def test_export_survives_feedback_db_failure(client, monkeypatch):
    def broken(ticker, limit=100):
        raise RuntimeError("db down")
    monkeypatch.setattr(db, "get_feedback", broken)
    assert client.get("/export/INFY").status_code == 200


def test_history_db_failure_returns_503(client, monkeypatch):
    def broken(ticker, limit=10):
        raise RuntimeError("db down")
    monkeypatch.setattr(db, "get_history", broken)
    assert client.get("/history/INFY").status_code == 503


def test_missing_company_file_returns_503(client, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "DATA_PATH", tmp_path / "nope.json")
    r = client.get("/companies")
    assert r.status_code == 503
    assert "ingestion" in r.json()["detail"]


def test_unexpected_error_returns_clean_500(tmp_path, monkeypatch):
    def boom():
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(engine, "load_companies", boom)
    with TestClient(backend_api.app, raise_server_exceptions=False) as c:
        r = c.get("/companies")
    assert r.status_code == 500
    assert r.json() == {"detail": "Something went wrong on the server."}
    assert "secret" not in r.text     # internals never reach the user