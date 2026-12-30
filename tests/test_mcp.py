"""The Claude connector: reads roadmaps, adds what the user says, never changes a rating by hand."""


import pytest

from roadmap_underwriter import mcp_server as m
from roadmap_underwriter import store
from roadmap_underwriter.demo import build_demo_book


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("ROADMAP_UNDERWRITER_DATA", str(tmp_path))
    book = build_demo_book()
    book.project = "Ledgerly"
    store.save(tmp_path, "ledgerly", book)
    return tmp_path


def test_lists_roadmaps_with_links_and_the_demo(data):
    rows = m.list_roadmaps()
    assert rows[0]["roadmap_id"] == "ledgerly" and rows[0]["open_in_app"].endswith("#book=ledgerly")
    assert rows[-1]["roadmap_id"] == "demo" and rows[-1]["read_only"]


def test_overview_and_bet_report_the_rules_call(data):
    ov = m.roadmap_overview("ledgerly")
    assert {b["bet_id"] for b in ov["bets"]} == {b.id for b in build_demo_book().bets}
    bet = m.get_bet("ledgerly", "bet-1")
    assert bet["rating"] == ov["bets"][0]["rating"] and bet["call"]
    assert bet["what_would_change_it"] and all(x["status"] != "holding" for x in bet["what_would_change_it"])
    assert any(e["quote"] for a in bet["assumptions"] for e in a["evidence"])
    assert bet["open_in_app"].endswith("#book=ledgerly&bet=bet-1")


def test_riskiest_and_tests(data):
    r = m.riskiest_assumptions("ledgerly", limit=3)
    assert len(r["assumptions"]) == 3 and "fixed rules" in r["ranked_by"]
    assert "tests" in m.list_tests("ledgerly")


def test_adding_a_note_rescores_by_the_rules_and_saves(data):
    a = m.get_bet("ledgerly", "bet-1")["assumptions"][0]["assumption_id"]
    out = m.add_note("ledgerly", a, "Three payers said they'd use it.", "Calls with payers", "supports", "high",
                     "2026-12-20")
    assert out["added"].startswith("note:") and out["bet_rating_now"]
    saved = store.load(data, "ledgerly")
    assert any(s.id == out["added"] for s in saved.signals)


def test_context_names_the_bet_and_asks_for_reassessment(data):
    m.add_context("ledgerly", "Payers here are mostly small firms.", "bet-1")
    saved = store.load(data, "ledgerly")
    assert saved.needs_reassessment
    assert any(s.excerpt.startswith('About "') and "small firms" in s.excerpt for s in saved.signals)


def test_demo_is_read_only_and_mistakes_read_plainly(data):
    assert m.roadmap_overview("demo")["bets"]
    with pytest.raises(ValueError, match="read-only"):
        m.add_context("demo", "x")
    with pytest.raises(ValueError, match="No roadmap"):
        m.roadmap_overview("nope")
    with pytest.raises(ValueError, match="No bet"):
        m.get_bet("ledgerly", "bet-99")


def test_waits_for_a_job_in_the_app(data):
    with store.book_lock(data, "ledgerly"):
        with pytest.raises(ValueError, match="already changing"):
            m.add_context("ledgerly", "x")
    m.add_context("ledgerly", "Now it goes through.")  # lock released


def test_a_lock_left_by_a_stopped_process_is_cleared(data):
    import os, time

    lock = data / ".ledgerly.lock"
    lock.write_text("1")
    old = time.time() - store.STALE_LOCK_SECONDS - 60
    os.utime(lock, (old, old))
    m.add_context("ledgerly", "Goes through.")
    assert not lock.exists()


def test_app_refuses_while_the_connector_holds_the_roadmap(data, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", data)
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    with store.book_lock(data, "ledgerly"):
        res = client.post("/api/books/ledgerly/context", json={"text": "x"})
        assert res.status_code == 409 and "Claude" in res.json()["detail"]
    assert client.post("/api/books/ledgerly/context", json={"text": "x"}).status_code == 200
    assert client.get("/api/books/ledgerly/changed").json()["at"]


def test_server_lists_its_tools_over_stdio(data):
    pytest.importorskip("mcp")
    import asyncio
    import sys

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "roadmap_underwriter", "mcp", "--data", str(data)])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                init = await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                res = await s.call_tool("list_roadmaps", {})
                return init.instructions, names, res

    instructions, names, res = asyncio.run(go())
    assert "Ratings, calls and statuses come from the app's rules" in instructions
    assert names == {"list_roadmaps", "roadmap_overview", "get_bet", "riskiest_assumptions", "list_tests",
                     "add_context", "add_note", "record_test_result"}
    assert "ledgerly" in res.content[0].text
