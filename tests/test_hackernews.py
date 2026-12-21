import httpx
import pytest

from roadmap_underwriter.connectors import combined_search
from roadmap_underwriter.connectors.hackernews import HackerNewsConnector, signals_from_hits

STORY = {"objectID": "101", "_tags": ["story"], "title": "Show HN: Roadmap scoring with AI", "points": 42,
         "story_text": "We score <i>roadmap</i> items &amp; track outcomes.", "created_at": "2026-11-02T10:00:00Z"}
COMMENT = {"objectID": "202", "_tags": ["comment"], "story_title": "Ask HN: How do you validate roadmap bets?",
           "comment_text": "<p>Honestly we don&#x27;t. The roadmap is set in a quarterly offsite and nobody revisits the assumptions until it&#x27;s too late.",
           "created_at": "2026-10-01T09:00:00Z"}


def test_hits_become_clean_citable_signals():
    signals = signals_from_hits([
        STORY, COMMENT,
        {"objectID": "3", "_tags": ["comment"], "comment_text": "+1"},             # too short
        {"objectID": "4", "_tags": ["story"], "title": "Ignored", "points": 1},     # no engagement
        {"_tags": ["story"], "title": "No id", "points": 50},
    ])
    assert [s.id for s in signals] == ["hn:101", "hn:202"]
    story, comment = signals
    assert story.excerpt == "Show HN: Roadmap scoring with AI\n\nWe score roadmap items & track outcomes."
    assert comment.excerpt.startswith("Honestly we don't. The roadmap")
    assert comment.title.startswith("Hacker News comment on") and comment.url.endswith("item?id=202")
    assert comment.source == "hackernews" and comment.observed_at.year == 2026


def test_connector_searches_stories_and_comments():
    calls = []

    def handler(request):
        calls.append(dict(request.url.params))
        hits = [STORY] if request.url.params["tags"] == "story" else [COMMENT]
        return httpx.Response(200, json={"hits": hits})

    hn = HackerNewsConnector(client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert [s.id for s in hn.search("validate roadmap", 4)] == ["hn:101", "hn:202"]
    assert [c["tags"] for c in calls] == ["story", "comment"] and calls[0]["query"] == "validate roadmap"


def test_connector_errors_are_readable():
    hn = HackerNewsConnector(client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))))
    with pytest.raises(RuntimeError, match="HTTP 503"):
        hn.search("q")


class Fake:
    def __init__(self, result):
        self.result = result

    def search(self, query, max_results=4):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_combined_search_survives_one_source_failing():
    ok = signals_from_hits([STORY])
    assert combined_search([Fake(RuntimeError("down")), Fake(ok)])("q", 4) == ok
    with pytest.raises(RuntimeError, match="down"):
        combined_search([Fake(RuntimeError("down")), Fake(RuntimeError("also down"))])("q", 4)
