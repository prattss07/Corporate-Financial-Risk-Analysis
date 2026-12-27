from io import BytesIO
from openpyxl import load_workbook
def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["mock_engine"] is True and body["mock_rag"] is True
def test_companies_report_available_in_mock_mode(client):
    assert all(c["report_available"] for c in client.get("/companies").json())


def test_companies_lists_four(client):
    r = client.get("/companies")
    assert r.status_code == 200
    assert len(r.json()) == 4


def test_analyze_infy(client):
    r = client.post("/analyze", json={"ticker": "INFY"})
    assert r.status_code == 200
    assert r.json()["ratios"]["current_ratio"] == 1.98


def test_analyze_jpm_not_rated(client):
    r = client.post("/analyze", json={"ticker": "JPM"})
    assert r.status_code == 200
    assert r.json()["risk_score"] is None
    assert r.json()["ratios"]["current_ratio"] is None


def test_unknown_ticker(client):
    assert client.post("/analyze", json={"ticker": "XYZ"}).status_code == 404


def test_missing_ticker(client):
    assert client.post("/analyze", json={}).status_code == 422
def test_ask_found(client):
    r = client.post("/ask", json={"ticker": "INFY", "question": "Any lawsuits?"})
    assert r.status_code == 200
    body = r.json()
    assert body["found"] is True
    assert body["citations"][0]["page"] == 12


def test_ask_not_found_has_no_answer(client):
    r = client.post("/ask", json={"ticker": "INFY", "question": "What is the CEO's favourite colour?"})
    assert r.status_code == 200
    assert r.json() == {"found": False, "answer": None, "citations": []}


def test_ask_unknown_ticker(client):
    assert client.post("/ask", json={"ticker": "XYZ", "question": "Any lawsuits?"}).status_code == 404


def test_ask_question_too_short(client):
    assert client.post("/ask", json={"ticker": "INFY", "question": "?"}).status_code == 422


def _feedback(rating=1, question="Any lawsuits?"):
    return {"ticker": "INFY", "question": question, "answer": "Some answer",
                        "citations": [{"label": "Page 12", "page": 12, "quote": "Some quote"}], "rating": rating}


def test_feedback_saved(client):
    r = client.post("/feedback", json=_feedback())
    assert r.status_code == 200
    assert r.json()["id"] == 1


def test_feedback_rejects_bad_rating(client):
    assert client.post("/feedback", json=_feedback(rating=5)).status_code == 422


def test_feedback_unknown_ticker(client):
    body = _feedback()
    body["ticker"] = "XYZ"
    assert client.post("/feedback", json=body).status_code == 404


def test_export_is_a_valid_excel_file(client):
    r = client.get("/export/INFY")
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    assert "creditlens_INFY.xlsx" in r.headers["content-disposition"]
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Ratios", "Financials", "Cited Q&A", "Notes"]


def test_export_unknown_ticker(client):
    assert client.get("/export/XYZ").status_code == 404


def test_export_contains_feedback_and_blocks_formula_injection(client):
    client.post("/feedback", json=_feedback(question="=1+1"))
    wb = load_workbook(BytesIO(client.get("/export/INFY").content))
    cell = wb["Cited Q&A"]["A2"]
    assert cell.value == "=1+1"
    assert cell.data_type == "s"   # stored as text, not as a formula