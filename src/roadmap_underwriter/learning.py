"""Exploring: help get evidence, not just judge it.

At the exploring stage evidence is the scarce thing. This module works out which
assumptions to learn about first, suggests the cheapest test for each, keeps track
of experiments, turns their results into evidence, and drafts interview guides.

- Ranking is by fixed rules, like ratings: how much the bet depends on an
  assumption, times how untested it is, weighted a little by horizon.
- The model suggests tests and interview questions; you decide which to run.
- A result you record becomes evidence, quoted from your own write-up, with the
  trust you choose, and the bet is re-scored.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone

from pydantic import BaseModel

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Assumption, Bet, Book, Signal, SignalLink, Stance
from roadmap_underwriter.underwriter import score_bet

IMPORTANCE = {"high": 1.0, "medium": 0.6, "low": 0.3}
TYPE_IMPORTANCE = {"demand": "high", "strategic": "medium", "competitive": "medium", "effort": "medium"}
HORIZON = {"now": 1.0, "next": 0.85, "later": 0.7}
STATUSES = ("suggested", "planned", "running", "done", "dropped")
OUTCOMES = {"supports": Stance.SUPPORTS, "contradicts": Stance.CONTRADICTS, "inconclusive": Stance.NEUTRAL}


class Experiment(BaseModel):
    id: str
    bet_id: str
    assumption_id: str
    also: list[str] = []        # other assumptions the same test settles; one test, several answers
    title: str
    method: str = ""            # e.g. "Five customer conversations", "Landing page"
    plan: str = ""              # what you'll actually do
    success: str = ""           # what result would count as support, and what as against
    effort: str = ""            # rough effort, e.g. "a day"
    due: str = ""               # ISO date, optional
    status: str = "suggested"
    result: str = ""            # what happened, in your words
    outcome: str = ""           # supports, contradicts or inconclusive
    trust: str = "medium"
    signal_id: str = ""         # the evidence the result became
    created_at: datetime
    finished_at: datetime | None = None


class RiskRow(BaseModel):
    bet_id: str
    bet: str
    assumption_id: str
    statement: str
    importance: str
    status: str
    risk: float
    reason: str
    experiment: str = ""        # id of the open experiment for it, if any
    needs_test: bool = False


def importance_of(a: Assumption) -> str:
    return a.importance or TYPE_IMPORTANCE.get(a.type.value, "medium")


def covers(e: dict) -> list[str]:
    """Every assumption a test settles: its own, then any it was found to settle too."""
    return [e["assumption_id"]] + [a for a in e.get("also") or [] if a != e["assumption_id"]]


RISK_BAR = 0.5  # at or above this, an assumption that isn't holding should have a test, or a decision not to


def riskiest(book: Book) -> list[RiskRow]:
    """Every assumption, riskiest first: importance x uncertainty x horizon. Fixed rules.

    `needs_test` is the one rule the app uses everywhere (Next up, the step, the suggester):
    risky enough, not holding, and no test of any kind yet. A suggested test waiting for
    review, a finished one, or one you set aside with "Not now" all count as dealt with."""
    open_exp = {aid: e["id"] for e in book.experiments if e["status"] in ("planned", "running") for aid in covers(e)}
    covered = {aid for e in book.experiments for aid in covers(e)}
    rows = []
    for bet in book.bets:
        for a in bet.assumptions:
            imp = importance_of(a)
            uncertain = 1.0 if a.status in ("untested", "contradicted") else round(1 - a.confidence, 2)
            risk = round(IMPORTANCE[imp] * uncertain * HORIZON.get(bet.horizon.value, 0.8), 3)
            if a.status == "contradicted":
                reason = "The evidence goes against it" + (", and the bet fails without it." if imp == "high" else ".")
            elif a.status == "untested":
                reason = {"high": "Untested, and the bet fails without it.",
                          "medium": "Untested, and the bet would be badly hurt without it.",
                          "low": "Untested, but it matters less."}[imp]
            elif a.status == "weak":
                reason = "Only weakly supported so far."
            else:
                reason = "Holding."
            rows.append(RiskRow(bet_id=bet.id, bet=bet.title, assumption_id=a.id, statement=a.statement,
                                importance=imp, status=a.status, risk=risk, reason=reason,
                                experiment=open_exp.get(a.id, ""),
                                needs_test=a.status != "holding" and risk >= RISK_BAR and a.id not in covered))
    rows.sort(key=lambda r: -r.risk)
    return rows


def refresh(book: Book) -> None:
    book.risks = [r.model_dump() for r in riskiest(book)]


def _find(book: Book, assumption_id: str) -> tuple[Bet, Assumption]:
    for bet in book.bets:
        for a in bet.assumptions:
            if a.id == assumption_id:
                return bet, a
    raise ValueError("That assumption isn't on this roadmap.")


def _text(v, name: str, limit: int, required: bool = False) -> str:
    v = (v or "").strip()
    if required and not v:
        raise ValueError(f"Add {name}.")
    if len(v) > limit:
        raise ValueError(f"Keep {name} under {limit:,} characters.")
    return v


# --- Experiments ----------------------------------------------------------------------------

def add_experiment(book: Book, assumption_id: str, title: str, method: str = "", plan: str = "", success: str = "",
                   effort: str = "", due: str = "", status: str = "planned") -> dict:
    bet, a = _find(book, assumption_id)
    if due:
        try:
            date.fromisoformat(due)
        except ValueError:
            raise ValueError("Give the date as YYYY-MM-DD.") from None
    e = Experiment(id=f"x-{uuid.uuid4().hex[:8]}", bet_id=bet.id, assumption_id=a.id,
                   title=_text(title, "a name for the test", 200, required=True), method=_text(method, "the method", 200),
                   plan=_text(plan, "the plan", 2000), success=_text(success, "what would count", 1000),
                   effort=_text(effort, "the effort", 100), due=due, status=status if status in STATUSES else "planned",
                   created_at=datetime.now(timezone.utc))
    book.experiments.append(e.model_dump(mode="json"))
    return book.experiments[-1]


def update_experiment(book: Book, experiment_id: str, **fields) -> dict:
    e = next((x for x in book.experiments if x["id"] == experiment_id), None)
    if not e:
        raise ValueError("That test isn't on this roadmap.")
    if "status" in fields and fields["status"] is not None:
        if fields["status"] not in STATUSES or fields["status"] == "done":
            raise ValueError("Record a result to finish a test.")
        e["status"] = fields["status"]
    for key, limit in (("title", 200), ("method", 200), ("plan", 2000), ("success", 1000), ("effort", 100)):
        if fields.get(key) is not None:
            e[key] = _text(fields[key], key, limit, required=key == "title")
    if fields.get("due") is not None:
        if fields["due"]:
            try:
                date.fromisoformat(fields["due"])
            except ValueError:
                raise ValueError("Give the date as YYYY-MM-DD.") from None
        e["due"] = fields["due"]
    return e


def record_result(book: Book, experiment_id: str, result: str, outcome: str, trust: str = "medium",
                  now: datetime | None = None) -> dict:
    """Finish a test. What happened becomes evidence for or against its assumption, and the bet is re-scored."""
    e = next((x for x in book.experiments if x["id"] == experiment_id), None)
    if not e:
        raise ValueError("That test isn't on this roadmap.")
    if outcome not in OUTCOMES:
        raise ValueError("Say whether the result supports the assumption, goes against it, or was inconclusive.")
    if trust not in ("low", "medium", "high"):
        raise ValueError("Choose low, medium or high trust.")
    result = _text(result, "what happened", 4000, required=True)
    _find(book, e["assumption_id"])
    now = now or datetime.now(timezone.utc)
    sid = f"exp:{e['id']}"
    book.signals = [s for s in book.signals if s.id != sid]
    book.signals.append(Signal(id=sid, source="experiment", title=f"Test: {e['title']}",
                               url=None, excerpt=result, observed_at=now))
    quote = re.split(r"(?<=[.!?])\s+", result)[0][:300]
    for aid in covers(e):  # one result, evidence on every assumption the test settles
        try:
            bet, a = _find(book, aid)
        except ValueError:
            continue  # removed since the test was planned
        a.links = [l for l in a.links if l.signal_id != sid]  # recording again replaces the earlier result
        a.links.append(SignalLink(signal_id=sid, quote=quote, stance=OUTCOMES[outcome], verified=True, trust=trust,
                                  strength="direct", rationale=f"Result of a test you ran: {e['title']}."))
        score_bet(bet)
    e.update(status="done", result=result, outcome=outcome, trust=trust, signal_id=sid,
             finished_at=now.isoformat())
    return e


def remove_experiment(book: Book, experiment_id: str) -> None:
    e = next((x for x in book.experiments if x["id"] == experiment_id), None)
    if not e:
        raise ValueError("That test isn't on this roadmap.")
    if e.get("signal_id"):
        for bet in book.bets:
            for a in bet.assumptions:
                a.links = [l for l in a.links if l.signal_id != e["signal_id"]]
            score_bet(bet)
        book.signals = [s for s in book.signals if s.id != e["signal_id"]]
    book.experiments = [x for x in book.experiments if x["id"] != experiment_id]


# --- Suggesting tests -----------------------------------------------------------------------

TEST_SYSTEM = """You help an early-stage product team decide what to learn next. For each \
assumption you're given, suggest the cheapest test that would genuinely change their mind: \
conversations with the right people, a landing page or fake door, a manual version (a \
concierge test), a prototype shown to five people, a pre-order, desk research of what people \
already pay for. Prefer tests that measure what people do over what they say they'd do. Size \
each test in hours or days, not months. Plain British English, no jargon."""

TEST_PROMPT = """Product: {project}
{stage}

Assumptions to test, riskiest first:
{assumptions}

Tests the team already has (planned, running or suggested):
{existing}

Fewer, better tests are worth more than one per assumption. Where one test would settle \
several of these assumptions, give one test and list them all in assumption_ids. Where a \
test the team already has would settle an assumption, don't write a new one: give that \
test's id as reuse, the assumption in assumption_ids, and leave the other fields empty.

For each new test, give: assumption_ids, a short title, the method, the plan (two or three \
sentences: who, how many, what you'll show or ask), what result would count (say what would \
support it and what would go against it, with a number where you can), and the effort. \
Leave reuse empty for a new test."""

TEST_SCHEMA = {
    "type": "object",
    "properties": {
        "tests": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "reuse": {"type": "string"},
                    "assumption_ids": {"type": "array", "items": {"type": "string"}},
                    "title": {"type": "string"}, "method": {"type": "string"},
                    "plan": {"type": "string"}, "success": {"type": "string"}, "effort": {"type": "string"},
                },
                "required": ["reuse", "assumption_ids", "title", "method", "plan", "success", "effort"],
            },
        }
    },
    "required": ["tests"],
}


WAITING_CAP = 8  # suggestions waiting for review; past this, review before asking for more


def suggest_tests(book: Book, llm: LLM, limit: int = 8, only: list[str] | None = None) -> int:
    """Suggest tests for the riskiest assumptions that don't already have one. Returns how many
    new tests were suggested.

    The model sees the tests already there and reuses one where it would settle an assumption,
    and one new test can cover several assumptions. With `only`, just those assumptions (from
    one bet's "what would change this decision"), whatever their risk and however many
    suggestions wait; otherwise it stops once WAITING_CAP suggestions are waiting."""
    from roadmap_underwriter.stage import summary_rule

    waiting = sum(1 for e in book.experiments if e["status"] == "suggested")
    if only is None and waiting >= WAITING_CAP:
        raise RuntimeError(f"{waiting} suggested tests are already waiting for you. Plan the ones worth running "
                           "and set the rest aside with Not now, then ask for more.")
    room = len(only or []) or (WAITING_CAP - waiting)
    if only is not None:
        covered = {aid for e in book.experiments for aid in covers(e)}
        targets = [r for r in riskiest(book) if r.assumption_id in set(only) and r.status != "holding" and r.assumption_id not in covered][:limit]
    else:
        targets = [r for r in riskiest(book) if r.needs_test][:limit]
    if not targets:
        return 0
    listing = "\n".join(f"- {r.assumption_id} | bet: {r.bet} | {r.statement} ({r.status}, importance {r.importance})" for r in targets)
    live = [e for e in book.experiments if e["status"] in ("suggested", "planned", "running")]
    existing = "\n".join(f"- {e['id']} | {e['title']} ({e['status']}): {e.get('method', '')}" for e in live) or "(none)"
    raw = llm.complete_json(TEST_SYSTEM, TEST_PROMPT.format(project=book.project, stage=summary_rule(book),
                                                            assumptions=listing, existing=existing), TEST_SCHEMA)
    wanted = {r.assumption_id for r in targets}
    by_id = {e["id"]: e for e in live}
    n = 0
    for t in raw.get("tests", []):
        ids = [a for a in (t.get("assumption_ids") or []) if a in wanted]
        if not ids and t.get("assumption_id") in wanted:  # older answer shape
            ids = [t["assumption_id"]]
        if not ids:
            continue
        reuse = by_id.get((t.get("reuse") or "").strip())
        if reuse:
            reuse["also"] = list(dict.fromkeys((reuse.get("also") or []) + [a for a in ids if a not in covers(reuse)]))
            wanted -= set(ids)
            continue
        if n >= room or not (t.get("title") or "").strip():
            continue
        try:
            e = add_experiment(book, ids[0], t["title"], t.get("method", ""), t.get("plan", ""),
                               t.get("success", ""), t.get("effort", ""), status="suggested")
        except ValueError:
            continue
        e["also"] = ids[1:]
        wanted -= set(ids)
        n += 1
    return n


# --- Interview guide ------------------------------------------------------------------------

class GuideQuestion(BaseModel):
    question: str
    assumption_ids: list[str] = []
    listen_for: str = ""


class InterviewGuide(BaseModel):
    who: str
    opening: str
    questions: list[GuideQuestion]
    avoid: list[str] = []
    written_at: datetime


GUIDE_SYSTEM = """You write customer interview guides for early product discovery, in the \
spirit of The Mom Test: ask about people's past behaviour and real problems, never pitch the \
idea, never ask whether they'd use or pay for something hypothetical, and never lead. Questions \
are short, open and in everyday words. Plain British English."""

GUIDE_PROMPT = """Product idea: {project}
{stage}

Untested assumptions the conversations should shed light on:
{assumptions}

Write an interview guide:
- who: who to talk to, in one or two sentences, specific enough to find them
- opening: one or two sentences to start the conversation without pitching
- questions: 8 to 12, in a natural order; for each, the assumption ids it bears on and what to \
listen for (what answer would support or undermine the assumption)
- avoid: 3 to 5 questions people are tempted to ask that would give misleading answers"""

GUIDE_SCHEMA = {
    "type": "object",
    "properties": {
        "who": {"type": "string"}, "opening": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "object", "properties": {
            "question": {"type": "string"}, "assumption_ids": {"type": "array", "items": {"type": "string"}},
            "listen_for": {"type": "string"}}, "required": ["question", "assumption_ids", "listen_for"]}},
        "avoid": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["who", "opening", "questions", "avoid"],
}


def write_interview_guide(book: Book, llm: LLM, now: datetime | None = None) -> InterviewGuide:
    from roadmap_underwriter.stage import summary_rule

    rows = [r for r in riskiest(book) if r.status in ("untested", "weak", "contradicted")][:10]
    if not rows:
        raise ValueError("Every assumption already has evidence. There's nothing for interviews to test.")
    listing = "\n".join(f"- {r.assumption_id}: {r.statement} (bet: {r.bet})" for r in rows)
    raw = llm.complete_json(GUIDE_SYSTEM, GUIDE_PROMPT.format(project=book.project, stage=summary_rule(book), assumptions=listing), GUIDE_SCHEMA)
    known = {r.assumption_id for r in rows}
    guide = InterviewGuide(
        who=raw["who"].strip(), opening=raw["opening"].strip(),
        questions=[GuideQuestion(question=q["question"].strip(), listen_for=q.get("listen_for", "").strip(),
                                 assumption_ids=[x for x in q.get("assumption_ids", []) if x in known])
                   for q in raw.get("questions", []) if q.get("question", "").strip()][:15],
        avoid=[a.strip() for a in raw.get("avoid", []) if a.strip()][:6],
        written_at=now or datetime.now(timezone.utc),
    )
    book.interview_guide = guide.model_dump(mode="json")
    return guide
