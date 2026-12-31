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
- tickets: the keys of the board items this bet covers (such as PAY-12 or #34), as they \
appear in the "###" headings of imported board items; [] if none. An epic and the \
tickets listed inside it are one bet, with the epic's key first. Don't make a bet of \
every small ticket: put small related tickets in the bet they serve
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

For each assumption, also say how much the bet depends on it: "importance" is high \
if the bet fails without it, medium if it would be badly hurt, low if it matters only \
a little.

Keep the answer tight, so a long roadmap still fits: at most 6 assumptions per bet, \
the 3 strongest pieces of evidence for each assumption, and a case of two or three \
sentences.

{stage_rule}

Also give questions, but only where the team's answer could change this assessment: \
something you had to guess that decides whether an assumption holds, is contradicted \
or stays untested, or whether an item is on the roadmap at all. For example who the \
customer is, whether an item is committed, or what a vague claim meant. Asking nothing \
is a good result when nothing important is unclear; don't ask for the sake of it, and \
don't ask what only time or users could answer. Ask at most {max_questions}. For each:
- "bet": the number of the bet it's about in your list (1 for the first), or 0 for the \
product as a whole
- "assumption": the number of the assumption within that bet that the answer would \
change (1 for its first), or 0 if none in particular
- "question": plainly, in one sentence
- "why": what you assumed instead
- "would_change": what the answer could change, in a few words, e.g. "could move this \
from untested to holding, or to contradicted"
- "decides": "status" if a likely answer would move the assumption to a different status, \
"on_roadmap" if it decides whether a bet belongs on the roadmap at all, or "detail" if it \
would only sharpen wording or nudge confidence. Questions marked "detail" are dropped, so \
be honest
- "options": two or three short, likely answers, written as the team would say them, \
so they can pick one
Don't ask about anything already answered in a "clar:" section, or that the team has \
said it doesn't know yet."""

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
people or the market want or will do something.

Sources whose id starts with "doc:repo-" come from the product's code repository: \
its documents, structure and recent activity. Use them as evidence about what has \
been built, how, how fast, and why the team made its choices, especially for effort \
and feasibility assumptions and for whether an item is already partly built. Never \
use them as evidence that customers or the market want something. Sources whose \
id starts with "code:" are source files read from that repository; the same rule \
applies to them."""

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
                    "tickets": {"type": "array", "items": {"type": "string"}},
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
                                "importance": {"type": "string", "enum": ["high", "medium", "low"]},
                                "evidence": {"type": "array", "items": _LINK},
                            },
                            "required": ["statement", "type", "confidence", "unstated", "importance", "evidence"],
                        },
                    },
                },
                "required": ["title", "horizon", "inferred", "tickets", "case", "assumptions"],
            },
        },
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "bet": {"type": "integer"},
                    "assumption": {"type": "integer"},
                    "question": {"type": "string"},
                    "why": {"type": "string"},
                    "would_change": {"type": "string"},
                    "decides": {"type": "string", "enum": ["status", "on_roadmap", "detail"]},
                    "options": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["bet", "assumption", "question", "why", "would_change", "decides", "options"],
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

    # Scepticism cuts both ways: low-trust evidence (indirect, or a note you trust little)
    # can't carry an assumption on its own, and it can't overturn one on its own either.
    # It still lowers confidence a little; "not holding" needs evidence that counts.
    supported = bool(supports)
    contradicted = any(TRUST[effective_trust(link)][0] for link in against)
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
        bet.confidence_note = ("Added by you and not assessed yet." if bet.added
                               else "No assumptions identified, so the bet can't be assessed.")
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


IDEA_RULE = """There is no roadmap yet: the sources are an idea brief for a new product. \
Propose the first 2 to 4 bets: the smallest things worth building or testing to find out \
whether the idea works, starting with whether the problem is real for the people named. Put \
the first under now. Mark them inferred: false, since the team asked for them. Their \
assumptions should include the problem being real and painful, the people named being the \
ones who have it, and today's alternatives falling short."""

FIRST_QUESTIONS = 5   # on the first assessment
LATER_QUESTIONS = 2   # on each re-assessment, so answering doesn't just produce more questions


def format_prompt(
    signals: list[Signal], stage: Stage = Stage.VALIDATING, goal: str = "", max_questions: int = FIRST_QUESTIONS,
    idea: bool = False, stakes: str = "", build: str = "",
) -> str:
    from roadmap_underwriter.stage import review_rule

    return PROMPT.format(
        sources=sources_block(signals), strength_rule=STRENGTH_RULE, context_rule=CONTEXT_RULE,
        stage_rule=review_rule(stage, goal, stakes, build) + ("\n\n" + IDEA_RULE if idea else ""), max_questions=max_questions,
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
        importance=ra.get("importance") if ra.get("importance") in ("high", "medium", "low") else None,
        links=build_links(ra.get("evidence", []), by_id),
    )


_KEY = re.compile(r"(?<![\w-])(?:[A-Z][A-Z0-9]{1,9}-\d+|#\d+)(?![\w-])")


def ticket_keys(signals: list[Signal]) -> set[str]:
    """Every board-item key that appears in the imported documents: the only keys a bet may list."""
    return {k for s in signals if s.id.startswith("doc:") for k in _KEY.findall(f"{s.title}\n{s.excerpt}")}


def pick_tickets(raw: dict, known: set[str]) -> list[str]:
    out: list[str] = []
    for k in raw.get("tickets") or []:
        k = str(k).strip()
        if k in known and k not in out:
            out.append(k)
    return out[:40]


def build_questions(raw: list[dict], bets: list[Bet], limit: int = FIRST_QUESTIONS,
                    asked: set[str] | None = None) -> list[Question]:
    """Keep only questions that could change something, by rule.

    Dropped: ones the model itself says would only sharpen detail, ones about an assumption
    the bet barely depends on, and a second question about the same assumption, including
    one already asked in an earlier round (`asked`)."""
    questions, seen = [], set(asked or ())
    for q in raw:
        if len(questions) >= limit:
            break
        text = str(q.get("question", "")).strip()
        if not text or q.get("decides") == "detail":
            continue
        n, k = q.get("bet") or 0, q.get("assumption") or 0
        bet = bets[n - 1] if isinstance(n, int) and 1 <= n <= len(bets) else None
        assumption = bet.assumptions[k - 1] if bet and isinstance(k, int) and 1 <= k <= len(bet.assumptions) else None
        if assumption:
            if assumption.importance == "low" or assumption.id in seen:
                continue
            seen.add(assumption.id)
        options = [str(o).strip()[:200] for o in q.get("options", []) if str(o).strip()][:3]
        questions.append(Question(
            id=f"q-{uuid.uuid4().hex[:8]}", bet_id=bet.id if bet else None, question=text,
            why=str(q.get("why", "")).strip(), assumption_id=assumption.id if assumption else None,
            would_change=str(q.get("would_change", "")).strip(), options=options,
        ))
    return questions


def sources_block(signals: list[Signal]) -> str:
    return "\n\n".join(f'<source id="{s.id}" title="{s.title}">\n{s.excerpt}\n</source>' for s in signals)


def underwrite(
    signals: list[Signal], llm: LLM, project: str = "Untitled project",
    stage: Stage = Stage.VALIDATING, goal: str = "", idea: bool = False, stakes: str = "", build: str = "",
) -> Book:
    by_id = {s.id: s for s in signals}
    known = ticket_keys(signals)
    result = llm.complete_json(SYSTEM, format_prompt(signals, stage, goal, idea=idea, stakes=stakes, build=build), SCHEMA)

    bets: list[Bet] = []
    for i, raw in enumerate(result.get("bets", []), start=1):
        bet_id = f"bet-{i}"
        bet = Bet(
            id=bet_id,
            title=raw["title"],
            horizon=Horizon(str(raw.get("horizon") or "later").lower()),
            inferred=bool(raw.get("inferred")),
            tickets=pick_tickets(raw, known),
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
        from_idea=idea,
        stakes=stakes,
        build=build,
    )


def citation_report(book: Book) -> tuple[int, int]:
    """(verified, total) evidence links across the book."""
    links = [link for b in book.bets for a in b.assumptions for link in a.links]
    return sum(link.verified for link in links), len(links)
