"""Your own evidence: notes from conversations, calls and meetings.

A note is attached to one assumption, as supporting it or going against it, with
a trust level you choose. It's stored like any other source, so it's cited, shown
in the source viewer and included in summaries. Trust changes how much it counts
(see underwriter.TRUST); the note itself is your words, so it's always "verified".
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timezone

from roadmap_underwriter.models import Book, Signal, SignalLink, Stance
from roadmap_underwriter.underwriter import TRUST, score_bet

MAX_TEXT, MAX_SOURCE = 2000, 120


def _assumption(book: Book, assumption_id: str):
    for bet in book.bets:
        for a in bet.assumptions:
            if a.id == assumption_id:
                return a
    raise ValueError("That assumption isn't in this roadmap.")


def _check(text: str, source: str, stance: str, trust: str) -> tuple[str, str]:
    text, source = text.strip(), " ".join(source.split())
    if not text:
        raise ValueError("Write what was said.")
    if len(text) > MAX_TEXT:
        raise ValueError(f"Keep the note under {MAX_TEXT} characters.")
    if not source:
        raise ValueError("Say where it came from, for example \u201cCall with a customer, 12 Dec\u201d.")
    if len(source) > MAX_SOURCE:
        raise ValueError(f"Keep where it came from under {MAX_SOURCE} characters.")
    if stance not in (Stance.SUPPORTS.value, Stance.CONTRADICTS.value):
        raise ValueError("Choose whether it supports the assumption or goes against it.")
    if trust not in TRUST:
        raise ValueError("Choose low, medium or high trust.")
    return text, source


def add_note(book: Book, assumption_id: str, text: str, source: str, stance: str, trust: str,
             on: date | None = None) -> Signal:
    assumption = _assumption(book, assumption_id)
    text, source = _check(text, source, stance, trust)
    when = datetime.combine(on, time(12), tzinfo=timezone.utc) if on else datetime.now(timezone.utc)
    note = Signal(id=f"note:{uuid.uuid4().hex[:8]}", source="note", title=source, url=None, excerpt=text, observed_at=when)
    book.signals.append(note)
    assumption.links.append(
        SignalLink(signal_id=note.id, stance=Stance(stance), rationale="Added by the team.", quote=text,
                   verified=True, trust=trust)
    )
    _rescore(book)
    return note


def set_trust(book: Book, note_id: str, trust: str) -> None:
    if trust not in TRUST:
        raise ValueError("Choose low, medium or high trust.")
    links = [link for b in book.bets for a in b.assumptions for link in a.links if link.signal_id == note_id]
    if not links:
        raise ValueError("That note isn't in this roadmap.")
    for link in links:
        link.trust = trust
    _rescore(book)


def remove_note(book: Book, note_id: str) -> None:
    if not note_id.startswith("note:") or note_id not in {s.id for s in book.signals}:
        raise ValueError("That note isn't in this roadmap.")
    book.signals = [s for s in book.signals if s.id != note_id]
    for bet in book.bets:
        for a in bet.assumptions:
            a.links = [link for link in a.links if link.signal_id != note_id]
    _rescore(book)


def _rescore(book: Book) -> None:
    for bet in book.bets:
        score_bet(bet)
