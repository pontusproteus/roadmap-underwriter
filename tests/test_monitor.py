from datetime import datetime, timezone

import httpx
import pytest

from roadmap_underwriter.connectors.tavily import TavilyConnector, signals_from_results
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.monitor import check_web

NOW = datetime(2027, 1, 5, tzinfo=timezone.utc)
RIVAL = {
    "title": "Rival ships pay by bank",
    "url": "https://news.example/rival",
    "content": "Rival today launched pay by bank links on every invoice, free for all customers.",
}
RIVAL_ID = signals_from_results([RIVAL])[0].id


def fake_search(results_by_query):
    calls = []

    def search(query, max_results):
        calls.append(query)
        return signals_from_results(results_by_query.get(query, []), NOW)[:max_results]

    search.calls = calls
    return search


def competitive_id(book):
    return next(a.id for b in book.bets for a in b.assumptions if a.type.value == "competitive")


def test_contradiction_flags_bet_and_adds_cited_source():
    book = build_demo_book(with_web_check=False)
    a_id = competitive_id(book)
    plan = {"searches": [{"assumption_id": a_id, "queries": ["q1", "q2", "q3"]}, {"assumption_id": "made-up", "queries": ["x"]}]}
    links = {"links": [
        {"assumption_id": a_id, "signal_id": RIVAL_ID, "quote": "launched pay by bank links on every invoice", "stance": "contradicts", "rationale": "r"},
        {"assumption_id": a_id, "signal_id": RIVAL_ID, "quote": "this text is not on the page", "stance": "supports", "rationale": "r"},
        {"assumption_id": a_id, "signal_id": "web:not-retrieved", "quote": "x", "stance": "supports", "rationale": "r"},
    ]}
    search = fake_search({"q1": [RIVAL], "q2": [RIVAL]})

    flags = check_web(book, RecordedLLM(plan, links), search, now=NOW)

    assert search.calls == ["q1", "q2"]  # capped at 2 queries; unknown assumption ignored
    assumption = next(a for b in book.bets for a in b.assumptions if a.id == a_id)
    web_links = [l for l in assumption.links if l.signal_id == RIVAL_ID]
    assert [l.verified for l in web_links] == [True, False]  # unretrieved signal dropped entirely
    assert not assumption.holding
    assert RIVAL_ID in {s.id for s in book.signals}
    assert len(flags) == 1 and flags[0].direction == "weakened"
    assert "Rival ships pay by bank" in flags[0].explanation
    assert book.last_checked == NOW and book.flags == flags


def test_rescoring_is_stable_when_nothing_new_is_found():
    book = build_demo_book(with_web_check=False)
    before = [(b.risk_rating, b.confidence) for b in book.bets]
    flags = check_web(book, RecordedLLM({"searches": []}), fake_search({}), now=NOW)
    assert flags == [] and [(b.risk_rating, b.confidence) for b in book.bets] == before
    assert book.last_checked == NOW


def test_demo_book_shows_a_weakened_bet():
    book = build_demo_book()
    assert [f.direction for f in book.flags] == ["weakened"]
    assert any(s.source == "web" and s.url.startswith("https://example.") for s in book.signals)


def _tavily(status=200, body=None):
    def handler(request):
        assert request.headers["Authorization"] == "Bearer key"
        return httpx.Response(status, json=body or {})
    return TavilyConnector(api_key="key", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_tavily_parses_results_and_skips_empty_ones():
    body = {"results": [RIVAL | {"published_date": "2026-12-09"}, {"title": "empty", "url": "https://x.example", "content": ""}]}
    signals = _tavily(body=body).search("q")
    assert [s.id for s in signals] == [RIVAL_ID]
    assert signals[0].source == "web" and signals[0].observed_at.year == 2026


@pytest.mark.parametrize("status, message", [(401, "rejected the API key"), (432, "usage limit"), (500, "HTTP 500")])
def test_tavily_errors_are_readable(status, message):
    with pytest.raises(RuntimeError, match=message):
        _tavily(status=status).search("q")


def test_tavily_needs_a_key(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="Tavily key"):
        TavilyConnector()


def test_a_check_rejudges_earlier_web_evidence():
    book = build_demo_book()  # includes an earlier web check: a competitor launch against bet-1's competitive assumption
    a_id = competitive_id(book)
    assumption = next(a for b in book.bets for a in b.assumptions if a.id == a_id)
    old = [l for l in assumption.links if l.signal_id.startswith("web:")]
    assert len(old) == 1 and old[0].strength is None

    # Nothing new is found, but the model now judges the old page as indirect.
    plan = {"searches": [{"assumption_id": a_id, "queries": ["q"]}]}
    rejudged = {"links": [{"assumption_id": a_id, "signal_id": old[0].signal_id, "quote": old[0].quote,
                           "stance": "contradicts", "strength": "indirect", "rationale": "r"}]}
    check_web(book, RecordedLLM(plan, rejudged), fake_search({}), now=NOW)
    web = [l for l in assumption.links if l.signal_id.startswith("web:")]
    assert len(web) == 1 and web[0].strength == "indirect"  # replaced, not duplicated

    # And if the model no longer thinks it bears on the assumption, it drops out.
    check_web(book, RecordedLLM(plan, {"links": []}), fake_search({}), now=NOW)
    assert not [l for l in assumption.links if l.signal_id.startswith("web:")]
    assert any(l.signal_id.startswith("doc:") for l in assumption.links)  # document evidence untouched


def test_assumptions_not_searched_keep_their_evidence():
    book = build_demo_book()
    a_id = competitive_id(book)
    assumption = next(a for b in book.bets for a in b.assumptions if a.id == a_id)
    before = list(assumption.links)
    check_web(book, RecordedLLM({"searches": []}, {"links": []}), fake_search({}), now=NOW)
    assert assumption.links == before
