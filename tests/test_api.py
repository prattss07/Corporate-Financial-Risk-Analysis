from fastapi.testclient import TestClient

from backend.api import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_companies_lists_four():
    r = client.get("/companies")
    assert r.status_code == 200
    assert len(r.json()) == 4


def test_analyze_infy():
    r = client.post("/analyze", json={"ticker": "INFY"})
    assert r.status_code == 200
    assert r.json()["ratios"]["current_ratio"] == 1.98


def test_analyze_jpm_not_rated():
    r = client.post("/analyze", json={"ticker": "JPM"})
    assert r.status_code == 200
    assert r.json()["risk_score"] is None
    assert r.json()["ratios"]["current_ratio"] is None


def test_unknown_ticker():
    assert client.post("/analyze", json={"ticker": "XYZ"}).status_code == 404


def test_missing_ticker():
    assert client.post("/analyze", json={}).status_code == 422