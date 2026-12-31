"""Roadmap Underwriter as a Claude connector (an MCP server on your own computer).

A chat can read your roadmaps and add what you tell it: context, notes from conversations, test results.
It can't change a rating: the same fixed rules score everything, and the app stays the record you read.
No model calls and no keys: it only reads and writes the roadmaps folder.

Run with `roadmap-underwriter mcp --data <your books folder>`; the Claude desktop app starts it for you.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from urllib.parse import quote

from roadmap_underwriter import store
from roadmap_underwriter.learning import covers, importance_of
from roadmap_underwriter.models import Book

INSTRUCTIONS = """Roadmap Underwriter keeps the user's product bets on their own computer: each roadmap item, what it \
depends on, the evidence for and against with quotes, and a rating from fixed rules. The app is the record; this \
connector lets you read it and add what the user tells you.

- Keep replies short: the call, the one or two things that would change it, and a link to open it in the app. \
Don't paste whole bets or evidence lists back into the chat.
- Ratings, calls and statuses come from the app's rules. Report them; never estimate, argue up or invent one.
- Quote evidence only as the tools return it, with its source.
- When the user tells you something that matters (a customer said X, we decided Y, the test showed Z), offer to \
add it, using their words. Say where it went and that the app will re-assess it when they choose.
- Nothing here calls a model or searches the web. For a fresh assessment, a web search or a competitor map, point \
them to the app."""

WRITE_NOTE = "Saved to the roadmap. The rating has been re-scored where the evidence changed; open the app to see it."


def _data() -> Path:
    return store.data_dir()


def _app() -> str:
    return os.environ.get("ROADMAP_UNDERWRITER_URL", "http://127.0.0.1:8000").rstrip("/")


def _link(book_id: str, bet_id: str | None = None, view: str | None = None) -> str:
    parts = [f"book={quote(book_id)}"]
    if bet_id:
        parts.append(f"bet={quote(bet_id)}")
    if view:
        parts.append(f"view={view}")
    return f"{_app()}/#{'&'.join(parts)}"


def _book(roadmap_id: str) -> Book:
    if roadmap_id == "demo":  # read-only, for trying the connector before you have a roadmap
        from roadmap_underwriter.demo import build_demo_book

        return store.refresh(build_demo_book())
    try:
        return store.load(_data(), roadmap_id)
    except KeyError:
        raise ValueError(f"No roadmap called '{roadmap_id}'. Use list_roadmaps to see their ids.") from None


def _bet(book: Book, bet_id: str):
    bet = next((b for b in book.bets if b.id == bet_id), None)
    if not bet:
        raise ValueError(f"No bet '{bet_id}' on this roadmap. Use roadmap_overview to see the bets.")
    return bet


def _rating(bet) -> str:
    return bet.risk_rating or "not rated"


def call_now(book: Book, bet) -> str:
    """The call as the bet page shows it: the value-and-cost suggestion if there are numbers, else from evidence."""
    if not bet.assumptions:
        return "Not assessed yet. Re-assess in the app to find what it depends on."
    row = next((r for r in book.portfolio if r.get("bet_id") == bet.id), None)
    if row and row.get("suggestion") != "numbers":
        return f"{row['label']}. {row['reason']}"
    vital = [a for a in bet.assumptions if importance_of(a) == "high"]
    against = sum(a.status == "contradicted" for a in vital)
    open_ = sum(a.status != "holding" for a in vital)
    if book.stakes == "side":
        if against:
            return "Worth a rethink. The evidence goes against something it depends on."
        if open_:
            return f"Still open. {open_} thing(s) it depends on are unproven: worth finding out as you build."
        return "Holding up. Nothing it depends on is in doubt."
    if against:
        return f"Doesn't stand up yet. The evidence goes against {against} assumption(s) it can't do without."
    if open_:
        return f"Not ready to back. {open_} assumption(s) it can't do without are unproven."
    if all(a.status == "holding" for a in bet.assumptions):
        return "Well supported. Nothing it depends on is in doubt."
    return "Mostly supported. The doubts left are about things that matter less."


def _tests_for(book: Book, assumption_id: str) -> list[dict]:
    return [e for e in book.experiments if assumption_id in covers(e) and e.get("status") != "dropped"]


def _check_line(e: dict | None) -> str:
    if not e:
        return "No check planned."
    if e.get("status") == "done":
        return f"Tested ({e.get('outcome')}): {e.get('result', '')[:200]}"
    return f"{str(e.get('status', 'planned')).capitalize()} check: {e.get('title')}" + (
        f". Counts if: {e['success']}" if e.get("success") else "")


def _signal_title(book: Book, signal_id: str) -> tuple[str, str | None]:
    s = next((x for x in book.signals if x.id == signal_id), None)
    return (s.title, s.url) if s else (signal_id, None)


def _writable(roadmap_id: str) -> None:
    if roadmap_id == "demo":
        raise ValueError("The demo is read-only. Save a copy of it in the app first.")


def _change(roadmap_id: str, change) -> dict:
    """Read, change and save one roadmap under the shared lock, so it can't clash with a job in the app."""
    _writable(roadmap_id)
    try:
        with store.book_lock(_data(), roadmap_id):
            book = _book(roadmap_id)
            result = change(book)
            store.save(_data(), roadmap_id, book)
    except store.Busy as exc:
        raise ValueError(str(exc)) from None
    return result


# --- The tools, as plain functions (tested directly) ---------------------------------------------


def list_roadmaps() -> list[dict]:
    out = []
    for book_id, book in store.list_books(_data()):
        out.append({
            "roadmap_id": book_id, "name": book.project, "bets": len(book.bets),
            "assessed": book.assessed_at.date().isoformat() if book.assessed_at else None,
            "changed_since_assessed": book.needs_reassessment,
            "open_in_app": _link(book_id),
        })
    if not out:
        out.append({"note": f"No roadmaps of yours in {_data().resolve()}. Create one in the app, or check that the "
                            "--data folder in the connector's settings is the app's books folder."})
    out.append({"roadmap_id": "demo", "name": "Ledgerly (demo)", "read_only": True, "open_in_app": _link("demo")})
    return out


def roadmap_overview(roadmap_id: str) -> dict:
    book = _book(roadmap_id)
    flags = {f.bet_id: f for f in sorted(book.flags, key=lambda f: f.raised_at)}
    return {
        "name": book.project,
        "stage": book.stage.value if hasattr(book.stage, "value") else book.stage,
        "at_stake": book.stakes or "not said",
        "trying_to_find_out": book.learning_goal or None,
        "changed_since_assessed": book.pending or ([] if not book.needs_reassessment else ["yes"]),
        "bets": [{
            "bet_id": b.id, "title": b.title, "horizon": b.horizon.value, "rating": _rating(b),
            "confidence": round(b.confidence, 2), "call": call_now(book, b),
            "latest_flag": f"{flags[b.id].direction}: {flags[b.id].explanation}" if b.id in flags else None,
        } for b in book.bets],
        "open_in_app": _link(roadmap_id),
    }


def get_bet(roadmap_id: str, bet_id: str) -> dict:
    book = _book(roadmap_id)
    bet = _bet(book, bet_id)
    risks = [r for r in book.risks if r.get("bet_id") == bet.id and r.get("status") != "holding"][:3]

    def evidence(a):
        out = []
        for link in a.links:
            title, url = _signal_title(book, link.signal_id)
            out.append({"stance": link.stance.value, "quote": link.quote, "source": title, "url": url,
                        "verified": link.verified, "trust": link.trust, "why": link.rationale})
        return out

    overlaps = [c.name for c in book.competitors if any(o.bet_id == bet.id for o in c.overlaps)]
    e = bet.economics
    return {
        "title": bet.title, "horizon": bet.horizon.value, "rating": _rating(bet), "confidence": round(bet.confidence, 2),
        "call": call_now(book, bet),
        "what_would_change_it": [{
            "assumption_id": r["assumption_id"], "statement": r["statement"], "status": r["status"],
            "why_it_matters": r["reason"], "check": _check_line((_tests_for(book, r["assumption_id"]) or [None])[-1]),
        } for r in risks],
        "assumptions": [{
            "assumption_id": a.id, "statement": a.statement, "status": a.status, "confidence": round(a.confidence, 2),
            "importance": importance_of(a), "unstated": a.unstated, "evidence": evidence(a),
        } for a in bet.assumptions],
        "why_in_your_words": bet.why or None,
        "case": bet.case or None,
        "value_and_cost": None if not e else {
            "value_per_year": e.value_per_year, "cost_weeks": e.cost_weeks, "currency": book.currency,
            "time_budget_hours": e.time_budget_hours, "set_by": e.set_by},
        "competitors_overlapping": overlaps,
        "tickets": bet.tickets,
        "open_in_app": _link(roadmap_id, bet.id),
    }


def riskiest_assumptions(roadmap_id: str, limit: int = 8) -> dict:
    book = _book(roadmap_id)
    titles = {b.id: b.title for b in book.bets}
    rows = book.risks[: max(1, min(limit, 25))]
    return {
        "ranked_by": "fixed rules: how much the bet depends on it, times how untested it is, a little more for Now than Later",
        "assumptions": [{
            "assumption_id": r["assumption_id"], "bet": titles.get(r["bet_id"], r["bet_id"]), "bet_id": r["bet_id"],
            "statement": r["statement"], "status": r["status"], "importance": r["importance"],
            "why": r["reason"], "check": _check_line((_tests_for(book, r["assumption_id"]) or [None])[-1]),
        } for r in rows],
        "open_in_app": _link(roadmap_id, view="learn"),
    }


def list_tests(roadmap_id: str) -> dict:
    book = _book(roadmap_id)
    return {"tests": [{
        "test_id": e["id"], "title": e.get("title"), "status": e.get("status"), "method": e.get("method") or None,
        "counts_if": e.get("success") or None, "assumption_ids": covers(e),
        "result": e.get("result") if e.get("status") == "done" else None,
    } for e in book.experiments if e.get("status") != "dropped"]}


def add_context(roadmap_id: str, text: str, bet_id: str | None = None) -> dict:
    from roadmap_underwriter import edits

    def change(book):
        prefix = ""
        if bet_id:
            prefix = f'About "{_bet(book, bet_id).title}": '
        signal = edits.add_context(book, prefix + text)
        return {"added": signal.id, "note": "Added as context. It's used the next time the roadmap is re-assessed "
                                             "in the app, which now shows that something changed.",
                "open_in_app": _link(roadmap_id, bet_id)}

    return _change(roadmap_id, change)


def add_note(roadmap_id: str, assumption_id: str, text: str, source: str, stance: str, trust: str = "medium",
             on: str | None = None) -> dict:
    from roadmap_underwriter import notes

    try:
        day = date.fromisoformat(on) if on else None
    except ValueError:
        raise ValueError("Give the date as YYYY-MM-DD.") from None

    def change(book):
        note = notes.add_note(book, assumption_id, text, source, stance, trust, day)
        bet = next(b for b in book.bets if any(a.id == assumption_id for a in b.assumptions))
        a = next(a for a in bet.assumptions if a.id == assumption_id)
        return {"added": note.id, "assumption_now": a.status, "bet_rating_now": _rating(bet), "note": WRITE_NOTE,
                "open_in_app": _link(roadmap_id, bet.id)}

    return _change(roadmap_id, change)


def record_test_result(roadmap_id: str, test_id: str, result: str, outcome: str, trust: str = "medium") -> dict:
    from roadmap_underwriter import learning

    def change(book):
        e = learning.record_result(book, test_id, result, outcome, trust)
        return {"recorded": e["id"], "assumptions": covers(e), "note": WRITE_NOTE,
                "open_in_app": _link(roadmap_id, view="learn")}

    return _change(roadmap_id, change)


# --- The server ---------------------------------------------------------------------------------


def build_server():
    try:  # MCP SDK 2.x
        from mcp.server.mcpserver import MCPServer as Server
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError:  # 1.x
        from mcp.server.fastmcp import FastMCP as Server
        from mcp.server.fastmcp.exceptions import ToolError

    def plain(fn, *args):  # a mistake goes back to Claude in plain words, not as a crash
        try:
            return fn(*args)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
    from mcp.types import ToolAnnotations

    server = Server("roadmap-underwriter", instructions=INSTRUCTIONS)
    reads = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    adds = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

    @server.tool(name="list_roadmaps", annotations=reads)
    def list_roadmaps_tool() -> list[dict]:
        """List the roadmaps saved in Roadmap Underwriter, most recently changed first."""
        return plain(list_roadmaps)

    @server.tool(name="roadmap_overview", annotations=reads)
    def roadmap_overview_tool(roadmap_id: str) -> dict:
        """One roadmap at a glance: each bet with its rating, the call as it stands, and the latest flag."""
        return plain(roadmap_overview, roadmap_id)

    @server.tool(name="get_bet", annotations=reads)
    def get_bet_tool(roadmap_id: str, bet_id: str) -> dict:
        """One bet: the call, what would change it, each assumption with its quoted evidence, value and cost."""
        return plain(get_bet, roadmap_id, bet_id)

    @server.tool(name="riskiest_assumptions", annotations=reads)
    def riskiest_assumptions_tool(roadmap_id: str, limit: int = 8) -> dict:
        """The assumptions most likely to change decisions on this roadmap, ranked by fixed rules."""
        return plain(riskiest_assumptions, roadmap_id, limit)

    @server.tool(name="list_tests", annotations=reads)
    def list_tests_tool(roadmap_id: str) -> dict:
        """Tests planned, running or done on this roadmap, with the assumptions each one settles."""
        return plain(list_tests, roadmap_id)

    @server.tool(name="add_context", annotations=adds)
    def add_context_tool(roadmap_id: str, text: str, bet_id: str | None = None) -> dict:
        """Add context or a correction in the user's words, for the whole roadmap or one bet. Used at the next
        re-assessment in the app. Only add what the user has said or confirmed."""
        return plain(add_context, roadmap_id, text, bet_id)

    @server.tool(name="add_note", annotations=adds)
    def add_note_tool(roadmap_id: str, assumption_id: str, text: str, source: str, stance: str,
                      trust: str = "medium", on: str | None = None) -> dict:
        """Add evidence from a conversation the user had (a customer call, a stakeholder, a sales demo) to one
        assumption. text: what was said or seen, in the user's words. source: who or where, e.g. "Call with Acme's
        finance lead". stance: "supports" or "contradicts". trust: "low", "medium" or "high" as the user judges it.
        on: the date it happened, YYYY-MM-DD. Only add what the user has told you."""
        return plain(add_note, roadmap_id, assumption_id, text, source, stance, trust, on)

    @server.tool(name="record_test_result", annotations=adds)
    def record_test_result_tool(roadmap_id: str, test_id: str, result: str, outcome: str,
                                trust: str = "medium") -> dict:
        """Record what happened in a test the user ran. outcome: "supports", "contradicts" or "inconclusive".
        Becomes evidence on every assumption the test covers, and the bets are re-scored by the app's rules."""
        return plain(record_test_result, roadmap_id, test_id, result, outcome, trust)

    return server


def run(data: Path | None = None, app_url: str | None = None) -> None:
    if data:
        os.environ["ROADMAP_UNDERWRITER_DATA"] = str(data)
    if app_url:
        os.environ["ROADMAP_UNDERWRITER_URL"] = app_url
    build_server().run()  # stdio: the Claude desktop app talks to it through its input and output
