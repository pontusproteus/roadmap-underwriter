"""Re-assessment: revise an existing assessment in light of your context and edits.

Rather than starting again, the model is shown the current bets and assumptions
with their ids and asked to revise them. Anything it keeps keeps its id, so:

- your notes, web and Hacker News evidence carry over to the same assumption;
- competitor overlaps, positioning and flags stay attached to the same bet;
- your own edits (marked `edited`) keep your wording, title and horizon.

The model may drop bets or assumptions your context shows are wrong, and add new
ones. Answers and context ("clar:" sources) take precedence over the documents.
"""

from __future__ import annotations

import copy
import re
from datetime import datetime, timezone

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Assumption, Bet, Book, Change, Horizon
from roadmap_underwriter.underwriter import (
    LATER_QUESTIONS,
    SCHEMA,
    SYSTEM,
    build_assumption,
    build_questions,
    format_prompt,
    pick_tickets,
    score_bet,
    ticket_keys,
)

CARRIED = ("note", "web", "hackernews", "customer", "code", "experiment")  # evidence the model didn't produce from the documents

REVISE = """

This roadmap has been assessed before. The current assessment is below. Revise it \
in light of the sources, above all the team's answers and context ("clar:" sections).

{current}

Rules for revising:
- Give every bet and assumption an "id". Use the existing id when it's the same bet \
or assumption, even if you reword it. Use "" for a new one.
- Leave out bets and assumptions the team's context shows are wrong or not on the roadmap.
- Items marked "edited by the team" were changed by a person: keep them, with their \
wording, unless the team's own context contradicts them.
- Re-check all evidence from the documents and context.
- Ask new questions only about what's still unclear. After a re-assessment, asking none is \
the usual and expected result: ask one only if something new (a new source, a new bet, or \
an answer that opened a new gap) left an important assumption genuinely undecided. Never \
ask again about an assumption that already has an answered or "don't know yet" question."""


def _current(book: Book) -> str:
    lines = []
    for bet in book.bets:
        mark = (", added by the team: keep it, and find what it depends on" if bet.added and not bet.assumptions
                else ", edited by the team" if bet.edited else (", inferred" if bet.inferred else ""))
        lines.append(f"- {bet.id} [{bet.horizon.value}{mark}] {bet.title}" + (f" (tickets: {', '.join(bet.tickets)})" if bet.tickets else ""))
        if bet.why:
            lines.append(f"    Why the team thinks it's worth doing, in their words: {bet.why}")
        for a in bet.assumptions:
            lines.append(f"    - {a.id} [{a.type.value}{', edited by the team' if a.edited else ''}] {a.statement}")
    answered = [q for q in book.questions if q.answer_id]
    if answered:
        lines.append("\nQuestions already answered (answers are in the clar: sources):")
        lines += [f"- {q.question} (answer: {q.answer_id})" for q in answered]
    unknown = [q for q in book.questions if q.unknown and not q.answer_id]
    if unknown:
        lines.append("\nQuestions the team says it doesn't know the answer to yet (don't ask these again):")
        lines += [f"- {q.question}" for q in unknown]
    return "\n".join(lines) or "(no bets)"


def _changes(before: dict[str, tuple[str, Assumption]], bets: list[Bet]) -> list[Change]:
    """Assumptions whose status moved, appeared or went, and the answers newly cited for them."""
    changes, seen = [], set()
    for bet in bets:
        for a in bet.assumptions:
            seen.add(a.id)
            old = before.get(a.id, (None, None))[1]
            old_clar = {l.signal_id for l in old.links if l.verified} if old else set()
            answers = list(dict.fromkeys(
                l.signal_id for l in a.links if l.verified and l.signal_id.startswith("clar:") and l.signal_id not in old_clar
            ))
            if old is None or old.status != a.status or answers:
                changes.append(Change(bet_id=bet.id, assumption_id=a.id, statement=a.statement,
                                      before=old.status if old else None, after=a.status, answers=answers))
    for a_id, (bet_id, old) in before.items():
        if a_id not in seen:
            changes.append(Change(bet_id=bet_id, assumption_id=a_id, statement=old.statement, before=old.status, after=None))
    return changes


def _norm(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(title).lower()).strip()


def _schema_with_ids() -> dict:
    schema = copy.deepcopy(SCHEMA)
    bet = schema["properties"]["bets"]["items"]
    bet["properties"]["id"] = {"type": "string"}
    bet["required"] = ["id", *bet["required"]]
    assumption = bet["properties"]["assumptions"]["items"]
    assumption["properties"]["id"] = {"type": "string"}
    assumption["required"] = ["id", *assumption["required"]]
    return schema


def reassess(book: Book, llm: LLM, now: datetime | None = None) -> Book:
    """Revise `book` in place. Returns it."""
    sources = [s for s in book.signals if s.source in ("document", "clarification")]
    by_id = {s.id: s for s in book.signals}
    before = {a.id: (b.id, a) for b in book.bets for a in b.assumptions}
    prompt = format_prompt(sources, book.stage, book.learning_goal, LATER_QUESTIONS, idea=book.from_idea and len(book.bets) == 0,
                           stakes=book.stakes, build=book.build) + REVISE.format(current=_current(book))
    result = llm.complete_json(SYSTEM, prompt, _schema_with_ids())

    old_bets = {b.id: b for b in book.bets}
    old_assumptions = {a.id: a for b in book.bets for a in b.assumptions}
    used_bets: set[str] = set()
    used_assumptions: set[str] = set()

    def new_bet_id() -> str:
        n = 1
        taken = set(old_bets) | used_bets
        while f"bet-{n}" in taken:
            n += 1
        return f"bet-{n}"

    owner = {a.id: b.id for b in book.bets for a in b.assumptions}

    def match_old_bet(raw: dict) -> Bet | None:
        """Which existing bet is this? The model's id, else the bet most of its kept
        assumptions came from, else a bet with the same title. Losing a bet's id would
        detach its competitor links, positioning and flags."""
        candidates = [old_bets.get(str(raw.get("id", "")).strip())]
        votes: dict[str, int] = {}
        for ra in raw.get("assumptions", []):
            bet_of = owner.get(str(ra.get("id", "")).strip())
            if bet_of:
                votes[bet_of] = votes.get(bet_of, 0) + 1
        if votes:
            candidates.append(old_bets[max(votes, key=votes.get)])
        title = _norm(raw.get("title", ""))
        candidates.append(next((b for b in book.bets if _norm(b.title) == title), None))
        return next((c for c in candidates if c and c.id not in used_bets), None)

    known = ticket_keys(book.signals)
    bets: list[Bet] = []
    for raw in result.get("bets", []):
        old = match_old_bet(raw)
        bet_id = old.id if old else new_bet_id()
        used_bets.add(bet_id)
        bet = Bet(
            id=bet_id,
            title=raw["title"],
            horizon=Horizon(str(raw.get("horizon") or "later").lower()),
            inferred=bool(raw.get("inferred")),
            tickets=pick_tickets(raw, known),
            case=raw.get("case", ""),
        )
        if old and old.edited:  # a person's title and horizon win
            bet.title, bet.horizon, bet.inferred, bet.edited = old.title, old.horizon, False, True
        if old and old.economics:  # value and cost belong to the bet, not to one assessment
            bet.economics = old.economics

        for ra in raw.get("assumptions", []):
            previous = old_assumptions.get(ra.get("id", ""))
            if previous and previous.id not in used_assumptions:
                a_id = previous.id
            else:
                n = len(bet.assumptions) + 1
                while f"{bet_id}-a{n}" in used_assumptions or f"{bet_id}-a{n}" in old_assumptions:
                    n += 1
                a_id, previous = f"{bet_id}-a{n}", None
            used_assumptions.add(a_id)
            a = build_assumption(ra, a_id, by_id)
            if previous:
                a.links += [l for l in previous.links if by_id.get(l.signal_id) and by_id[l.signal_id].source in CARRIED]
                if previous.edited:
                    a.statement, a.type, a.edited = previous.statement, previous.type, True
                a.unstated = a.unstated or previous.unstated
                a.importance = a.importance or previous.importance
            bet.assumptions.append(a)
        score_bet(bet)
        bets.append(bet)

    # A person's own assumptions survive even if the model left them out.
    for old in book.bets:
        target = next((b for b in bets if b.id == old.id), None)
        if not target:
            continue
        for a in old.assumptions:
            if a.edited and a.id not in used_assumptions:
                target.assumptions.append(a)
                used_assumptions.add(a.id)
        score_bet(target)

    # A bet a person added is theirs to remove, so it survives even if the model left it out.
    for old in book.bets:
        if old.added and not any(b.id == old.id for b in bets):
            bets.append(old)
    for b in bets:
        prev = next((o for o in book.bets if o.id == b.id), None)
        if prev and prev.added:
            b.added = True
        if prev:
            b.why = prev.why  # the team's own words are theirs to change

    kept = {b.id for b in bets}
    book.bets = bets
    book.positioning = [p for p in book.positioning if p.bet_id in kept]
    book.flags = [f for f in book.flags if f.bet_id in kept]
    for comp in book.competitors:
        comp.overlaps = [o for o in comp.overlaps if o.bet_id in kept]
    # Answered and "don't know yet" questions stay; unanswered ones are replaced by at most two new ones.
    kept_q = [q for q in book.questions if q.answer_id or q.unknown]
    asked = {q.assumption_id for q in book.questions if q.assumption_id}  # one question per assumption, ever
    book.questions = kept_q + build_questions(result.get("questions", []), bets, LATER_QUESTIONS, asked)
    book.changes = _changes(before, bets)
    book.changes_at = now or datetime.now(timezone.utc)
    book.assessed_at = now or datetime.now(timezone.utc)
    book.needs_reassessment = False
    book.pending = []
    return book
