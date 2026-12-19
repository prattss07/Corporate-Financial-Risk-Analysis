"""Sanity checks on one company record from companies.json. Returns plain-English warnings."""
from datetime import date, datetime

MAX_AGE_MONTHS = 18   # my choice: statements are normally 3-12 months old after year end

CORPORATE_FIELDS = ["revenue", "ebitda", "ebit", "total_debt", "equity",
                    "current_assets", "current_liabilities"]
FINANCIAL_FIELDS = ["total_assets", "equity", "pretax_income", "net_interest_income"]


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month)


def check_record(record: dict, today: date | None = None,
                 max_age_months: int = MAX_AGE_MONTHS) -> list[str]:
    today = today or date.today()
    warnings = []
    financial = record.get("sector") == "Financial Services"

    # 1. Missing inputs (interest expense is left out: a debt-free company may truly have none)
    required = FINANCIAL_FIELDS if financial else CORPORATE_FIELDS
    missing = [field for field in required if record.get(field) is None]
    if missing:
        warnings.append("Missing figures: " + ", ".join(missing))

    # 2. Checks that only make sense for ordinary companies
    if not financial:
        revenue, ebit, ebitda = record.get("revenue"), record.get("ebit"), record.get("ebitda")
        if revenue is not None and revenue <= 0:
            warnings.append("Revenue is zero or negative")
        if revenue is not None and ebit is not None and ebit > revenue:
            warnings.append("EBIT is larger than revenue")
        if ebit is not None and ebitda is not None and ebitda < ebit:
            warnings.append("EBITDA is lower than EBIT")
        if record.get("current_liabilities") == 0:
            warnings.append("Current liabilities are zero, so the current ratio cannot be computed")
        if record.get("total_debt") is not None and record["total_debt"] < 0:
            warnings.append("Total debt is negative")

    # 3. Balance sheet should roughly balance: assets - liabilities = equity
    assets, liabilities, equity = (record.get(k) for k in ("total_assets", "total_liabilities", "equity"))
    if None not in (assets, liabilities, equity) and assets > 0:
        if abs((assets - liabilities) - equity) > 0.05 * assets:
            warnings.append("Balance sheet check: assets minus liabilities differs from equity "
                            "by more than 5% of assets")

    # 4. Age of the figures
    try:
        period_end = datetime.strptime(record["period_end"], "%Y-%m-%d").date()
    except (KeyError, TypeError, ValueError):
        warnings.append("Period end date is missing or invalid")
    else:
        age = _months_between(period_end, today)
        if age > max_age_months:
            warnings.append(f"Financials are {age} months old (period end {record['period_end']})")

    return warnings