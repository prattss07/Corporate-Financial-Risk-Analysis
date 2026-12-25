import json

import pytest

from analytics import rag_eval
from analytics.rag_eval import (EvalQuestion, compare_summaries, evaluate, grade,
                                load_eval_sheet, summarize)
from backend import engine_adapter as engine

HEADER = "ticker,question,expected_keywords,expected_page,answerable,notes"


def write_sheet(tmp_path, rows, header=HEADER):
    path = tmp_path / "sheet.csv"
    path.write_text("\n".join([header] + rows) + "\n", encoding="utf-8")
    return path


Q = EvalQuestion("JPM", "What is the CET1 ratio?", True, (("13.2",),), 45)
TRICK = EvalQuestion("JPM", "Who is the CEO's pet?", False, (), None)


def raw(answer, sources=("Page 45", "Page 2")):
    return {"answer": answer, "sources": list(sources)}


# ---------------------------------------------------------------- the sheet

def test_load_sheet_parses_rows(tmp_path):
    path = write_sheet(tmp_path, [
        'jpm,"What is the CET1 ratio?",13.2|13.2%;cet1,45,yes,',
        'JPM,"Who is the CEO\'s pet?",,,no,trick',
    ])
    first, second = load_eval_sheet(path)
    assert first.ticker == "JPM"
    assert first.keywords == (("13.2", "13.2%"), ("cet1",))
    assert first.expected_page == 45 and first.answerable is True
    assert second.keywords == () and second.expected_page is None and second.answerable is False


def test_load_sheet_rejects_missing_columns(tmp_path):
    path = write_sheet(tmp_path, ["JPM,Q?"], header="ticker,question")
    with pytest.raises(ValueError, match="missing columns"):
        load_eval_sheet(path)


def test_load_sheet_requires_keywords_for_answerable(tmp_path):
    path = write_sheet(tmp_path, ["JPM,Some question,,10,yes,"])
    with pytest.raises(ValueError, match="Row 2"):
        load_eval_sheet(path)


def test_load_sheet_rejects_bad_answerable_flag(tmp_path):
    path = write_sheet(tmp_path, ["JPM,Some question,x,10,maybe,"])
    with pytest.raises(ValueError, match="answerable must be yes or no"):
        load_eval_sheet(path)


# ---------------------------------------------------------------- citations

def test_cited_labels_matches_adapter_parser():
    samples = ["Risk [Page 12].", "Text [Page 3, 4] and [News 2].", "no citation here",
               "[MOCK ANSWER] x [Page 87]", "Twice [Page 5] and again [Page 5]."]
    for text in samples:
        assert rag_eval.cited_labels(text) == engine._parse_citations(text)


# ---------------------------------------------------------------- grading

def test_grade_correct_answer():
    r = grade(Q, raw("CET1 was 13.2% [Page 45]."))
    assert r["outcome"] == "correct"
    assert r["keyword_ok"] and r["page_ok"] and r["retrieval_ok"] and r["citation_valid"]


def test_grade_wrong_page_but_page_was_retrieved():
    r = grade(Q, raw("CET1 was 13.2% [Page 2]."))
    assert r["outcome"] == "wrong_page"
    assert r["page_ok"] is False and r["retrieval_ok"] is True


def test_grade_wrong_answer():
    assert grade(Q, raw("It was 9.9% [Page 45]."))["outcome"] == "wrong_answer"


def test_grade_false_refusal_separates_retrieval_from_generation():
    r = grade(Q, raw("Not Found", sources=("Page 45",)))
    assert r["outcome"] == "false_refusal"
    assert r["retrieval_ok"] is True      # the right page WAS retrieved, so the prompt refused too much
    assert r["page_ok"] is False


def test_grade_trick_question_refused():
    assert grade(TRICK, raw("Not Found"))["outcome"] == "correct_refusal"


def test_grade_trick_question_answered_is_hallucination():
    assert grade(TRICK, raw("The pet is Rex [Page 3]."))["outcome"] == "hallucination"


def test_keyword_alternatives_and_case_are_handled():
    q = EvalQuestion("JPM", "q", True, (("13.2%", "13.2 percent"), ("cet1",)), 45)
    assert grade(q, raw("The CET1 ratio is 13.2 percent [Page 45]."))["keyword_ok"] is True
    assert grade(q, raw("CET1 RATIO 13.2% [Page 45]."))["keyword_ok"] is True
    assert grade(q, raw("The ratio is 13.2% [Page 45]."))["keyword_ok"] is False   # 'cet1' missing


def test_citation_valid_false_when_page_was_not_retrieved():
    r = grade(Q, raw("CET1 was 13.2% [Page 99]."))
    assert r["citation_valid"] is False


def test_uncited_answer_is_flagged():
    r = grade(Q, raw("CET1 was 13.2% with no citation."))
    assert r["uncited"] is True and r["citation_valid"] is None


# ---------------------------------------------------------------- running

def test_evaluate_continues_after_error_and_sleeps_between_questions():
    calls = {"n": 0}

    def ask(ticker, question):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("quota")
        return raw("13.2 [Page 45]")

    sleeps = []
    results = evaluate([Q, Q, Q], ask, delay=1.5, sleep=sleeps.append)
    assert [r["outcome"] for r in results] == ["correct", "error", "correct"]
    assert sleeps == [1.5, 1.5]
    assert "RuntimeError" in results[1]["error"]


def test_evaluate_aborts_after_repeated_errors():
    def ask(ticker, question):
        raise RuntimeError("bad key")

    results = evaluate([Q] * 6, ask, max_consecutive_errors=3)
    assert len(results) == 3
    assert all(r["outcome"] == "error" for r in results)


def test_summarize_rates():
    results = [
        grade(Q, raw("CET1 13.2 [Page 45].")),          # correct
        grade(Q, raw("It was 9.9 [Page 45].")),          # wrong_answer
        grade(TRICK, raw("Not Found")),                  # correct_refusal
        grade(TRICK, raw("The pet is Rex.")),            # hallucination, uncited
    ]
    s = summarize(results, planned=5)
    assert (s["planned"], s["graded"], s["errors"]) == (5, 4, 0)
    assert s["answerable"] == 2 and s["trick"] == 2
    assert s["accuracy"] == 0.5
    assert s["trick_refusal_rate"] == 0.5
    assert s["hallucinations"] == 1
    assert s["retrieval_hit_rate"] == 1.0
    assert s["citation_validity"] == 1.0
    assert s["uncited_answers"] == 1


def test_summarize_with_no_trick_questions_gives_none():
    s = summarize([grade(Q, raw("13.2 [Page 45]"))])
    assert s["trick_refusal_rate"] is None


# ---------------------------------------------------------------- comparing

def test_compare_summaries_reports_direction():
    old = {"accuracy": 0.5, "hallucinations": 2, "retrieval_hit_rate": 0.9, "page_hit_rate": 0.5}
    new = {"accuracy": 0.75, "hallucinations": 0, "retrieval_hit_rate": 0.8, "page_hit_rate": 0.5}
    lines = compare_summaries(old, new)
    assert any(l.startswith("accuracy") and "(better)" in l for l in lines)
    assert any(l.startswith("hallucinations") and "(better)" in l for l in lines)
    assert any(l.startswith("retrieval_hit_rate") and "(worse)" in l for l in lines)
    assert any(l.startswith("page_hit_rate") and "(same)" in l for l in lines)


def test_main_compare_prints_deltas(tmp_path, capsys):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps({"label": "baseline", "metrics": {"accuracy": 0.5}}), encoding="utf-8")
    b.write_text(json.dumps({"label": "after-fix", "metrics": {"accuracy": 0.8}}), encoding="utf-8")
    assert rag_eval.main(["--compare", str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert "baseline" in out and "after-fix" in out and "accuracy: 50% -> 80% (better)" in out