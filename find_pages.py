"""Fill blank expected_page values from your own PDFs. Run from the project root: python find_pages.py"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, "engine")
from ingestion import extract_pages

SHEET = Path("data/eval_questions.csv")
with open(SHEET, newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

pages = {}
for row in rows:
    ticker = row["ticker"]
    if row["answerable"] != "yes" or row["expected_page"]:
        continue
    pdf = Path(f"engine/data/reports/{ticker}.pdf")
    if not pdf.exists():
        continue
    if ticker not in pages:
        print(f"Reading {pdf} (large reports take a few minutes)...")
        pages[ticker] = {p["page_number"]: " ".join(p["text"].split()).lower() for p in extract_pages(pdf)}
    groups = [g.lower().split("|") for g in row["expected_keywords"].split(";")]
    hits = [n for n, text in pages[ticker].items() if all(any(a in text for a in g) for g in groups)]
    if hits:
        row["expected_page"] = hits[0]
    print(f"{ticker} | {row['question']}\n   using page {hits[0] if hits else 'none'}; all matches: {hits[:12]}")

with open(SHEET, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)