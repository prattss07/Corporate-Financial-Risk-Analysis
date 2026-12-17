from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font


def _write_row(ws, row_values, bold=False):
    ws.append(row_values)
    for cell in ws[ws.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"          # force plain text: blocks Excel formula injection
        if bold:
            cell.font = Font(bold=True)


def _fmt(value):
    return "N/A" if value is None else value


def build_workbook(ticker: str, analysis: dict, qa_rows: list[dict]) -> bytes:
    wb = Workbook()

    # Sheet 1: ratios and score
    ws = wb.active
    ws.title = "Ratios"
    _write_row(ws, ["Metric", "Value"], bold=True)
    _write_row(ws, ["Company", analysis["company"]])
    _write_row(ws, ["Ticker", ticker])
    score = analysis.get("risk_score")
    _write_row(ws, ["Risk score (0 safest, 100 riskiest)", "Not rated" if score is None else score])
    for name, value in analysis["ratios"].items():
        _write_row(ws, [name.replace("_", " ").title(), _fmt(value)])
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 28

    # Sheet 2: risk flags
    ws = wb.create_sheet("Risk Flags")
    _write_row(ws, ["Risk flag"], bold=True)
    for flag in analysis.get("flags") or ["No red flags"]:
        _write_row(ws, [flag])
    ws.column_dimensions["A"].width = 100

    # Sheet 3: cited Q&A
    ws = wb.create_sheet("Cited Q&A")
    _write_row(ws, ["Question", "Answer", "Citations", "Rating"], bold=True)
    for row in qa_rows:
        citations = "; ".join(
            c["label"] + (f": {c['quote']}" if c.get("quote") else "")
            for c in row["citations"]
        )
        rating = "Helpful" if row["rating"] == 1 else "Not helpful"
        _write_row(ws, [row["question"], row["answer"] or "Not found", citations, rating])
    for col, width in zip("ABCD", (50, 70, 70, 14)):
        ws.column_dimensions[col].width = width

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()