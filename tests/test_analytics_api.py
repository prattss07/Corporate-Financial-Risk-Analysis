from backend import engine_adapter as engine


def test_bank_gets_metrics_object(client):
    body = client.post("/analyze", json={"ticker": "JPM"}).json()
    assert set(body["bank_metrics"]) == {"equity_to_assets", "leverage_multiple",
                                         "pretax_roa", "nii_to_assets"}


def test_non_bank_has_no_bank_metrics(client):
    assert client.post("/analyze", json={"ticker": "INFY"}).json()["bank_metrics"] is None


def test_data_warnings_is_a_list(client):
    assert isinstance(client.post("/analyze", json={"ticker": "INFY"}).json()["data_warnings"], list)


def test_analytics_failure_does_not_break_analysis(client, monkeypatch):
    def boom(record):
        raise RuntimeError("analytics bug")
    monkeypatch.setattr(engine, "compute_bank_metrics", boom)
    r = client.post("/analyze", json={"ticker": "INFY"})
    assert r.status_code == 200
    assert r.json()["bank_metrics"] is None
    assert r.json()["data_warnings"] == []