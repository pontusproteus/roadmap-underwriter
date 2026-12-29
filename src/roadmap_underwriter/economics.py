"""Bet economics: what each bet is worth, what it costs, and what waiting costs.

Confidence says how sure we are; it doesn't say what to do. Putting a rough value
and cost next to it does. The numbers are rough on purpose: a range of "about
£200k a year, about 8 team-weeks" is enough to tell a bet worth backing from one
worth stopping.

- You can set the numbers yourself. The model can also estimate them as a
  starting point, from the roadmap's own evidence, saying how it got there. It
  never overwrites numbers you set.
- Suggestions come from fixed rules, not the model, so they're the same every time
  and you can see why each was made.
- Economics never change a rating. A valuable bet can still rest on weak evidence;
  the point is to see both.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from statistics import median

from pydantic import BaseModel

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Bet, Book, Economics

BACKED = 0.65   # confidence at which a bet counts as well supported (rating B or better)

# For a side project the same rules apply, said the way a maker would want to hear them:
# nobody is "stopping" a hobby, they're parking an idea.
SIDE_SUGGESTIONS = {
    "back": ("Go for it", "Worth your time, and what it rests on holds up."),
    "test": ("Try a small version first", "Could be worth a lot to you, but it's untested. Build the smallest version that would tell you."),
    "cheap": ("Worth it if it's quick", "Holds up, but worth less to you than the others."),
    "stop": ("Park it for now", "Worth less to you than the others, and what it rests on is thin. Come back to it later."),
    "numbers": ("Needs numbers", "Add a rough value and time to compare it."),
}

SUGGESTIONS = {
    "back": ("Back it", "Worth a lot and well supported."),
    "test": ("Test first", "Worth a lot, but the evidence is thin. Find the cheapest way to test it before committing."),
    "cheap": ("Do it if it's cheap", "Well supported, but worth less than the others."),
    "stop": ("Consider stopping", "Worth less than the others, and the evidence is thin or against it."),
    "numbers": ("Needs numbers", "Add a rough value and cost to compare it."),
}


class PortfolioRow(BaseModel):
    bet_id: str
    title: str
    confidence: float | None       # None when not rated
    value_per_year: float | None
    cost_weeks: float | None
    delay_per_month: float | None
    expected_value: float | None   # value x confidence
    urgency: float | None          # cost of delay per team-week: higher means do sooner
    suggestion: str
    label: str
    reason: str
    set_by: str = ""


def _confidence(bet: Bet) -> float | None:
    return None if bet.risk_rating in (None, "NR") else bet.confidence


def portfolio(book: Book) -> list[PortfolioRow]:
    """One row per bet, with a suggestion from fixed rules, sorted most urgent first."""
    priced = [b for b in book.bets if b.economics and b.economics.value_per_year is not None and b.economics.cost_weeks]
    mid = median(b.economics.value_per_year for b in priced) if priced else 0
    rows = []
    for bet in book.bets:
        e = bet.economics or Economics()
        conf = _confidence(bet)
        if e.value_per_year is None or not e.cost_weeks:
            key = "numbers"
        else:
            high_value = e.value_per_year >= mid
            supported = conf is not None and conf >= BACKED
            contradicted = any(a.status == "contradicted" for a in bet.assumptions)
            if high_value:
                key = "back" if supported else "test"
            else:
                key = "cheap" if supported and not contradicted else "stop"
        label, reason = (SIDE_SUGGESTIONS if book.stakes == "side" else SUGGESTIONS)[key]
        if key == "test" and conf is None and book.stakes != "side":
            reason = "Worth a lot, but nothing tests it yet. Find the cheapest way to test it before committing."
        rows.append(PortfolioRow(
            bet_id=bet.id, title=bet.title, confidence=conf,
            value_per_year=e.value_per_year, cost_weeks=e.cost_weeks, delay_per_month=e.delay_per_month,
            expected_value=round(e.value_per_year * (conf or 0)) if e.value_per_year is not None else None,
            urgency=round(e.delay_per_month / e.cost_weeks) if e.delay_per_month and e.cost_weeks else None,
            suggestion=key, label=label, reason=reason, set_by=e.set_by if bet.economics else "",
        ))
    order = {"back": 0, "test": 1, "cheap": 2, "stop": 3, "numbers": 4}
    rows.sort(key=lambda r: (order[r.suggestion], -(r.urgency or 0), -(r.value_per_year or 0)))
    return rows


def refresh(book: Book) -> None:
    """Recompute the derived portfolio rows stored on the book, for the page and shared copies."""
    book.portfolio = [r.model_dump() for r in portfolio(book)]


def set_economics(book: Book, bet_id: str, value_per_year=None, cost_weeks=None, delay_per_month=None, basis: str | None = None) -> None:
    """Set a bet's numbers by hand. Empty values clear them."""
    bet = next((b for b in book.bets if b.id == bet_id), None)
    if not bet:
        raise ValueError("That bet isn't on this roadmap.")

    def number(v, name):
        if v in (None, ""):
            return None
        try:
            n = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"The {name} must be a number.") from None
        if n < 0 or n > 1e12:
            raise ValueError(f"The {name} must be zero or more.")
        return n

    e = bet.economics.model_copy() if bet.economics else Economics()
    e.value_per_year = number(value_per_year, "value")
    e.cost_weeks = number(cost_weeks, "cost")
    e.delay_per_month = number(delay_per_month, "cost of delay")
    if basis is not None:
        e.basis = basis.strip()[:1000]
    e.set_by, e.updated_at = "you", datetime.now(timezone.utc)
    bet.economics = e if any(x is not None for x in (e.value_per_year, e.cost_weeks, e.delay_per_month)) or e.basis else None


# --- Estimating -------------------------------------------------------------------------

SYSTEM = """You help a product team put rough numbers on its roadmap bets, so it can weigh \
value against confidence. You estimate, you don't invent facts: base each estimate on the \
evidence in the digest (customer numbers, prices, effort notes, competitor moves) and say \
plainly when it's mostly a guess. Round numbers are right; false precision is wrong. \
Plain British English, no jargon."""

PROMPT = """Roadmap digest:

{digest}

Currency: {currency}
{context}
For each bet below, estimate:
- value_per_year: what it would be worth in a year if it works (extra revenue, revenue kept, \
or cost saved), in {currency}, as a round number. For an exploring product with no revenue, \
estimate the value to the people it's for and say so.
- cost_weeks: {cost_unit} to deliver a first version worth having{cost_note}
- delay_per_month: roughly how much value is lost for each month it ships later; higher when \
a competitor is moving, a deadline exists or customers are leaving
- basis: two or three sentences on how you got there, citing bet or source ids in square \
brackets, and saying what's a guess
- time_budget_hours: {budget_rule}

Bets: {bets}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "estimates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "bet_id": {"type": "string"},
                    "value_per_year": {"type": "number"},
                    "cost_weeks": {"type": "number"},
                    "delay_per_month": {"type": "number"},
                    "basis": {"type": "string"},
                    "time_budget_hours": {"type": "number"},
                },
                "required": ["bet_id", "value_per_year", "cost_weeks", "delay_per_month", "basis", "time_budget_hours"],
            },
        }
    },
    "required": ["estimates"],
}

_REF = re.compile(r"\[((?:bet-\d+)|(?:web|doc|hn|note|clar|code|cust|exp):[^\]]+)\]")


def estimate_economics(book: Book, llm: LLM, now: datetime | None = None) -> int:
    """Estimate value and cost for bets whose numbers you haven't set. Returns how many were estimated."""
    from roadmap_underwriter.summary import digest

    todo = [b for b in book.bets if not (b.economics and b.economics.set_by == "you")]
    if not todo:
        return 0
    from roadmap_underwriter.stage import context_rule

    side, solo = book.stakes == "side", book.build == "solo-ai"
    raw = llm.complete_json(SYSTEM, PROMPT.format(
        digest=digest(book), currency=book.currency, bets=", ".join(f"{b.id} ({b.title})" for b in todo),
        context=(context_rule(book.stakes, book.build) + "\n") if context_rule(book.stakes, book.build) else "",
        cost_unit="weeks of one person's work, with AI coding help" if solo else "team-weeks",
        cost_note=(". With AI coding tools a first version often takes days, not months: estimate for how it's "
                   "actually built, not how a large team used to work") if solo else "",
        budget_rule=("for a side project, the most hours worth putting in before the maker would want a sign it's "
                     "working (someone else using it, enjoying it, or the riskiest assumption checked); a break-even "
                     "on their own time. Base it on what the bet could give them, and say why in the basis")
                    if side else "0 (only used for side projects)"), SCHEMA)
    known = {b.id for b in book.bets} | {s.id for s in book.signals}
    by_id = {b.id: b for b in todo}
    now = now or datetime.now(timezone.utc)
    done = 0
    for est in raw.get("estimates", []):
        bet = by_id.get(est.get("bet_id"))
        if not bet:
            continue
        nums = [est.get(k) for k in ("value_per_year", "cost_weeks", "delay_per_month")]
        if any(not isinstance(n, (int, float)) or n < 0 for n in nums):
            continue
        basis = _REF.sub(lambda m: m.group(0) if m.group(1) in known else "", str(est.get("basis", ""))).strip()
        budget = est.get("time_budget_hours")
        bet.economics = Economics(value_per_year=float(nums[0]), cost_weeks=float(nums[1]) or None,
                                  delay_per_month=float(nums[2]), basis=re.sub(r"\s{2,}", " ", basis),
                                  time_budget_hours=float(budget) if side and isinstance(budget, (int, float)) and budget > 0 else None,
                                  set_by="model", updated_at=now)
        done += 1
    return done


def digest_lines(book: Book) -> list[str]:
    """Economics for the summary and directions digests."""
    rows = [r for r in portfolio(book) if r.suggestion != "numbers"]
    if not rows:
        return []
    c = book.currency
    lines = ["\nValue and cost (rough; suggestions come from fixed rules, not a model):"]
    for r in rows:
        lines.append(f"- {r.bet_id}: about {c}{r.value_per_year:,.0f} a year, {r.cost_weeks:g} team-weeks, "
                     f"{c}{(r.delay_per_month or 0):,.0f} lost per month of delay; suggestion: {r.label.lower()}"
                     f" ({'your numbers' if r.set_by == 'you' else 'estimated'})")
    return lines
