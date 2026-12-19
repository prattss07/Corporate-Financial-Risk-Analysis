from frontend.helpers import fmt_bank_metric, fmt_ratio, highlight_citations, risk_band

def test_fmt_ratio():
    assert fmt_ratio("ebitda_margin", 0.25) == "25.0%"
    assert fmt_ratio("interest_coverage", 96.87) == "96.9x"
    assert fmt_ratio("current_ratio", 1.98) == "1.98"
    assert fmt_ratio("debt_to_equity", None) == "N/A"


def test_risk_band():
    assert risk_band(None)[0] == "Not rated"
    assert risk_band(20)[0] == "Low risk"
    assert risk_band(50)[0] == "Medium risk"
    assert risk_band(90)[0] == "High risk"


def test_highlight_wraps_page_and_news_tags():
    out = highlight_citations("Risk is high [Page 12]. Headlines agree [News 2].")
    assert ":blue-background[Page 12]" in out
    assert ":blue-background[News 2]" in out


def test_highlight_escapes_dollar_signs():
    assert highlight_citations("Revenue was $5 billion and $3 million.") == \
        "Revenue was \\$5 billion and \\$3 million."


def test_highlight_leaves_other_brackets_alone():
    assert highlight_citations("[MOCK ANSWER] text") == "[MOCK ANSWER] text"
def test_fmt_bank_metric():
    assert fmt_bank_metric("equity_to_assets", 0.0834) == "8.34%"
    assert fmt_bank_metric("leverage_multiple", 12.46) == "12.5x"
    assert fmt_bank_metric("pretax_roa", None) == "N/A"