import json

import httpx
import pytest

from roadmap_underwriter.connectors import github as gh
from roadmap_underwriter.connectors import jira
from roadmap_underwriter.connectors.boards import BoardError, BoardItem, guess_horizon, items_to_markdown
from roadmap_underwriter.ingest import ingest


@pytest.mark.parametrize("column,labels,expected", [
    ("In Progress", [], "now"), ("To Do", [], "next"), ("Todo", [], "next"), ("Backlog", [], "later"),
    ("Done", [], "skip"), ("Ready for review", [], "now"), ("Q3 ideas", [], "later"), ("Mystery", [], "later"),
    ("Backlog", ["Now"], "now"),
])
def test_guess_horizon(column, labels, expected):
    assert guess_horizon(column, labels) == expected


def test_items_become_one_citable_section_each(tmp_path):
    items = [
        BoardItem(key="PAY-1", title="Pay by bank", column="In Progress", horizon="now",
                  description="## Why\nCard fees hurt.\n<!-- template -->", comments=["Customer X asked twice"]),
        BoardItem(key="PAY-2", title="Chasers", horizon="next", description=""),
        BoardItem(key="PAY-3", title="Left out", horizon="skip"),
    ]
    md = items_to_markdown("Acme", "Jira: PAY", items)
    assert "## Now" in md and "### PAY-1: Pay by bank" in md and "Left out" not in md
    assert "## Why" not in md and "template" not in md and "Customer X asked twice" in md
    path = tmp_path / "jira-pay.md"
    path.write_text(md, encoding="utf-8")
    titles = [s.title for s in ingest([path])]
    assert any("PAY-1" in t for t in titles) and any("PAY-2" in t for t in titles)


def test_adf_to_text():
    doc = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "Fees are "}, {"type": "text", "text": "2.9%"}]},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "one"}]}]}]},
    ]}
    text = jira.adf_to_text(doc)
    assert "Fees are 2.9%" in text and "- one" in text


def test_jql_for():
    assert jira.jql_for("pay") == "project = PAY AND statusCategory != Done ORDER BY Rank ASC"
    assert jira.jql_for('project = PAY AND labels = "roadmap"') == 'project = PAY AND labels = "roadmap"'


def _jira_env(monkeypatch):
    monkeypatch.setenv("JIRA_SITE", "acme.atlassian.net")
    monkeypatch.setenv("JIRA_EMAIL", "me@acme.com")
    monkeypatch.setenv("JIRA_API_TOKEN", "tok")


def _issue(key, status, summary="S"):
    return {"key": key, "fields": {"summary": summary, "status": {"name": status}, "labels": [],
                                   "description": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "D"}]}]},
                                   "comment": {"comments": [{"body": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "C"}]}]}}]}}}


def test_jira_reads_pages(monkeypatch):
    _jira_env(monkeypatch)
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        if "nextPageToken" not in req.url.params:
            return httpx.Response(200, json={"issues": [_issue("PAY-1", "In Progress")], "nextPageToken": "t2", "isLast": False})
        return httpx.Response(200, json={"issues": [_issue("PAY-2", "To Do")], "isLast": True})

    items = jira.JiraConnector(httpx.Client(transport=httpx.MockTransport(handler))).items("PAY")
    assert [(i.key, i.horizon, i.description, i.comments) for i in items] == [("PAY-1", "now", "D", ["C"]), ("PAY-2", "next", "D", ["C"])]
    assert items[0].url == "https://acme.atlassian.net/browse/PAY-1"
    assert seen[0].url.host == "acme.atlassian.net" and seen[0].url.path == "/rest/api/3/search/jql"
    assert seen[0].headers["authorization"].startswith("Basic ")


def test_jira_errors_are_readable(monkeypatch):
    _jira_env(monkeypatch)
    bad_auth = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    with pytest.raises(BoardError, match="credentials"):
        jira.JiraConnector(bad_auth).items("PAY")
    bad_jql = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"errorMessages": ["The value 'NOPE' does not exist"]})))
    with pytest.raises(BoardError, match="NOPE"):
        jira.JiraConnector(bad_jql).items("NOPE")
    monkeypatch.delenv("JIRA_API_TOKEN")
    with pytest.raises(BoardError, match="Settings"):
        jira.JiraConnector()


def test_github_repo_issues(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_x")

    def handler(req: httpx.Request):
        if req.url.path.endswith("/comments"):
            return httpx.Response(200, json=[{"body": "+1 from a customer"}])
        if req.url.params.get("page") == "2":
            return httpx.Response(200, json=[{"number": 3, "title": "Later thing", "body": None, "labels": [{"name": "later"}],
                                              "comments": 0, "html_url": "https://github.com/a/b/issues/3", "comments_url": ""}])
        return httpx.Response(200, headers={"link": '<https://api.github.com/repos/a/b/issues?page=2>; rel="next"'}, json=[
            {"number": 1, "title": "Now thing", "body": "Body", "labels": [], "milestone": {"title": "In progress"},
             "comments": 1, "html_url": "https://github.com/a/b/issues/1", "comments_url": "https://api.github.com/repos/a/b/issues/1/comments"},
            {"number": 2, "title": "A PR", "pull_request": {}, "labels": [], "comments": 0},
        ])

    items = gh.GitHubConnector(httpx.Client(transport=httpx.MockTransport(handler))).repo_items("https://github.com/a/b")
    assert [(i.key, i.horizon, i.comments) for i in items] == [("#1", "now", ["+1 from a customer"]), ("#3", "later", [])]


def test_github_project_board(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_x")

    def handler(req: httpx.Request):
        query = json.loads(req.content)["query"]
        assert req.headers["authorization"] == "Bearer ghp_x"
        if "organization(" in query:
            return httpx.Response(200, json={"data": {"organization": None}, "errors": [{"type": "NOT_FOUND", "message": "no org"}]})
        nodes = [
            {"isArchived": False, "status": {"name": "In Progress"},
             "content": {"__typename": "Issue", "title": "Live re-routing", "body": "b", "url": "u", "number": 7, "state": "OPEN",
                         "repository": {"name": "app"}, "labels": {"nodes": []}, "comments": {"nodes": [{"body": "c"}]}}},
            {"isArchived": False, "status": {"name": "Backlog"}, "content": {"__typename": "DraftIssue", "title": "Netherlands", "body": ""}},
            {"isArchived": False, "status": {"name": "Done"},
             "content": {"__typename": "Issue", "title": "Old", "state": "CLOSED", "number": 1, "repository": {"name": "app"}}},
        ]
        return httpx.Response(200, json={"data": {"user": {"projectV2": {"title": "Roadmap", "items": {
            "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}}}}})

    items = gh.GitHubConnector(httpx.Client(transport=httpx.MockTransport(handler))).project_items("https://github.com/users/me/projects/2")
    assert [(i.key, i.title, i.horizon) for i in items] == [("app#7", "Live re-routing", "now"), ("Draft 2", "Netherlands", "later")]


def test_github_needs_project_scope(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_x")
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={
        "errors": [{"type": "INSUFFICIENT_SCOPES", "message": "needs read:project"}]})))
    with pytest.raises(BoardError, match="read:project"):
        gh.GitHubConnector(client).project_items("acme/3")
    monkeypatch.delenv("GITHUB_TOKEN")
    with pytest.raises(BoardError, match="token"):
        gh.GitHubConnector().project_items("acme/3")


def test_parse_refs():
    assert gh.parse_project("https://github.com/orgs/acme/projects/3/views/1") == ("acme", 3)
    assert gh.parse_project("acme / 3") == ("acme", 3)
    assert gh.parse_repo("https://github.com/acme/app.git") == "acme/app"
    with pytest.raises(BoardError):
        gh.parse_repo("not a repo")


def test_import_api_and_assessing_imported_items(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.connectors.jira as jira_module
    import roadmap_underwriter.llm as llm_module
    import roadmap_underwriter.web.app as web_app

    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})

    class FakeJira:
        def __init__(self, *a):
            pass

        def items(self, query):
            return [BoardItem(key="PAY-1", title="Pay by bank", column="In Progress", horizon="now", description="Fees hurt.")]

    monkeypatch.setattr(jira_module, "JiraConnector", FakeJira)
    res = client.post("/api/import/items", json={"source": "jira", "query": "PAY"})
    assert res.status_code == 200, res.text
    loaded = res.json()
    assert loaded["source"] == "Jira: PAY" and loaded["items"][0]["horizon"] == "now"
    assert client.post("/api/import/items", json={"source": "trello", "query": "x"}).status_code == 400

    prompts = []

    class Fake:
        def complete_json(self, system, prompt, schema):
            prompts.append(prompt)
            return {"bets": [{"title": "Pay by bank", "horizon": "now", "case": "", "assumptions": []}], "questions": []}

    monkeypatch.setattr(web_app, "live_enabled", lambda: True)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    monkeypatch.setattr(llm_module, "AnthropicLLM", Fake)
    res = client.post("/api/underwrite", data={"project": "Acme", "imported": json.dumps(loaded["items"]), "import_source": loaded["source"],
                                               "import_kind": "jira", "import_query": "PAY"})
    assert res.status_code == 200, res.text
    record = client.get(f"/api/books/{res.json()['id']}").json()["imports"][0]
    assert record["query"] == "PAY" and record["document"] == "jira-pay.md", "so it can be updated later"
    assert "PAY-1: Pay by bank" in prompts[0] and "Fees hurt." in prompts[0] and 'id="doc:jira-pay.md#' in prompts[0]
    skipped = [dict(loaded["items"][0], horizon="skip")]
    assert client.post("/api/underwrite", data={"project": "Acme", "imported": json.dumps(skipped)}).status_code == 400


def test_jira_scoped_tokens_go_through_the_gateway(monkeypatch):
    _jira_env(monkeypatch)
    hosts = []

    def handler(req: httpx.Request):
        hosts.append((req.url.host, req.url.path))
        if req.url.path == "/_edge/tenant_info":
            return httpx.Response(200, json={"cloudId": "abc-123"})
        if req.url.host == "acme.atlassian.net":
            return httpx.Response(401)  # the site refuses a token with scopes
        assert req.url.path.startswith("/ex/jira/abc-123/rest/api/3/")
        if req.url.path.endswith("/myself"):
            return httpx.Response(200, json={"displayName": "Henry"})
        return httpx.Response(200, json={"issues": [_issue("KAN-1", "To Do")], "isLast": True})

    conn = jira.JiraConnector(httpx.Client(transport=httpx.MockTransport(handler)))
    assert conn.whoami() == "Henry"
    items = conn.items("KAN")
    assert items[0].url == "https://acme.atlassian.net/browse/KAN-1", "links still point at the site"
    assert ("api.atlassian.com", "/ex/jira/abc-123/rest/api/3/search/jql") in hosts


def test_jira_token_refused_both_ways(monkeypatch):
    _jira_env(monkeypatch)

    def handler(req):
        if req.url.path == "/_edge/tenant_info":
            return httpx.Response(200, json={"cloudId": "abc"})
        return httpx.Response(401)

    with pytest.raises(BoardError, match="copied in full"):
        jira.JiraConnector(httpx.Client(transport=httpx.MockTransport(handler))).whoami()
