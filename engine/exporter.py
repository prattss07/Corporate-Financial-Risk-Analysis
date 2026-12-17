"""Write the Excel Credit Brief."""
import sys

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

from engine.ingestion import fetch_news, load_dataset
from risk_engine import CreditRiskAnalyzer


def export_brief(analysis, path, qa=(), news=()):
    """analysis: CreditRiskAnalyzer.analyze(); qa: list of RAGPipeline.ask() results.

    path can be a file name or a BytesIO (for a download button).
    """
    score = analysis["risk_score"]
    sheets = {
        "Summary": pd.DataFrame({
            "Item": ["Company", "Risk Score (0 safe - 100 risky)"],
            "Value": [analysis["company"], "Not scored" if score is None else score]}),
        "Ratios": pd.DataFrame(
            [(k, "N/A" if v is None else v) for k, v in analysis["ratios"].items()],
            columns=["Ratio", "Value"]),
        "Risk Flags": pd.DataFrame({"Flag": analysis["flags"] or ["No red flags"]}),
        "Cited QA": pd.DataFrame(
            [(q["question"], q["answer"]) for q in qa], columns=["Question", "Answer"]),
        "News": pd.DataFrame(list(news), columns=["title", "published", "link"]),
    }
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)
            sheet = writer.sheets[name]
            for cell in sheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="1F3864")
            for column in sheet.columns:
                sheet.column_dimensions[column[0].column_letter].width = 60
                for cell in column:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
                    # keep text from news or the LLM from running as a formula
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        cell.data_type = "s"


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "JPM"
    record = load_dataset()[ticker]
    out = f"credit_brief_{ticker.split('.')[0]}.xlsx"
    export_brief(CreditRiskAnalyzer(record).analyze(), out, news=fetch_news(record["company"]))
    print("Saved", out)
