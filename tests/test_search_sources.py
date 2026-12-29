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
