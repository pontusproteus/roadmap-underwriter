"""Export a roadmap, one bet or a bet's card as a single, self-contained page.

The page is the app's own interface in read-only mode, with the roadmap embedded,
so it opens anywhere with no server. Nothing is published: you download the file
and decide where it goes.

By default the full text of your documents, notes and answers is left out. Each
source keeps only the passages quoted as evidence, so citations still open and
highlight. Web pages are public and are kept as they are.
"""

from __future__ import annotations

import json
from pathlib import Path

from roadmap_underwriter.models import Book

STATIC_INDEX = Path(__file__).parent / "web" / "static" / "index.html"
MARKER = "<script>\nconst $ ="
PRIVATE_SOURCES = ("document", "note", "clarification")
SCOPES = ("roadmap", "bet", "card")


def static_page(settings: dict) -> str:
    """The app's page in read-only mode, with `settings` set on window before it runs."""
    html = STATIC_INDEX.read_text(encoding="utf-8")
    if MARKER not in html:
        raise RuntimeError("index.html changed: update MARKER in export.py")
    # Escape "</" so embedded text can never close the script tag early.
    assignments = "".join(f"window.{k} = {json.dumps(v)};".replace("</", "<\\/") for k, v in settings.items())
    return html.replace(MARKER, f"<script>{assignments}</script>\n{MARKER}", 1)


def _only_bet(book: Book, bet_id: str) -> Book:
    if bet_id not in {b.id for b in book.bets}:
        raise ValueError("That bet isn't on this roadmap.")
    book.bets = [b for b in book.bets if b.id == bet_id]
    book.positioning = [p for p in book.positioning if p.bet_id == bet_id]
    book.flags = [f for f in book.flags if f.bet_id == bet_id]
    for comp in book.competitors:
        comp.overlaps = [o for o in comp.overlaps if o.bet_id == bet_id]
    book.competitors = [c for c in book.competitors if c.overlaps]
    book.summary = None  # it describes the whole roadmap
    return book


def _quotes_only(book: Book) -> None:
    """Replace private source text with just the passages quoted from it."""
    quoted: dict[str, list[str]] = {}
    for bet in book.bets:
        for a in bet.assumptions:
            for link in a.links:
                if link.verified and link.quote not in quoted.setdefault(link.signal_id, []):
                    quoted[link.signal_id].append(link.quote)
    kept = []
    for s in book.signals:
        if s.source not in PRIVATE_SOURCES:
            kept.append(s)
        elif quoted.get(s.id):
            s.excerpt = "\n\n[\u2026]\n\n".join(quoted[s.id])
            kept.append(s)
    book.signals = kept


def export_page(book: Book, scope: str = "roadmap", bet_id: str | None = None, include_sources: bool = False) -> str:
    if scope not in SCOPES:
        raise ValueError("Export a roadmap, a bet or a card.")
    if scope != "roadmap" and not bet_id:
        raise ValueError("Choose which bet to export.")
    book = book.model_copy(deep=True)
    if scope != "roadmap":
        book = _only_bet(book, bet_id)
    # Working material that isn't the result: questions, answers and the original texts.
    book.questions = []
    book.needs_reassessment = False
    book.pending = []
    if not include_sources:
        _quotes_only(book)
    view = {"roadmap": None, "bet": {"bet": bet_id}, "card": {"card": bet_id}}[scope]
    return static_page({
        "STATIC_DEMO": True,
        "EXPORTED": True,
        "EMBEDDED_BOOK": json.loads(book.model_dump_json()),
        "OPEN_VIEW": view,
    })
