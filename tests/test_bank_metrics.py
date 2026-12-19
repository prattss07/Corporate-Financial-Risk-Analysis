from analytics.bank_metrics import compute_bank_metrics

BANK = {"sector": "Financial Services", "equity": 100.0, "total_assets": 1000.0,
        "pretax_income": 12.0, "net_interest_income": 25.0}


def test_non_financial_company_returns_none():
    assert compute_bank_metrics({"sector": "Technology", "equity": 5, "total_assets": 10}) is None


def test_bank_metric_values():
    assert compute_bank_metrics(BANK) == {
        "equity_to_assets": 0.1, "leverage_multiple": 10.0,
        "pretax_roa": 0.012, "nii_to_assets": 0.025,
    }


def test_missing_figures_become_none():
    m = compute_bank_metrics({"sector": "Financial Services", "equity": None, "total_assets": 1000.0})
    assert m["equity_to_assets"] is None
    assert m["leverage_multiple"] is None


def test_non_positive_equity_has_no_leverage_multiple():
    m = compute_bank_metrics({**BANK, "equity": -5.0})
    assert m["leverage_multiple"] is None
    assert m["equity_to_assets"] == -0.005


def test_zero_assets_gives_all_none():
    m = compute_bank_metrics({**BANK, "total_assets": 0})
    assert all(value is None for value in m.values())