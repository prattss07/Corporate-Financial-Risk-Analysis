from datetime import date

from analytics.data_quality import check_record

TODAY = date(2026, 12, 19)
GOOD = {"sector": "Technology", "period_end": "2026-03-31", "revenue": 1000.0, "ebitda": 300.0,
        "ebit": 250.0, "interest_expense": 10.0, "total_debt": 50.0, "equity": 400.0,
        "current_assets": 500.0, "current_liabilities": 250.0,
        "total_assets": 900.0, "total_liabilities": 500.0}


def test_clean_record_has_no_warnings():
    assert check_record(GOOD, today=TODAY) == []


def test_missing_corporate_figures_are_listed():
    out = check_record({**GOOD, "revenue": None}, today=TODAY)
    assert any("Missing figures" in w and "revenue" in w for w in out)


def test_missing_bank_figures_are_listed():
    bank = {"sector": "Financial Services", "period_end": "2026-03-31", "equity": 100.0}
    out = check_record(bank, today=TODAY)
    assert any("total_assets" in w and "pretax_income" in w for w in out)


def test_old_financials_are_flagged():
    out = check_record({**GOOD, "period_end": "2024-03-31"}, today=TODAY)
    assert any("months old" in w for w in out)


def test_ebit_larger_than_revenue():
    assert any("EBIT is larger" in w for w in check_record({**GOOD, "ebit": 2000.0}, today=TODAY))


def test_ebitda_lower_than_ebit():
    assert any("EBITDA is lower" in w for w in check_record({**GOOD, "ebitda": 100.0}, today=TODAY))


def test_zero_current_liabilities():
    out = check_record({**GOOD, "current_liabilities": 0.0}, today=TODAY)
    assert any("Current liabilities are zero" in w for w in out)


def test_unbalanced_balance_sheet():
    out = check_record({**GOOD, "total_liabilities": 100.0}, today=TODAY)
    assert any("Balance sheet check" in w for w in out)


def test_invalid_period_end():
    out = check_record({**GOOD, "period_end": "not a date"}, today=TODAY)
    assert any("Period end date" in w for w in out)