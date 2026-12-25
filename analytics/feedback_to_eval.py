"""Turn negative ratings from the dashboard into candidate rows for the evaluation sheet.

A thumbs-down only says "a user was unhappy". It does not say what the right answer is, so the
expected_* columns are left BLANK on purpose: a person fills them in by checking the PDF.
Never fill them from the model's own answer, or the test would just agree with the model.

Run from the repo root:  python -m analytics.feedback_to_eval
"""
import argparse
import csv
from pathlib import Path

from analytics.io_utils import write_csv
from database import database as db

DEFAULT_SHEET = "data/eval_questions.csv"
DEFAULT_OUT = "eval_results/feedback_candidates.csv"
FIELDS = ["ticker", "question", "expected_keywords", "expected_page", "answerable", "notes",
          "answer_given", "citations_given", "rated_at"]


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def existing_questions(sheet_path) -> set[tuple[str, str]]:
    """(ticker, normalised question) pairs already in the evaluation sheet."""
    path = Path(sheet_path)
    if not path.exists():
        return set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {((row.get("ticker") or "").strip().upper(), _norm(row.get("question") or ""))
                for row in csv.DictReader(f) if row.get("question")}


def _cites(citations: list[dict]) -> str:
    return "; ".join(c.get("label") or f"Page {c.get('page')}" for c in citations)


def build_candidates(feedback_rows: list[dict], known: set[tuple[str, str]]) -> list[dict]:
    """One candidate per new question, newest rating first. Expected values stay blank."""
    seen = set(known)
    candidates = []
    for row in feedback_rows:
        key = (row["ticker"].upper(), _norm(row["question"]))
        if key in seen:
            continue
        seen.add(key)
        candidates.append({
            "ticker": row["ticker"].upper(),
            "question": row["question"],
            "expected_keywords": "",
            "expected_page": "",
            "answerable": "",
            "notes": "Rated not helpful. Check the PDF, then fill in the blank columns.",
            "answer_given": row["answer"] or "Not Found",
            "citations_given": _cites(row["citations"]),
            "rated_at": row["created_at"],
        })
    return candidates


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Export negatively rated questions as evaluation candidates.")
    parser.add_argument("--sheet", default=DEFAULT_SHEET, help="existing evaluation sheet, to skip duplicates")
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args(argv)

    db.init_db()      # safe to repeat; avoids an error if the API has never been started
    rows = db.get_all_feedback(rating=-1, limit=args.limit)
    candidates = build_candidates(rows, existing_questions(args.sheet))
    if not candidates:
        print(f"No new negatively rated questions ({len(rows)} negative ratings in total).")
        return 0

    write_csv(args.out, FIELDS, candidates)
    print(f"Wrote {len(candidates)} candidate questions to {args.out}")
    print("Next: open it, check each question against the PDF, fill expected_keywords, "
          "expected_page and answerable (yes/no), then copy the finished rows into", args.sheet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())