"""Underwriting: extract bets and their assumptions, verify citations, score.

The model does the reading (what are the bets, what do they silently assume,
which passages bear on each assumption). Everything after that is
deterministic: citations are checked against the source text, and confidence
and risk ratings come from explicit rules, so every score can be explained.
"""

from __future__ import annotations

import re
from statistics import mean

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import (
    Assumption,
    AssumptionType,
    Bet,
    Book,
    Horizon,
    Signal,
    SignalLink,
    Stance,
)

SYSTEM = """You are an experienced, sceptical head of product reviewing a company's \
roadmap and product documents. You treat each roadmap item as a bet of team capacity \
and ask what has to be true for it to pay off.

For each bet you identify the assumptions its case depends on. The most valuable \
assumptions are the ones the documents take for granted without saying so. Each \
assumption must be explicit, testable and falsifiable by future evidence.

You never invent evidence. Every piece of evidence quotes the source text verbatim."""

PROMPT = """Below are sections of the documents, each with an id.

{sources}

Identify every roadmap item (bet). Prefer items the documents list as roadmap items. You may also propose items that a vision or goal statement clearly implies, but set "inferred" to true for those, and false for items the documents list. For each bet:
- title, and horizon (now / next / later; use "later" if unclear or inferred)
- case: 2-4 sentences making the argument for the bet as the documents make it, \
citing section ids in square brackets, e.g. [doc:roadmap.md#2]
- assumptions: typically 2-5. Types: demand (customers want or will pay for it), \
competitive (market position, competitor moves), effort (cost and time to deliver), \
strategic (fit with goals, feasibility of the approach). Include at least one \
assumption the documents rely on but do not state, and set "unstated" to true for \
those. Write every statement plainly, with no "Unstated:" prefix.
- for each assumption, confidence 0-1 for how well the documents support it. \
Asserted with no supporting data: at most 0.35.
- for each assumption, evidence: passages that support or contradict it. "quote" \
must be copied character-for-character from the section with that id, at most 30 \
words. Don't cite a passage that only restates the assumption or the plan itself; \
that is not evidence. If nothing in the documents bears on it, give an empty list."""

_LINK = {
    "type": "object",
    "properties": {
        "signal_id": {"type": "string"},
        "quote": {"type": "string"},
        "stance": {"type": "string", "enum": [s.value for s in Stance]},
        "rationale": {"type": "string"},
    },
    "required": ["signal_id", "quote", "stance", "rationale"],
}

SCHEMA = {
    "type": "object",
    "properties": {
        "bets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "horizon": {"type": "string", "enum": [h.value for h in Horizon]},
                    "inferred": {"type": "boolean"},
                    "case": {"type": "string"},
                    "assumptions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "statement": {"type": "string"},
                                "type": {"type": "string", "enum": [t.value for t in AssumptionType]},
                                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                                "unstated": {"type": "boolean"},
                                "evidence": {"type": "array", "items": _LINK},
                            },
                            "required": ["statement", "type", "confidence", "unstated", "evidence"],
                        },
                    },
                },
                "required": ["title", "horizon", "inferred", "case", "assumptions"],
            },
        }
    },
    "required": ["bets"],
}

# Scoring rules (see docs/decision-log.md, 005 and 015)
UNSUPPORTED_CAP = 0.35   # no verified supporting evidence
CONTRADICTION_PENALTY = 0.2
# Your own notes, by the trust you give them: (can support lift an assumption on its own?,
# how much does a note against it take off). High trust counts like a document or web page.
TRUST = {"low": (False, 0.05), "medium": (True, 0.10), "high": (True, CONTRADICTION_PENALTY)}
HOLDING_THRESHOLD = 0.4
RATINGS = [(0.8, "A"), (0.65, "B"), (0.5, "C"), (0.35, "D")]
NOT_RATED = "NR"  # evidence on fewer than half its assumptions: a credit file too thin to rate


def _norm(text: str) -> str:
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_quote(quote: str, signal: Signal | None) -> bool:
    return bool(signal) and bool(quote.strip()) and _norm(quote) in _norm(signal.excerpt)


def score_assumption(a: Assumption) -> None:
    if a.statement.strip().lower().startswith("unstated"):  # older books kept this as a text prefix
        a.unstated, a.statement = True, _clean_statement(a.statement)
    verified = [link for link in a.links if link.verified]
    if a.base_confidence is None:  # books saved before base_confidence existed
        a.base_confidence = a.confidence
    conf = a.base_confidence

    supports = [link for link in verified if link.stance == Stance.SUPPORTS]
    against = [link for link in verified if link.stance == Stance.CONTRADICTS]
    # Low-trust notes count as some support, but can't carry an assumption on their own.
    if not any(link.trust not in TRUST or TRUST[link.trust][0] for link in supports):
        conf = min(conf, UNSUPPORTED_CAP)
    if against:
        penalty = max(TRUST[link.trust][1] if link.trust in TRUST else CONTRADICTION_PENALTY for link in against)
        conf = max(0.05, conf - penalty)
    a.confidence = round(conf, 2)
    a.holding = a.confidence >= HOLDING_THRESHOLD

    supported, contradicted = bool(supports), bool(against)
    if not (supported or contradicted):
        a.status = "untested"
    elif a.holding:
        a.status = "holding"
    elif contradicted:
        a.status = "contradicted"  # the evidence goes against it
    else:
        a.status = "weak"  # genuinely supported, but not strongly enough to hold


def score_bet(bet: Bet) -> None:
    """A bet is only as strong as its weakest assumption, tempered by the rest."""
    if not bet.assumptions:
        bet.confidence, bet.risk_rating = 0.0, "E"
        bet.confidence_note = "No assumptions identified, so the bet can't be assessed."
        return
    for a in bet.assumptions:
        score_assumption(a)
    weakest = min(bet.assumptions, key=lambda a: a.confidence)
    bet.confidence = round(0.5 * weakest.confidence + 0.5 * mean(a.confidence for a in bet.assumptions), 2)
    # Like a credit file, a bet needs enough history to rate: evidence on at least half its assumptions.
    tested = sum(a.status != "untested" for a in bet.assumptions)
    if tested * 2 < len(bet.assumptions):
        bet.risk_rating = NOT_RATED
        bet.confidence_note = (
            "Not rated: nothing in the evidence supports or contradicts any of its assumptions yet. "
            if tested == 0
            else f"Not rated: only {tested} of its {len(bet.assumptions)} assumptions "
            f"{'has' if tested == 1 else 'have'} been tested by evidence. "
        ) + "Add what you know, or check the web."
        return
    bet.risk_rating = next((r for t, r in RATINGS if bet.confidence >= t), "E")
    unsupported = {"untested": ", no evidence yet", "weak": ", weakly supported", "contradicted": ", contradicted"}.get(
        weakest.status, ""
    )
    bet.confidence_note = f"Weakest assumption ({weakest.confidence:.0%}{unsupported}): {weakest.statement}"


def _clean_statement(text: str) -> str:
    text = re.sub(r"^\s*unstated\s*[:\-\u2013\u2014]\s*", "", text, flags=re.I).strip()
    return text[:1].upper() + text[1:]


def underwrite(signals: list[Signal], llm: LLM, project: str = "Untitled project") -> Book:
    by_id = {s.id: s for s in signals}
    sources = "\n\n".join(f'<source id="{s.id}" title="{s.title}">\n{s.excerpt}\n</source>' for s in signals)
    result = llm.complete_json(SYSTEM, PROMPT.format(sources=sources), SCHEMA)

    bets: list[Bet] = []
    for i, raw in enumerate(result.get("bets", []), start=1):
        bet_id = f"bet-{i}"
        assumptions = []
        for j, ra in enumerate(raw.get("assumptions", []), start=1):
            links = [
                SignalLink(
                    signal_id=e["signal_id"],
                    quote=e["quote"],
                    stance=Stance(e["stance"].lower()),
                    rationale=e["rationale"],
                    verified=verify_quote(e["quote"], by_id.get(e["signal_id"])),
                )
                for e in ra.get("evidence", [])
            ]
            assumptions.append(
                Assumption(
                    id=f"{bet_id}-a{j}",
                    statement=_clean_statement(ra["statement"]),
                    unstated=bool(ra.get("unstated")) or ra["statement"].strip().lower().startswith("unstated"),
                    type=AssumptionType(ra["type"].lower()),
                    confidence=max(0.0, min(1.0, float(ra["confidence"]))),
                    base_confidence=max(0.0, min(1.0, float(ra["confidence"]))),
                    links=links,
                )
            )
        bet = Bet(
            id=bet_id,
            title=raw["title"],
            horizon=Horizon(str(raw.get("horizon") or "later").lower()),
            inferred=bool(raw.get("inferred")),
            case=raw.get("case", ""),
            assumptions=assumptions,
        )
        score_bet(bet)
        bets.append(bet)

    return Book(project=project, bets=bets, signals=signals)


def citation_report(book: Book) -> tuple[int, int]:
    """(verified, total) evidence links across the book."""
    links = [link for b in book.bets for a in b.assumptions for link in a.links]
    return sum(link.verified for link in links), len(links)
