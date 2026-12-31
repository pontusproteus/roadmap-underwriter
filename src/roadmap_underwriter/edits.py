"""Changes you make to an assessed roadmap, without calling the model.

- Direct edits to bets and assumptions. These apply immediately and are marked as
  yours, so a later re-assessment keeps them.
- Context: answers to the model's questions, and anything else you want it to know.
  Stored as sources ("clar:" ids) that it can cite and that take precedence over the
  original documents.
- Edits to the text of the original documents. Quotes are re-checked against the new
  text.

Context and document edits only take full effect on re-assessment (see reassess.py),
so they set `needs_reassessment`.
"""

from __future__ import annotations

import re

import uuid
from datetime import datetime, timezone

from roadmap_underwriter.ingest import split_sections
from roadmap_underwriter.models import Assumption, AssumptionType, Bet, Book, Horizon, Signal
from roadmap_underwriter.underwriter import _clean_statement, score_bet, verify_quote

MAX_TEXT = 4000


def mark_stale(book: Book, reason: str) -> None:
    """Note that a re-assessment is needed, and why, so the app can say what it would apply."""
    book.needs_reassessment = True
    if reason not in book.pending:
        book.pending.append(reason)


def _bet(book: Book, bet_id: str):
    for bet in book.bets:
        if bet.id == bet_id:
            return bet
    raise ValueError("That bet isn't on this roadmap.")


def _assumption(book: Book, assumption_id: str):
    for bet in book.bets:
        for a in bet.assumptions:
            if a.id == assumption_id:
                return bet, a
    raise ValueError("That assumption isn't on this roadmap.")


def _text(value: str, what: str, limit: int = MAX_TEXT) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError(f"Write the {what}.")
    if len(value) > limit:
        raise ValueError(f"Keep the {what} under {limit} characters.")
    return value


def rescore(book: Book) -> None:
    for bet in book.bets:
        score_bet(bet)


# --- Bets ------------------------------------------------------------------------------


def _why(text: str | None) -> str:
    text = (text or "").strip()
    if len(text) > MAX_TEXT:
        raise ValueError(f"Keep the reason under {MAX_TEXT} characters.")
    return text


def _tickets(value: str | list[str]) -> list[str]:
    items = value if isinstance(value, list) else re.split(r"[,\s]+", value or "")
    keys = [k.strip().upper() if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*-\d+", k.strip()) else k.strip() for k in items]
    keys = [k for k in keys if k]
    bad = [k for k in keys if not re.fullmatch(r"([A-Z][A-Z0-9]*-\d+|#\d+|[\w.-]+/[\w.-]+#\d+)", k)]
    if bad:
        raise ValueError(f"Write tickets as keys like KAN-12 or #34, separated by commas: {', '.join(bad[:3])} isn't one.")
    return list(dict.fromkeys(keys))[:50]


def edit_bet(book: Book, bet_id: str, title: str | None = None, horizon: str | None = None,
             why: str | None = None, tickets: str | list[str] | None = None) -> None:
    bet = _bet(book, bet_id)
    if title is not None:
        bet.title = _text(title, "bet's name", 200)
    if horizon is not None:
        if horizon not in {h.value for h in Horizon}:
            raise ValueError("Choose now, next or later.")
        bet.horizon = Horizon(horizon)
    if why is not None and _why(why) != bet.why:
        bet.why = _why(why)
        mark_stale(book, "bets")  # the model reads it at the next re-assessment
    if tickets is not None:
        bet.tickets = _tickets(tickets)
    bet.edited = True
    bet.inferred = False  # once you've shaped it, it's on your roadmap


def add_bet(book: Book, title: str, horizon: str, why: str = "") -> Bet:
    """A bet you add yourself. It starts unrated; re-assessing finds what it depends on and checks the
    evidence, using what you wrote about why it's worth doing."""
    if horizon not in {h.value for h in Horizon}:
        raise ValueError("Choose now, next or later.")
    title = _text(title, "bet's name", 200)
    if any(b.title.strip().lower() == title.lower() for b in book.bets):
        raise ValueError("There's already a bet with that name.")
    taken = {b.id for b in book.bets}
    n = len(book.bets) + 1
    while f"bet-{n}" in taken:
        n += 1
    bet = Bet(id=f"bet-{n}", title=title, horizon=Horizon(horizon), why=_why(why), edited=True, added=True,
              risk_rating="NR", confidence=0.5, confidence_note="Added by you. Re-assess to find what it depends on.")
    book.bets.append(bet)
    mark_stale(book, "bets")
    return bet


def remove_bet(book: Book, bet_id: str) -> None:
    _bet(book, bet_id)
    book.bets = [b for b in book.bets if b.id != bet_id]
    book.positioning = [p for p in book.positioning if p.bet_id != bet_id]
    book.flags = [f for f in book.flags if f.bet_id != bet_id]
    book.questions = [q for q in book.questions if q.bet_id != bet_id or q.answer_id]
    for comp in book.competitors:
        comp.overlaps = [o for o in comp.overlaps if o.bet_id != bet_id]


# --- Assumptions -----------------------------------------------------------------------


def edit_assumption(book: Book, assumption_id: str, statement: str | None = None, type: str | None = None) -> None:
    bet, a = _assumption(book, assumption_id)
    if statement is not None:
        a.statement = _clean_statement(_text(statement, "assumption", 500))
    if type is not None:
        if type not in {t.value for t in AssumptionType}:
            raise ValueError("Choose demand, competitive, effort or strategic.")
        a.type = AssumptionType(type)
    a.edited = True
    score_bet(bet)


def add_assumption(book: Book, bet_id: str, statement: str, type: str) -> Assumption:
    bet = _bet(book, bet_id)
    if type not in {t.value for t in AssumptionType}:
        raise ValueError("Choose demand, competitive, effort or strategic.")
    taken = {a.id for b in book.bets for a in b.assumptions}
    n = len(bet.assumptions) + 1
    while f"{bet_id}-a{n}" in taken:
        n += 1
    a = Assumption(
        id=f"{bet_id}-a{n}",
        statement=_clean_statement(_text(statement, "assumption", 500)),
        type=AssumptionType(type),
        confidence=0.5,
        base_confidence=0.5,  # neutral until evidence arrives; untested either way
        edited=True,
    )
    bet.assumptions.append(a)
    score_bet(bet)
    return a


def remove_assumption(book: Book, assumption_id: str) -> None:
    bet, _ = _assumption(book, assumption_id)
    bet.assumptions = [a for a in bet.assumptions if a.id != assumption_id]
    for flag in book.flags:
        flag.assumption_ids = [x for x in flag.assumption_ids if x != assumption_id]
    score_bet(bet)


# --- Context: answers and clarifications -----------------------------------------------


def add_context(book: Book, text: str, question_id: str | None = None) -> Signal:
    text = _text(text, "context")
    question = None
    if question_id:
        question = next((q for q in book.questions if q.id == question_id), None)
        if not question:
            raise ValueError("That question isn't on this roadmap.")
    signal = Signal(
        id=f"clar:{uuid.uuid4().hex[:8]}",
        source="clarification",
        title=f"Your answer: {question.question}" if question else "Your context",
        url=None,
        excerpt=text,
        observed_at=datetime.now(timezone.utc),
    )
    if question:
        if question.answer_id:  # answering again replaces the earlier answer
            book.signals = [s for s in book.signals if s.id != question.answer_id]
        question.answer_id = signal.id
        question.unknown = False
    book.signals.append(signal)
    mark_stale(book, "answers" if question else "context")
    return signal


def remove_context(book: Book, context_id: str) -> None:
    if not context_id.startswith("clar:") or context_id not in {s.id for s in book.signals}:
        raise ValueError("That context isn't on this roadmap.")
    book.signals = [s for s in book.signals if s.id != context_id]
    for q in book.questions:
        if q.answer_id == context_id:
            q.answer_id = None
    for bet in book.bets:
        for a in bet.assumptions:
            for link in a.links:
                if link.signal_id == context_id:
                    link.verified = False  # no longer backed by anything
    mark_stale(book, "context")
    rescore(book)


# --- The original documents ------------------------------------------------------------


def _doc_name(signal: Signal) -> str:
    return signal.id[len("doc:"):].rsplit("#", 1)[0]


def documents(book: Book) -> list[dict]:
    """Each source document's text, rebuilt from its sections for editing."""
    docs: dict[str, list[str]] = {}
    for s in book.signals:
        if s.source != "document":
            continue
        name = _doc_name(s)
        heading = s.title.split(" \u2014 ", 1)[1] if " \u2014 " in s.title else ""
        docs.setdefault(name, []).append(f"## {heading}\n\n{s.excerpt}" if heading else s.excerpt)
    return [{"name": name, "text": "\n\n".join(parts)} for name, parts in docs.items()]


def edit_document(book: Book, name: str, text: str, max_chars: int = 100_000) -> int:
    """Replace a document's text. Returns how many quotes can no longer be found."""
    text = _text(text, "document text", max_chars)
    old = [s for s in book.signals if s.source == "document" and _doc_name(s) == name]
    if not old:
        raise ValueError("That document isn't part of this roadmap.")
    now = datetime.now(timezone.utc)
    new = [
        Signal(id=f"doc:{name}#{i}", source="document", title=f"{name} \u2014 {head}" if head else name,
               url=None, excerpt=body, observed_at=now)
        for i, (head, body) in enumerate(split_sections(text), start=1)
    ]
    first = book.signals.index(old[0])
    kept = [s for s in book.signals if not (s.source == "document" and _doc_name(s) == name)]
    book.signals = kept[:first] + new + kept[first:]

    # Point each quote at whichever new section contains it; otherwise it's no longer evidence.
    new_ids = {s.id: s for s in new}
    lost = 0
    for bet in book.bets:
        for a in bet.assumptions:
            for link in a.links:
                if not link.signal_id.startswith(f"doc:{name}#"):
                    continue
                home = new_ids.get(link.signal_id)
                if home and verify_quote(link.quote, home):
                    link.verified = True
                    continue
                match = next((s for s in new if verify_quote(link.quote, s)), None)
                if match:
                    link.signal_id, link.verified = match.id, True
                else:
                    link.verified = False
                    lost += 1
    mark_stale(book, "documents")
    rescore(book)
    return lost


def set_stage(book: Book, stage: str | None = None, goal: str | None = None,
              stakes: str | None = None, build: str | None = None) -> None:
    """Change the product's stage or what the team is trying to find out.

    Both shape what the review asks, so a change marks the roadmap for re-assessment.
    """
    from roadmap_underwriter.models import Stage

    changed = False
    if stage is not None:
        try:
            new = Stage(stage.lower())
        except ValueError:
            raise ValueError("Stage must be exploring, validating or scaling.") from None
        changed |= new != book.stage
        book.stage = new
    if goal is not None:
        goal = goal.strip()[:500]
        changed |= goal != book.learning_goal
        book.learning_goal = goal
    from roadmap_underwriter.stage import BUILD, STAKES

    if stakes is not None:
        if stakes and stakes not in STAKES:
            raise ValueError("What's at stake must be side, team or company.")
        changed |= stakes != book.stakes
        book.stakes = stakes
    if build is not None:
        if build and build not in BUILD:
            raise ValueError("How it's built must be solo-ai, small or large.")
        changed |= build != book.build
        book.build = build
    if changed and book.assessed_at:
        mark_stale(book, "stage")


def set_unknown(book: Book, question_id: str, unknown: bool = True) -> None:
    """Mark a question as one the team can't answer yet. It's closed and won't be asked again.

    Nothing about the evidence changes, so this doesn't call for re-assessment.
    """
    question = next((q for q in book.questions if q.id == question_id), None)
    if not question:
        raise ValueError("That question isn't on this roadmap.")
    if unknown and question.answer_id:
        raise ValueError("This question already has an answer. Remove the answer first.")
    question.unknown = unknown
