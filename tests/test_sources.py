import json
from datetime import datetime, timezone

import httpx
import pytest

from roadmap_underwriter.connectors import github as gh
from roadmap_underwriter.connectors.boards import BoardItem
from roadmap_underwriter.connectors.github import RepoFile
from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.models import SignalLink
from roadmap_underwriter.sources import apply_import, document_name, repo_markdown
from roadmap_underwriter.underwriter import format_prompt, verify_quote


def items(*specs):
    return [BoardItem(key=k, title=t, horizon=h, description=d) for k, t, h, d in specs]


def test_add_board_source_to_existing_roadmap():
    book = build_demo_book(with_web_check=False)
    change = apply_import(book, "jira", "KAN", "Jira: KAN", items=items(
        ("KAN-1", "Quiet re-checks", "next", "Only tell me when a status changes."),
        ("KAN-2", "Left out", "skip", "x")))
    assert not change.updated_existing and change.added == ["KAN-1"]
    assert any(s.id.startswith("doc:jira-kan.md#") and "Only tell me" in s.excerpt for s in book.signals)
    assert book.imports[0].document == "jira-kan.md" and book.needs_reassessment
    with pytest.raises(ValueError):
        apply_import(book, "jira", "KAN", "Jira: KAN", items=items(("KAN-9", "x", "skip", "")))


def test_updating_a_board_source_keeps_quotes_and_marks_closed_items():
    book = build_demo_book(with_web_check=False)
    apply_import(book, "jira", "KAN", "Jira: KAN", items=items(
        ("KAN-1", "Quiet re-checks", "next", "Only tell me when a status changes."),
        ("KAN-2", "Linear import", "later", "Startups use Linear."),
        ("KAN-3", "Trello import", "later", "Cheap to build.")))
    section = next(s for s in book.signals if "Only tell me" in s.excerpt)
    a = book.bets[0].assumptions[0]
    a.links.append(SignalLink(signal_id=section.id, stance="supports", rationale="r",
                              quote="Only tell me when a status changes.", verified=True))

    change = apply_import(book, "jira", " kan ", "Jira: KAN", items=items(
        ("KAN-0", "New thing", "now", "Brand new."),
        ("KAN-1", "Quiet re-checks", "next", "Only tell me when a status changes."),
        ("KAN-2", "Linear import", "next", "Startups use Linear.")))
    assert change.updated_existing and change.added == ["KAN-0"] and change.changed == ["KAN-2"]
    assert change.closed == ["KAN-3"] and change.unchanged == 1 and change.quotes_lost == 0
    assert len(book.imports) == 1, "the same source is updated, not added twice"
    link = a.links[-1]
    home = next(s for s in book.signals if s.id == link.signal_id)
    assert link.verified and verify_quote(link.quote, home), "the quote follows its passage to its new section"
    text = " ".join(s.excerpt for s in book.signals if s.id.startswith("doc:jira-kan.md#"))
    assert "No longer open" in text and "Trello import" in " ".join(s.title for s in book.signals)


def test_repository_source():
    book = build_demo_book(with_web_check=False)
    files = [
        RepoFile(path="README.md", size=10, text="# Ledgerly\nInvoicing for small firms.\n## Setup\nRun it."),
        RepoFile(path="docs/decision-log.md", size=10, text="## 001 Pay by bank first\nCard fees hurt margins."),
        RepoFile(path="docs/secret-plans.md", size=10, text="Do not send", include=False),
        RepoFile(path="Structure and recent activity", size=0, kind="summary", text="40 commits in 90 days."),
    ]
    md = repo_markdown("acme/ledgerly", files)
    assert "## README.md: Ledgerly" in md and "## docs/decision-log.md: 001 Pay by bank first" in md
    assert "Do not send" not in md and "40 commits" in md

    change = apply_import(book, "github-code", "acme/ledgerly", "GitHub repository acme/ledgerly", files=files, repo="acme/ledgerly")
    assert document_name("github-code", "GitHub repository acme/ledgerly") == "repo-acme-ledgerly.md" == change.document
    assert book.imports[0].skipped == ["docs/secret-plans.md"]
    titles = [s.title for s in book.signals if s.id.startswith("doc:repo-acme-ledgerly.md#")]
    assert any("decision-log.md: 001" in t for t in titles)
    assert "never" in format_prompt(book.signals).split('"doc:repo-"', 1)[1][:600].lower()


def test_repo_code_reads_docs_not_code(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_x")
    big = "x" * 70_000
    tree = [{"type": "blob", "path": p, "size": 100} for p in [
        "README.md", "docs/decision-log.md", "docs/big.md", "src/app.py", "LICENSE.md", "CHANGELOG.md",
        "node_modules/x/README.md", "tests/test_app.py", "notes.md", "requirements.txt"]]

    def handler(req: httpx.Request):
        path = req.url.path
        if path == "/repos/acme/app":
            return httpx.Response(200, json={"default_branch": "main", "description": "Invoices", "created_at": "2026-01-01T00:00:00Z",
                                             "pushed_at": "2026-12-01T00:00:00Z", "open_issues_count": 2})
        if path.endswith("/git/trees/main"):
            return httpx.Response(200, json={"tree": tree})
        if path.endswith("/languages"):
            return httpx.Response(200, json={"Python": 900, "HTML": 100})
        if "/contents/" in path:
            assert req.headers["accept"] == "application/vnd.github.raw+json"
            name = path.split("/contents/", 1)[1]
            return httpx.Response(200, text=big if name == "docs/big.md" else f"# {name}\ntext")
        if path.endswith("/commits"):
            return httpx.Response(200, json=[{"commit": {"author": {"date": "2026-12-20T10:00:00Z"}, "message": "Add chasers\n\nbody"}}])
        if path.endswith("/pulls"):
            return httpx.Response(200, json=[{"merged_at": "2026-12-19T00:00:00Z", "title": "Pay by bank"}, {"merged_at": None, "title": "Abandoned"}])
        raise AssertionError(path)

    repo, files = gh.GitHubConnector(httpx.Client(transport=httpx.MockTransport(handler))).repo_code(
        "https://github.com/acme/app", now=datetime(2026, 12, 28, tzinfo=timezone.utc))
    paths = [f.path for f in files]
    assert repo == "acme/app"
    assert paths[:2] == ["README.md", "docs/decision-log.md"], "the README and decision records come first"
    assert "src/app.py" not in paths and "LICENSE.md" not in paths and "node_modules/x/README.md" not in paths
    assert "notes.md" in paths, "top-level Markdown is meant to be read"
    assert "requirements.txt" not in paths
    assert "CHANGELOG.md" in paths
    big_file = next(f for f in files if f.path == "docs/big.md")
    assert "[Cut here" in big_file.text and len(big_file.text) < 61_000
    summary = files[-1]
    assert summary.kind == "summary" and "Add chasers" in summary.text and "Pay by bank" in summary.text
    assert "Abandoned" not in summary.text and "1 look like tests" in summary.text and "Python 90%" in summary.text


def test_sources_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    body = {"source": "jira", "query": "KAN", "label": "Jira: KAN",
            "items": [{"key": "KAN-1", "title": "Quiet re-checks", "horizon": "next", "description": "d"}]}
    res = client.post("/api/books/demo/sources", json=body)
    assert res.status_code == 200, res.text
    assert res.json()["change"]["added"] == ["KAN-1"]
    book = client.get(f"/api/books/{res.json()['id']}").json()
    assert book["imports"][0]["label"] == "Jira: KAN" and book["needs_reassessment"]
    bad = dict(body, items=[dict(body["items"][0], horizon="skip")])
    assert client.post("/api/books/demo/sources", json=bad).status_code == 400
