from backend import engine_adapter as engine


def test_not_found_maps_to_found_false():
    r = engine._to_ask_response({"answer": "Not Found", "sources": ["Page 1"]})
    assert r == {"found": False, "answer": None, "citations": []}


def test_page_and_news_citations_are_parsed():
    result = {
        "answer": "Credit risk is high [Page 12]. Headlines agree [News 2].",
        "sources": ["Page 12", "Page 40", "News 2"],
        "evidence": [{"label": "Page 12", "text": "Some passage"}],
    }
    r = engine._to_ask_response(result)
    assert r["found"] is True
    assert [c["label"] for c in r["citations"]] == ["Page 12", "News 2"]
    assert r["citations"][0]["page"] == 12
    assert r["citations"][0]["quote"] == "Some passage"
    assert r["citations"][1]["page"] is None


def test_grouped_page_citation():
    r = engine._to_ask_response({"answer": "Text [Page 3, 4]."})
    assert [c["label"] for c in r["citations"]] == ["Page 3", "Page 4"]
def test_rate_limit_error_is_explained():
    assert "rate limit" in engine._explain(Exception("429 RESOURCE_EXHAUSTED")).lower()


def test_missing_key_error_is_explained():
    assert "GEMINI_API_KEY" in engine._explain(ValueError("No API key was provided."))