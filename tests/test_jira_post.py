import json

import httpx
import pytest

from roadmap_underwriter import jira_post
from roadmap_underwriter.connectors import jira
from roadmap_underwriter.connectors.boards import BoardError, BoardItem
from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.sources import apply_import


def test_draft_says_what_the_app_shows():
    book = build_demo_book()
    text = jira_post.draft_comment(book, "bet-1")
    assert "Rating E, confidence 32%" in text and "Weakest:" in text and "not holding" in text
    assert "Value and cost: about £180,000 a year and 10 team-weeks (estimated). Suggestion: test first." in text
    assert "Last change" in text and "evidence is in Roadmap Underwriter" in text


def test_suggests_the_ticket_the_bet_came_from():
    book = build_demo_book(with_web_check=False)
    apply_import(book, "jira", "PAY", "Jira: PAY", items=[
        BoardItem(key="PAY-7", title="Open-banking payment links", horizon="now", description="Card fees hurt."),
        BoardItem(key="PAY-9", title="Dark mode", horizon="later", description="Nice to have.")])
    assert jira_post.suggested_keys(book, "bet-1") == ["PAY-7"]
    assert jira_post.suggested_keys(book, "bet-99") == []


def test_post_comment_sends_adf(monkeypatch):
    monkeypatch.setenv("JIRA_SITE", "acme.atlassian.net")
    monkeypatch.setenv("JIRA_EMAIL", "me@acme.com")
    monkeypatch.setenv("JIRA_API_TOKEN", "tok")
    sent = {}

    def handler(req):
        if req.url.path.endswith("/myself"):
            return httpx.Response(200, json={"displayName": "Me"})
        sent["path"], sent["body"] = req.url.path, json.loads(req.content)
        return httpx.Response(201, json={"id": "1"})

    url = jira.JiraConnector(httpx.Client(transport=httpx.MockTransport(handler))).post_comment("PAY-7", "Line one\n\nLine two")
    assert url == "https://acme.atlassian.net/browse/PAY-7" and sent["path"] == "/rest/api/3/issue/PAY-7/comment"
    paragraphs = [p["content"][0]["text"] for p in sent["body"]["body"]["content"]]
    assert paragraphs == ["Line one", "Line two"]
    with pytest.raises(BoardError, match="issue key"):
        jira.JiraConnector(httpx.Client(transport=httpx.MockTransport(handler))).post_comment("not a key", "x")


def test_jira_comment_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.connectors.jira as jira_module
    import roadmap_underwriter.web.app as web_app

    posted = []

    class FakeJira:
        def post_comment(self, key, text):
            posted.append((key, text))
            return f"https://acme.atlassian.net/browse/{key}"

    monkeypatch.setattr(jira_module, "JiraConnector", FakeJira)
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    draft = client.get("/api/books/demo/bets/bet-1/jira-comment").json()
    assert draft["text"].startswith("Roadmap Underwriter assessment")
    res = client.post("/api/books/demo/bets/bet-1/jira-comment", json={"key": "pay-7", "text": "Edited by me"})
    assert res.status_code == 200, res.text
    assert posted == [("PAY-7", "Edited by me")], "exactly the text the user approved"
    record = client.get(f"/api/books/{res.json()['id']}").json()["jira_posts"][0]
    assert record["key"] == "PAY-7" and record["bet_id"] == "bet-1"
    assert client.post("/api/books/demo/bets/bet-1/jira-comment", json={"key": "PAY-7", "text": "  "}).status_code == 400
