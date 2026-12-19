"""Descriptive metrics for banks. They describe a bank; they do NOT produce a risk score.

Banks borrow and lend as their business, so Debt/Equity, Current Ratio and EBITDA Margin
do not fit them. Member 1's engine therefore returns no score for them. These four
metrics use the bank fields that are already in companies.json.
"""


def _ratio(top, bottom):
    if top is None or bottom is None or bottom == 0:
        return None
    return top / bottom


def is_financial(record: dict) -> bool:
    # Same rule as Member 1's risk_engine.py, so both modules agree on what a bank is.
    return record.get("sector") == "Financial Services"

METRIC_NAMES = ("equity_to_assets", "leverage_multiple", "pretax_roa", "nii_to_assets")


def compute_bank_metrics(record: dict):
    """Return a dict of four metrics for a bank, or None if the company is not a bank."""
    if not is_financial(record):
        return None

    assets = record.get("total_assets")
    equity = record.get("equity")

    # Every metric is measured against assets, so missing or non-positive assets is unusable data.
    if assets is None or assets <= 0:
        return {name: None for name in METRIC_NAMES}

    metrics = {
        "equity_to_assets": _ratio(equity, assets),
        # A leverage multiple only makes sense when equity is positive.
        "leverage_multiple": _ratio(assets, equity) if equity is not None and equity > 0 else None,
        "pretax_roa": _ratio(record.get("pretax_income"), assets),
        "nii_to_assets": _ratio(record.get("net_interest_income"), assets),
    }
    return {name: None if value is None else round(value, 4) for name, value in metrics.items()}