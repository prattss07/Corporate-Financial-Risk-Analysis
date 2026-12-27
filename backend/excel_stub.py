"""Build the Excel credit brief. Every figure and verdict comes from fixed rules, not from AI."""
from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

NAVY = "1F3864"
FILLS = {"Strong": "E2F0D9", "Adequate": "FFF2CC", "Weak": "F8D7DA",
         "Low risk": "E2F0D9", "Medium risk": "FFF2CC", "High risk": "F8D7DA"}
BORDER = Border(bottom=Side(style="thin", color="D9D9D9"))

# key: (label, number format, strong if, weak if, meaning)
RATIOS = {
    "ebitda_margin": ("EBITDA margin", "0.0%", lambda v: v >= 0.30, lambda v: v < 0.10,
                      "Operating profit per unit of sales. Strong: 30% or more. Weak: below 10%."),
    "debt_to_equity": ("Debt / Equity", '0.00"x"', lambda v: v <= 0.5, lambda v: v > 2,
                       "Reliance on borrowing. Strong: 0.5x or less. Weak: above 2x."),
    "current_ratio": ("Current ratio", '0.00"x"', lambda v: v >= 2, lambda v: v < 1,
                      "Ability to pay short-term bills. Strong: 2x or more. Weak: below 1x."),
    "interest_coverage": ("Interest coverage", '0.0"x"', lambda v: v >= 8, lambda v: v < 2.5,
                          "Operating profit against interest. Strong: 8x or more. Weak: below 2.5x."),
}
BANK = {
    "equity_to_assets": ("Equity / Assets", "0.00%"),
    "leverage_multiple": ("Assets / Equity", '0.0"x"'),
    "pretax_roa": ("Pre-tax return on assets", "0.00%"),
    "nii_to_assets": ("Net interest income / Assets", "0.00%"),
}
FIGURES = {
    "revenue": "Revenue", "ebitda": "EBITDA", "ebit": "EBIT",
    "interest_expense": "Interest expense", "total_debt": "Total debt", "equity": "Equity",
    "current_assets": "Current assets", "current_liabilities": "Current liabilities",
    "total_assets": "Total assets", "total_liabilities": "Total liabilities",
    "net_interest_income": "Net interest income", "pretax_income": "Pre-tax income",
}


def _row(ws, values, bold=False, fill=None, fmt=None):
    ws.append(["N/A" if v is None else v for v in values])
    for cell in ws[ws.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"          # plain text: blocks Excel formula injection
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        cell.border = BORDER
        if bold:
            cell.font = Font(bold=True)
        if fill:
            cell.fill = PatternFill("solid", fgColor=fill)
    if fmt:
        ws.cell(ws.max_row, 2).number_format = fmt


def _header(ws, values):
    _row(ws, values, fill=NAVY)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True, color="FFFFFF")


def _finish(ws, widths):
    for letter, width in zip("ABCD", widths):
        ws.column_dimensions[letter].width = width
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_view.showGridLines = False


def _band(score):
    if score is None:
        return "Not rated"
    return "Low risk" if score < 35 else "Medium risk" if score < 65 else "High risk"


def _verdict(key, value, is_bank):
    if value is None:
        return "Not available"
    if is_bank:
        return "Not assessed (bank)"
    _, _, strong, weak, _ = RATIOS[key]
    return "Strong" if strong(value) else "Weak" if weak(value) else "Adequate"


def _summary_text(analysis, verdicts, is_bank):
    name = analysis["company"]
    if is_bank:
        return (f"{name} is a financial company, so it is not given a risk score. Review its bank "
                "metrics together with capital adequacy and asset quality in the annual report.")
    score = analysis.get("risk_score")
    text = (f"{name} is not scored because there is too little data." if score is None else
            f"{name} scores {score} out of 100 ({_band(score).lower()}; higher means riskier).")
    for verdict, lead in (("Strong", " Strengths: "), ("Weak", " Concerns: "),
                          ("Not available", " Not available: ")):
        names = [RATIOS[k][0] for k, v in verdicts.items() if v == verdict]
        if names:
            text += lead + ", ".join(names) + "."
    return text


def build_workbook(ticker: str, analysis: dict, qa_rows: list[dict], record: dict | None = None) -> bytes:
    record = record or {}
    is_bank = record.get("sector") == "Financial Services"
    ratios = analysis["ratios"]
    verdicts = {k: _verdict(k, ratios.get(k), is_bank) for k in RATIOS}
    score = analysis.get("risk_score")
    wb = Workbook()

    ws = wb.active
    ws.title = "Summary"
    ws.append([f"Credit Brief: {analysis['company']}"])
    ws["A1"].font = Font(bold=True, size=16, color=NAVY)
    ws.append([])
    for label, value in (("Ticker", ticker), ("Sector", record.get("sector")),
                         ("Currency", record.get("currency")),
                         ("Financial year ended", record.get("period_end")),
                         ("Report prepared", date.today().isoformat())):
        _row(ws, [label, value])
    _row(ws, ["Risk score (0 safest, 100 riskiest)", "Not rated" if score is None else score], bold=True)
    ws.cell(ws.max_row, 2).alignment = Alignment(horizontal="left", vertical="top")
    _row(ws, ["Risk band", _band(score)], bold=True, fill=FILLS.get(_band(score)))
    ws.append([])
    _header(ws, ["Overall assessment", ""])
    _row(ws, [_summary_text(analysis, verdicts, is_bank)])
    ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=2)
    ws.row_dimensions[ws.max_row].height = 48
    ws.append([])
    _header(ws, ["Risk flags", ""])
    for flag in analysis.get("flags") or ["No red flags"]:
        _row(ws, [flag])
        ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=2)
        ws.row_dimensions[ws.max_row].height = 32
    _finish(ws, (38, 55))

    ws = wb.create_sheet("Ratios")
    _header(ws, ["Ratio", "Value", "Assessment", "What it means"])
    for key, (label, fmt, _, _, meaning) in RATIOS.items():
        _row(ws, [label, ratios.get(key), verdicts[key], meaning], fmt=fmt)
        if verdicts[key] in FILLS:
            ws.cell(ws.max_row, 3).fill = PatternFill("solid", fgColor=FILLS[verdicts[key]])
    if analysis.get("bank_metrics"):
        ws.append([])
        _header(ws, ["Bank metric", "Value", "", ""])
        for key, (label, fmt) in BANK.items():
            _row(ws, [label, analysis["bank_metrics"].get(key)], fmt=fmt)
    _finish(ws, (30, 14, 22, 75))

    ws = wb.create_sheet("Financials")
    _header(ws, ["Figure", f"{record.get('currency') or ''} millions".strip()])
    for key, label in FIGURES.items():
        if record.get(key) is not None:
            _row(ws, [label, record[key] / 1_000_000], fmt="#,##0")
    _finish(ws, (30, 22))

    ws = wb.create_sheet("Cited Q&A")
    _header(ws, ["Question", "Answer", "Sources", "User rating"])
    for row in qa_rows:
        sources = "; ".join(c["label"] + (f": {c['quote']}" if c.get("quote") else "")
                            for c in row["citations"])
        _row(ws, [row["question"], row["answer"] or "Not found", sources,
                  "Helpful" if row["rating"] == 1 else "Not helpful"])
    if not qa_rows:
        ws.append(["No rated questions yet. Ask a question in the app and click a thumbs button."])
    _finish(ws, (45, 80, 30, 14))

    ws = wb.create_sheet("Notes")
    _header(ws, ["Data quality notes and method"])
    for note in analysis.get("data_warnings") or ["No data quality warnings."]:
        _row(ws, [note])
    _row(ws, ["Ratios and the score are calculated from the company figures by fixed rules. "
              "This brief supports analysis and is not a lending or investment recommendation."])
    _finish(ws, (110,))

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()