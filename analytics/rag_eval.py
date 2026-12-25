"""Score Member 1's RAG pipeline against a sheet of questions with known answers.

For every question it records whether the pipeline
  - answered correctly (expected keywords present) and cited the right page,
  - retrieved the right page at all (retrieval problem vs generation problem),
  - refused the questions that are NOT in the report (trick questions),
  - cited only pages it actually retrieved.

Run from the repo root:  python -m analytics.rag_eval --ticker JPM --label baseline
"""
import argparse
import csv
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from analytics.io_utils import write_csv

DEFAULT_SHEET = "data/eval_questions.csv"
NOT_FOUND = "Not Found"
REQUIRED_COLUMNS = {"ticker", "question", "expected_keywords", "expected_page", "answerable"}
_YES = {"yes", "true", "1", "y"}
_NO = {"no", "false", "0", "n"}
_BRACKET = re.compile(r"\[([^\]]*(?:Page|News)[^\]]*)\]")
_LABEL = re.compile(r"(Page|News)\s*(\d+)")


@dataclass(frozen=True)
class EvalQuestion:
    ticker: str
    question: str
    answerable: bool
    keywords: tuple          # groups: EVERY group must match; inside a group ANY alternative may match
    expected_page: int | None


# ------------------------------------------------------------------ reading the sheet

def load_eval_sheet(path) -> list[EvalQuestion]:
    questions = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError("The sheet is missing columns: " + ", ".join(sorted(missing)))

        for number, row in enumerate(reader, start=2):    # row 1 is the header
            if not any(isinstance(v, str) and v.strip() for v in row.values()):
                continue                                  # skip blank lines

            ticker = (row.get("ticker") or "").strip().upper()
            text = (row.get("question") or "").strip()
            if not ticker or not text:
                raise ValueError(f"Row {number}: ticker and question are required")

            flag = (row.get("answerable") or "").strip().lower()
            if flag in _YES:
                answerable = True
            elif flag in _NO:
                answerable = False
            else:
                raise ValueError(f"Row {number}: answerable must be yes or no")

            groups = tuple(
                tuple(alt.strip().lower() for alt in group.split("|") if alt.strip())
                for group in (row.get("expected_keywords") or "").split(";")
                if group.strip()
            )
            page_text = (row.get("expected_page") or "").strip()
            try:
                page = int(page_text) if page_text else None
            except ValueError:
                raise ValueError(f"Row {number}: expected_page must be a whole number") from None

            if answerable and not groups:
                raise ValueError(f"Row {number}: answerable questions need expected_keywords")
            questions.append(EvalQuestion(ticker, text, answerable, groups, page))

    if not questions:
        raise ValueError("The sheet has no questions")
    return questions


# ------------------------------------------------------------------ grading one answer

def cited_labels(answer: str) -> list[str]:
    """'Page 12' / 'News 2' labels cited in an answer, e.g. [Page 12], [Page 3, 4], [News 2].
    Same rule as backend.engine_adapter._parse_citations (a test keeps them in step)."""
    labels = []
    for bracket in _BRACKET.findall(answer):
        kind = None
        for word, number in re.findall(r"(Page|News)?\s*(\d+)", bracket):
            kind = word or kind
            label = f"{kind} {number}"
            if label not in labels:
                labels.append(label)
    return labels


def retrieved_labels(sources) -> set[str]:
    """Labels of every chunk the pipeline retrieved (its `sources` list)."""
    labels = set()
    for item in sources:
        text = item.get("label", "") if isinstance(item, dict) else str(item)
        for kind, number in _LABEL.findall(text):
            labels.add(f"{kind} {number}")
    return labels


def _keywords_ok(groups: tuple, answer: str) -> bool:
    text = answer.lower()
    return all(any(alt in text for alt in group) for group in groups)


def grade(q: EvalQuestion, raw: dict) -> dict:
    """Compare one raw pipeline result {answer, sources} with what we expected."""
    answer = (raw.get("answer") or "").strip()
    refused = answer in ("", NOT_FOUND)
    cited = [] if refused else cited_labels(answer)
    retrieved = retrieved_labels(raw.get("sources") or [])
    expected = f"Page {q.expected_page}" if q.expected_page else None
    check_page = q.answerable and expected is not None

    keyword_ok = None if (refused or not q.answerable) else _keywords_ok(q.keywords, answer)
    page_ok = (expected in cited) if check_page else None
    retrieval_ok = (expected in retrieved) if check_page else None
    citation_valid = None if (refused or not cited) else set(cited) <= retrieved

    if q.answerable:
        if refused:
            outcome = "false_refusal"
        elif not keyword_ok:
            outcome = "wrong_answer"
        elif page_ok is False:
            outcome = "wrong_page"
        else:
            outcome = "correct"
    else:
        outcome = "correct_refusal" if refused else "hallucination"

    return {
        "ticker": q.ticker, "question": q.question, "answerable": q.answerable,
        "outcome": outcome, "keyword_ok": keyword_ok, "page_ok": page_ok,
        "retrieval_ok": retrieval_ok, "citation_valid": citation_valid,
        "uncited": (not refused) and not cited,
        "cited": cited, "retrieved": sorted(retrieved), "answer": answer, "error": "",
    }


# ------------------------------------------------------------------ running and summarising

def evaluate(questions, ask_fn, delay: float = 0.0, sleep=time.sleep,
             max_consecutive_errors: int = 3) -> list[dict]:
    """Ask every question. ask_fn(ticker, question) must return {answer, sources}."""
    results, streak = [], 0
    for index, q in enumerate(questions):
        if index and delay:
            sleep(delay)                      # stay under the free-tier rate limit
        try:
            raw = ask_fn(q.ticker, q.question)
        except Exception as error:
            streak += 1
            results.append({"ticker": q.ticker, "question": q.question, "answerable": q.answerable,
                            "outcome": "error", "error": f"{type(error).__name__}: {str(error)[:200]}"})
            if streak >= max_consecutive_errors:
                break                         # bad key, quota or network: stop burning requests
            continue
        streak = 0
        results.append(grade(q, raw))
    return results


def _rate(numerator: int, denominator: int):
    return None if denominator == 0 else round(numerator / denominator, 4)


def summarize(results: list[dict], planned: int | None = None) -> dict:
    graded = [r for r in results if r["outcome"] != "error"]
    answerable = [r for r in graded if r["answerable"]]
    trick = [r for r in graded if not r["answerable"]]
    with_page = [r for r in answerable if r["page_ok"] is not None]
    with_cites = [r for r in graded if r["citation_valid"] is not None]

    def count(rows, outcome):
        return sum(1 for r in rows if r["outcome"] == outcome)

    return {
        "planned": len(results) if planned is None else planned,
        "graded": len(graded),
        "errors": len(results) - len(graded),
        "answerable": len(answerable),
        "trick": len(trick),
        "accuracy": _rate(count(answerable, "correct"), len(answerable)),
        "answer_accuracy_any_page": _rate(count(answerable, "correct") + count(answerable, "wrong_page"),
                                          len(answerable)),
        "false_refusal_rate": _rate(count(answerable, "false_refusal"), len(answerable)),
        "trick_refusal_rate": _rate(count(trick, "correct_refusal"), len(trick)),
        "hallucinations": count(trick, "hallucination"),
        "retrieval_hit_rate": _rate(sum(1 for r in with_page if r["retrieval_ok"]), len(with_page)),
        "page_hit_rate": _rate(sum(1 for r in with_page if r["page_ok"]), len(with_page)),
        "citation_validity": _rate(sum(1 for r in with_cites if r["citation_valid"]), len(with_cites)),
        "uncited_answers": sum(1 for r in graded if r.get("uncited")),
    }


METRIC_TEXT = [
    ("accuracy", "Correct answer and right page cited"),
    ("answer_accuracy_any_page", "Correct answer (any page)"),
    ("false_refusal_rate", "Refused although the answer exists (lower is better)"),
    ("trick_refusal_rate", "Trick questions correctly refused"),
    ("hallucinations", "Trick questions answered anyway (lower is better)"),
    ("retrieval_hit_rate", "Right page was retrieved"),
    ("page_hit_rate", "Right page was cited"),
    ("citation_validity", "Cited only pages it retrieved"),
    ("uncited_answers", "Answers with no citation (lower is better)"),
]
HIGHER_IS_BETTER = {"accuracy", "answer_accuracy_any_page", "trick_refusal_rate",
                    "retrieval_hit_rate", "page_hit_rate", "citation_validity"}
LOWER_IS_BETTER = {"false_refusal_rate", "hallucinations", "uncited_answers"}


def _show(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:.0%}" if isinstance(value, float) else str(value)


def format_summary(summary: dict) -> str:
    lines = [f"Questions: {summary['graded']} graded of {summary['planned']} planned "
             f"({summary['answerable']} answerable, {summary['trick']} trick, {summary['errors']} errors)"]
    for key, text in METRIC_TEXT:
        lines.append(f"  {_show(summary.get(key)):>5}  {text}")
    return "\n".join(lines)


def compare_summaries(old: dict, new: dict) -> list[str]:
    lines = []
    for key, text in METRIC_TEXT:
        before, after = old.get(key), new.get(key)
        if before is None or after is None:
            continue
        if after == before:
            verdict = "same"
        elif (key in HIGHER_IS_BETTER) == (after > before):
            verdict = "better"
        else:
            verdict = "worse"
        lines.append(f"{key}: {_show(before)} -> {_show(after)} ({verdict})  {text}")
    return lines


# ------------------------------------------------------------------ command line

RESULT_COLUMNS = ["ticker", "question", "answerable", "outcome", "keyword_ok", "page_ok",
                  "retrieval_ok", "citation_valid", "uncited", "cited", "retrieved", "answer", "error"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate the RAG pipeline against a question sheet.")
    parser.add_argument("--sheet", default=DEFAULT_SHEET)
    parser.add_argument("--ticker", help="only evaluate this company")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between questions")
    parser.add_argument("--label", default="", help="name for this run, e.g. baseline or after-fix")
    parser.add_argument("--out-dir", default="eval_results")
    parser.add_argument("--compare", nargs=2, metavar=("OLD_JSON", "NEW_JSON"),
                        help="compare two saved summaries instead of running")
    args = parser.parse_args(argv)

    if args.compare:
        old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare)
        print(f"{old.get('label') or args.compare[0]}  ->  {new.get('label') or args.compare[1]}")
        print("\n".join(compare_summaries(old["metrics"], new["metrics"])))
        return 0

    questions = load_eval_sheet(args.sheet)
    if args.ticker:
        questions = [q for q in questions if q.ticker == args.ticker.strip().upper()]
        if not questions:
            print(f"No questions for {args.ticker} in {args.sheet}")
            return 1

    from backend import engine_adapter as engine      # loads .env and finds Member 1's files

    runnable = []
    for ticker in dict.fromkeys(q.ticker for q in questions):
        if (engine.REPORTS_DIR / f"{ticker}.pdf").exists():
            runnable.extend(q for q in questions if q.ticker == ticker)
        else:
            print(f"Skipping {ticker}: no PDF at {engine.REPORTS_DIR / (ticker + '.pdf')}")
    if not runnable:
        print("Nothing to evaluate.")
        return 1

    print(f"Running {len(runnable)} questions (the first one per company indexes the PDF, which is slow)...")
    results = evaluate(runnable, engine.raw_ask, delay=args.delay)
    summary = summarize(results, planned=len(runnable))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"eval_{stamp}" + (f"_{re.sub(r'[^A-Za-z0-9_-]', '', args.label)}" if args.label else "")
    out_dir = Path(args.out_dir)
    flat = [{**r, "cited": "; ".join(r.get("cited", [])), "retrieved": "; ".join(r.get("retrieved", []))}
            for r in results]
    write_csv(out_dir / f"{name}.csv", RESULT_COLUMNS, flat)
    (out_dir / f"{name}.json").write_text(
        json.dumps({"label": args.label, "created": stamp, "sheet": args.sheet, "metrics": summary}, indent=2),
        encoding="utf-8")

    for r in results:
        print(f"[{r['outcome']:<15}] {r['ticker']}: {r['question'][:70]}")
        if r["outcome"] == "error":
            print(f"                  {r['error']}")
    print()
    print(format_summary(summary))
    print(f"\nSaved to {out_dir / name}.csv and .json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())