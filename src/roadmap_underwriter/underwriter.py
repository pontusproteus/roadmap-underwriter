"""Underwriting: extract bets and their assumptions, verify citations, score.

The model does the reading (what are the bets, what do they silently assume,
which passages bear on each assumption). Everything after that is
deterministic: citations are checked against the source text, and confidence
and risk ratings come from explicit rules, so every score can be explained.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from statistics import mean

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import (
    Assumption,
    AssumptionType,
    Bet,
    Book,
    Horizon,
    Question,
    Signal,
    SignalLink,
    Stage,
    Stance,
)

SYSTEM = """You are an experienced, sceptical head of product reviewing a company's \
roadmap and product documents. You treat each roadmap item as a bet of team capacity \
and ask what has to be true for it to pay off.

For each bet you identify the assumptions its case depends on. The most valuable \
assumptions are the ones the documents take for granted without saying so. Each \
assumption must be explicit, testable and falsifiable by future evidence.

You never invent evidence. Every piece of evidence quotes the source text verbatim.

Write the way an experienced product person talks to a colleague: everyday words, no consultancy or AI jargon (not "commodity feature", "moat", "table stakes", "underwritten", "de-risk", "north star"). If a technical idea is needed, say what it means in plain words."""

PROMPT = """Below are sections of the documents, each with an id.

{sources}

Sections with ids starting "clar:" are the team's own answers and clarifications. \
Where they conflict with the original documents, they take precedence.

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
that is not evidence. If nothing in the documents bears on it, give an empty list.

{strength_rule}

{context_rule}

{stage_rule}

Also give questions: up to five things you were unsure about or had to guess while \
reading, that the team could answer and that would change this assessment. For \
example what a term means, who the customer is, whether an item is committed, or \
what was meant by a vague claim. For each: "bet", the number of the bet it's about \
in your list (1 for the first), or 0 for the product as a whole; the question, \
plainly; and "why": what you assumed instead and why the answer matters. Don't ask \
about anything already answered in a "clar:" section."""

_LINK = {
    "type": "object",
    "properties": {
        "signal_id": {"type": "string"},
        "quote": {"type": "string"},
        "stance": {"type": "string", "enum": [s.value for s in Stance]},
        "strength": {"type": "string", "enum": ["direct", "indirect"]},
        "rationale": {"type": "string"},
    },
    "required": ["signal_id", "quote", "stance", "strength", "rationale"],
}

STRENGTH_RULE = """For each piece of evidence, "strength" is "direct" when it is specifically \
about this market, this kind of product or this exact claim (a competitor shipping \
the feature, data from these customers, a measured result), and "indirect" when it \
is general advice, opinion, a trend in another industry or a vendor's marketing \
claim. Leave out evidence that has no real bearing on the assumption."""

CONTEXT_RULE = """The team's own answers and context ("clar:" sections) tell you what \
the team intends and knows about its own product. Cite them as evidence only for \
facts about the team and the product, never as evidence that customers, other \
people or the market want or will do something."""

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
        },
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "bet": {"type": "integer"},
                    "question": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["bet", "question", "why"],
            },
        },
    },
    "required": ["bets", "questions"],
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


def effective_trust(link: SignalLink) -> str:
    """How much a piece of evidence counts (see TRUST and decision 019).

    Your notes: the trust you gave them. Your own answers and context: medium, since
    they're the team's word. Indirect evidence (general advice, opinion, other
    markets): low. Everything else, direct documents and web evidence: high.
    """
    if link.trust in TRUST:
        return link.trust
    if link.signal_id.startswith("clar:"):
        return "medium"
    if link.strength == "indirect":
        return "low"
    return "high"


def score_assumption(a: Assumption) -> None:
    if a.statement.strip().lower().startswith("unstated"):  # older books kept this as a text prefix
        a.unstated, a.statement = True, _clean_statement(a.statement)
    verified = [link for link in a.links if link.verified]
    if a.base_confidence is None:  # books saved before base_confidence existed
        a.base_confidence = a.confidence
    conf = a.base_confidence

    supports = [link for link in verified if link.stance == Stance.SUPPORTS]
    against = [link for link in verified if link.stance == Stance.CONTRADICTS]
    # Low-trust evidence counts as some support, but can't carry an assumption on its own.
    if not any(TRUST[effective_trust(link)][0] for link in supports):
        conf = min(conf, UNSUPPORTED_CAP)
    if against:
        penalty = max(TRUST[effective_trust(link)][1] for link in against)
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


def format_prompt(signals: list[Signal], stage: Stage = Stage.VALIDATING, goal: str = "") -> str:
    from roadmap_underwriter.stage import review_rule

    return PROMPT.format(
        sources=sources_block(signals), strength_rule=STRENGTH_RULE, context_rule=CONTEXT_RULE,
        stage_rule=review_rule(stage, goal),
    )


def _strength(value) -> str | None:
    value = str(value or "").lower()
    return value if value in ("direct", "indirect") else None


def build_links(raw_evidence: list[dict], by_id: dict[str, Signal]) -> list[SignalLink]:
    return [
        SignalLink(
            signal_id=e["signal_id"],
            quote=e["quote"],
            stance=Stance(e["stance"].lower()),
            strength=_strength(e.get("strength")),
            rationale=e["rationale"],
            verified=verify_quote(e["quote"], by_id.get(e["signal_id"])),
        )
        for e in raw_evidence
    ]


def build_assumption(ra: dict, assumption_id: str, by_id: dict[str, Signal]) -> Assumption:
    confidence = max(0.0, min(1.0, float(ra["confidence"])))
    return Assumption(
        id=assumption_id,
        statement=_clean_statement(ra["statement"]),
        unstated=bool(ra.get("unstated")) or ra["statement"].strip().lower().startswith("unstated"),
        type=AssumptionType(ra["type"].lower()),
        confidence=confidence,
        base_confidence=confidence,
        links=build_links(ra.get("evidence", []), by_id),
    )


def build_questions(raw: list[dict], bets: list[Bet]) -> list[Question]:
    questions = []
    for q in raw[:5]:
        text = str(q.get("question", "")).strip()
        if not text:
            continue
        n = q.get("bet") or 0
        bet_id = bets[n - 1].id if isinstance(n, int) and 1 <= n <= len(bets) else None
        questions.append(Question(id=f"q-{uuid.uuid4().hex[:8]}", bet_id=bet_id, question=text, why=str(q.get("why", "")).strip()))
    return questions


def sources_block(signals: list[Signal]) -> str:
    return "\n\n".join(f'<source id="{s.id}" title="{s.title}">\n{s.excerpt}\n</source>' for s in signals)


def underwrite(
    signals: list[Signal], llm: LLM, project: str = "Untitled project",
    stage: Stage = Stage.VALIDATING, goal: str = "",
) -> Book:
    by_id = {s.id: s for s in signals}
    result = llm.complete_json(SYSTEM, format_prompt(signals, stage, goal), SCHEMA)

    bets: list[Bet] = []
    for i, raw in enumerate(result.get("bets", []), start=1):
        bet_id = f"bet-{i}"
        bet = Bet(
            id=bet_id,
            title=raw["title"],
            horizon=Horizon(str(raw.get("horizon") or "later").lower()),
            inferred=bool(raw.get("inferred")),
            case=raw.get("case", ""),
            assumptions=[
                build_assumption(ra, f"{bet_id}-a{j}", by_id) for j, ra in enumerate(raw.get("assumptions", []), start=1)
            ],
        )
        score_bet(bet)
        bets.append(bet)

    return Book(
        project=project,
        bets=bets,
        signals=signals,
        questions=build_questions(result.get("questions", []), bets),
        assessed_at=datetime.now(timezone.utc),
        stage=stage,
        learning_goal=goal.strip(),
    )


def citation_report(book: Book) -> tuple[int, int]:
    """(verified, total) evidence links across the book."""
    links = [link for b in book.bets for a in b.assumptions for link in a.links]
    return sum(link.verified for link in links), len(links)
