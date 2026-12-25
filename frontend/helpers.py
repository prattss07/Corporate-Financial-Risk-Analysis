import re

RATIO_LABELS = {
    "ebitda_margin": "EBITDA Margin",
    "debt_to_equity": "Debt / Equity",
    "current_ratio": "Current Ratio",
    "interest_coverage": "Interest Coverage",
}

_CITATION = re.compile(r"\[((?:Page|News)[^\]]*)\]")


def fmt_ratio(key: str, value) -> str:
    if value is None:
        return "N/A"
    if key == "ebitda_margin":
        return f"{value:.1%}"
    if key == "interest_coverage":
        return f"{value:.1f}x"
    return f"{value:.2f}"


def risk_band(score):
    """Display-only bands. (label, colour)."""
    if score is None:
        return "Not rated", "#9e9e9e"
    if score < 35:
        return "Low risk", "#2e7d32"
    if score < 65:
        return "Medium risk", "#f9a825"
    return "High risk", "#c62828"


def highlight_citations(text: str) -> str:
    """Escape $ (Streamlit would read it as maths) and colour [Page X] / [News X] tags."""
    text = text.replace("$", "\\$")
    return _CITATION.sub(lambda m: f":blue-background[{m.group(1)}]", text)
BANK_LABELS = {
    "equity_to_assets": "Equity / Assets",
    "leverage_multiple": "Leverage (Assets / Equity)",
    "pretax_roa": "Pre-tax ROA",
    "nii_to_assets": "Net interest income / Assets",
}


def fmt_bank_metric(key: str, value) -> str:
    if value is None:
        return "N/A"
    if key == "leverage_multiple":
        return f"{value:.1f}x"
    return f"{value:.2%}"