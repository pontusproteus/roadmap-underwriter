"""Brave and Exa as extra web search sources, and how sources combine."""

import httpx
import pytest

from roadmap_underwriter.connectors import combined_search, enabled_sources
from roadmap_underwriter.connectors.brave import BraveConnector
from roadmap_underwriter.connectors.exa import ExaConnector


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_brave_reads_descriptions_and_extra_snippets():
    def handler(request):
        assert request.headers["X-Subscription-Token"] == "k" and request.url.params["q"] == "invoice apps"
        assert request.headers["Cache-Control"] == "no-cache", "Brave answers 422 without it"
        return httpx.Response(200, json={"web": {"results": [
            {"title": "<strong>Invoicr</strong> launches pay by bank", "url": "https://news.example/a",
             "description": "Invoicr &amp; friends now offer <strong>pay by bank</strong>.", "extra_snippets": ["Free on every plan."],
             "page_age": "2026-11-02T00:00:00"},
            {"title": "Empty", "url": "https://news.example/b", "description": ""},
        ]}})
    [s] = BraveConnector("k", _client(handler)).search("invoice apps", 4)
    assert s.id.startswith("web:") and s.title == "Invoicr launches pay by bank"
    assert s.excerpt == "Invoicr & friends now offer pay by bank.\n\nFree on every plan."
    assert s.observed_at.year == 2026 and s.observed_at.month == 11


def test_exa_prefers_highlights_and_reads_the_date():
    def handler(request):
        assert request.headers["x-api-key"] == "k"
        return httpx.Response(200, json={"results": [
            {"title": "Tallyflow", "url": "https://tallyflow.example", "publishedDate": "2025-06-01T00:00:00.000Z",
             "highlights": ["Invoice clients in 30 currencies."], "text": "Long page text"},
            {"title": "No highlights", "url": "https://other.example", "text": "Page text only."},
        ]})
    a, b = ExaConnector("k", _client(handler)).search("multi-currency invoicing", 4)
    assert a.excerpt == "Invoice clients in 30 currencies." and a.observed_at.year == 2025
    assert b.excerpt == "Page text only."


def test_brave_reads_its_error_codes():
    def bad_key(request):
        return httpx.Response(422, json={"type": "ErrorResponse", "error": {"code": "SUBSCRIPTION_TOKEN_INVALID",
                                         "detail": "The provided subscription token is invalid.", "status": 422}})
    with pytest.raises(RuntimeError, match="rejected the key"):
        BraveConnector("k", _client(bad_key)).search("q", 2)

    def other(request):
        return httpx.Response(422, json={"error": {"code": "VALIDATION", "detail": "count must be at most 20"}})
    with pytest.raises(RuntimeError, match="VALIDATION: count must be at most 20"):
        BraveConnector("k", _client(other)).search("q", 2)


@pytest.mark.parametrize("connector, status, words", [
    (BraveConnector, 401, "rejected the key"), (BraveConnector, 429, "limit"),
    (ExaConnector, 401, "rejected the key"), (ExaConnector, 402, "out of credits"), (ExaConnector, 429, "rate limit"),
])
def test_errors_are_readable(connector, status, words):
    with pytest.raises(RuntimeError, match=words):
        connector("k", _client(lambda r: httpx.Response(status))).search("q", 2)


def test_the_same_page_from_two_services_is_one_result(monkeypatch):
    page = {"title": "Same page", "url": "https://same.example", "description": "Brave's words."}
    brave = BraveConnector("k", _client(lambda r: httpx.Response(200, json={"web": {"results": [page]}})))
    exa = ExaConnector("k", _client(lambda r: httpx.Response(200, json={"results": [
        {"title": "Same page", "url": "https://same.example", "highlights": ["Exa's words."]},
        {"title": "Another", "url": "https://another.example", "highlights": ["More."]}]})))
    results = combined_search([brave, exa])("q", 4)
    assert [s.url for s in results] == ["https://same.example", "https://another.example"]


def test_sources_switch_on_with_their_keys(monkeypatch):
    for k in ("TAVILY_API_KEY", "BRAVE_API_KEY", "EXA_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ROADMAP_UNDERWRITER_HACKER_NEWS", "off")
    assert enabled_sources() == []
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    monkeypatch.setenv("EXA_API_KEY", "k")
    assert [type(s).__name__ for s in enabled_sources()] == ["BraveConnector", "ExaConnector"]


class _Fake:
    def __init__(self, name, n, fail=False):
        self.name, self.n, self.fail = name, n, fail

    def search(self, query, max_results):
        from datetime import datetime, timezone

        from roadmap_underwriter.connectors.tavily import web_signal

        if self.fail:
            raise RuntimeError(f"{self.name} is down")
        return [web_signal(f"https://{self.name}.example/{i}", f"{self.name} {i}", "text", datetime.now(timezone.utc))
                for i in range(min(self.n, max_results))]


def test_sources_take_turns_and_more_sources_add_variety_not_volume():
    from roadmap_underwriter.connectors import MORE_SOURCES_FACTOR

    results = combined_search([_Fake("a", 4), _Fake("b", 4), _Fake("c", 4), _Fake("d", 4)])("q", 4)
    assert len(results) == 4 * MORE_SOURCES_FACTOR
    assert [r.title for r in results[:4]] == ["a 0", "b 0", "c 0", "d 0"], "first from each, then second from each"


def test_one_source_down_doesnt_stop_a_search():
    results = combined_search([_Fake("a", 2, fail=True), _Fake("b", 2)])("q", 2)
    assert [r.title for r in results] == ["b 0", "b 1"]
    with pytest.raises(RuntimeError, match="down"):
        combined_search([_Fake("a", 2, fail=True)])("q", 2)


def test_saving_swaps_the_file_in_whole(tmp_path):
    from roadmap_underwriter.demo import build_demo_book
    from roadmap_underwriter.models import Book, save_book_file

    path = tmp_path / "r.json"
    book = build_demo_book()
    save_book_file(path, book)
    save_book_file(path, book)
    assert Book.model_validate_json(path.read_text(encoding="utf-8")).project == book.project
    assert [p.name for p in tmp_path.iterdir()] == ["r.json"], "no temporary file left behind"
