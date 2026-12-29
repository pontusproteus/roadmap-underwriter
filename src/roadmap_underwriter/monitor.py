"""Monitoring: re-test a book's assumptions against new evidence and flag changes.

1. The model writes search queries for each assumption the outside world can inform.
2. A search connector (Tavily) returns results as signals.
3. The model links results to assumptions with verbatim quotes.
4. Quotes are verified, bets re-scored by the same rules, and any bet whose
   rating or assumptions changed gets a flag explaining why.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import AssumptionType, Book, Flag, Signal, SignalLink, Stance
from roadmap_underwriter.underwriter import STRENGTH_RULE, _strength, score_bet, verify_quote

Search = Callable[[str, int], list[Signal]]

# Effort assumptions depend on the team, not the outside world.
WEB_SOURCES = ("web", "hackernews")
CHECKABLE = {AssumptionType.DEMAND, AssumptionType.COMPETITIVE, AssumptionType.STRATEGIC}
RATING_ORDER = "ABCDE"

QUERY_SYSTEM = """You are an experienced head of product re-checking a roadmap's bets. For each \
assumption, write web search queries that would find evidence for or against it: \
competitor launches, market data, customer sentiment, regulation. Queries are short \
and specific, and name the market and geography where relevant. Don't search for \
facts only the company itself would know."""

QUERY_PROMPT = """Product: {project}

{context}

Assumptions:
{assumptions}

Write up to 2 queries per assumption. Leave out assumptions the web can't inform."""

QUERY_SCHEMA = {
    "type": "object",
    "properties": {
        "searches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "assumption_id": {"type": "string"},
                    "queries": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["assumption_id", "queries"],
            },
        }
    },
    "required": ["searches"],
}

ASSESS_SYSTEM = """You judge whether web search results support or contradict roadmap \
assumptions. Judge only what the result text says, not what you know. Every quote is \
copied verbatim from the result. Leave out results that don't bear on the assumption."""

ASSESS_PROMPT = """Search results:

{sources}

Assumptions, with the results found for each:
{assumptions}

For each result that bears on its assumption, give: assumption_id, signal_id, a quote \
of at most 30 words copied character-for-character from that result, the stance \
(supports, contradicts or neutral), the strength, and a one-sentence rationale. Give at \
most {per_assumption} per assumption: the ones that say the most, for or against.

{strength_rule}"""

ASSESS_SCHEMA = {
    "type": "object",
    "properties": {
        "links": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "assumption_id": {"type": "string"},
                    "signal_id": {"type": "string"},
                    "quote": {"type": "string"},
                    "stance": {"type": "string", "enum": [s.value for s in Stance]},
                    "strength": {"type": "string", "enum": ["direct", "indirect"]},
                    "rationale": {"type": "string"},
                },
                "required": ["assumption_id", "signal_id", "quote", "stance", "strength", "rationale"],
            },
        }
    },
    "required": ["links"],
}


MAX_PAIRS_PER_CALL = 24       # assumption-result pairs judged in one model call
MAX_RESULTS_PER_ASSUMPTION = 8  # new results kept per assumption, however many sources are on
SEARCH_WORKERS = 8            # queries run at the same time
JUDGE_WORKERS = 4             # model calls judging results at the same time
MAX_LINKS_PER_ASSUMPTION = 4  # evidence kept per assumption from one search


def _batches(found: dict[str, list[str]], limit: int) -> list[dict[str, list[str]]]:
    """Split assumptions into groups of at most `limit` assumption-result pairs (one
    assumption is never split, and one with more results than the limit gets a call alone)."""
    out: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] = {}
    size = 0
    for a_id, ids in found.items():
        if current and size + len(ids) > limit:
            out.append(current)
            current, size = {}, 0
        current[a_id] = ids
        size += len(ids)
    if current:
        out.append(current)
    return out


def _context(book: Book) -> str:
    docs = [s for s in book.signals if s.source == "document"]
    return docs[0].excerpt[:800] if docs else ""


def check_web(
    book: Book,
    llm: LLM,
    search: Search,
    max_results: int = 4,
    max_queries: int = 2,
    now: datetime | None = None,
) -> list[Flag]:
    """Update `book` in place with web evidence. Returns the new flags."""
    now = now or datetime.now(timezone.utc)
    targets = {a.id: (bet, a) for bet in book.bets for a in bet.assumptions if a.type in CHECKABLE}
    book.last_checked = now
    if not targets:
        return []

    listing = "\n".join(f"- {a.id} | bet: {bet.title} | {a.type.value}: {a.statement}" for bet, a in targets.values())
    plan = llm.complete_json(
        QUERY_SYSTEM,
        QUERY_PROMPT.format(project=book.project, context=_context(book), assumptions=listing),
        QUERY_SCHEMA,
    )

    known = {s.id: s for s in book.signals}
    found: dict[str, list[str]] = {}
    # Every query at once (a handful at a time), rather than one after another.
    jobs = [(item.get("assumption_id"), q) for item in plan.get("searches", []) if item.get("assumption_id") in targets
            for q in item.get("queries", [])[:max_queries]]
    from concurrent.futures import ThreadPoolExecutor

    def run(job):
        try:
            return job[0], search(job[1], max_results), None
        except RuntimeError as exc:
            return job[0], [], exc

    with ThreadPoolExecutor(max_workers=SEARCH_WORKERS) as pool:
        answers = list(pool.map(run, jobs))
    errors = [e for _, _, e in answers if e]
    if jobs and len(errors) == len(jobs):
        raise errors[0]
    for a_id, signals_found, _ in answers:
        for signal in signals_found:
            known.setdefault(signal.id, signal)
            ids = found.setdefault(a_id, [])
            if signal.id not in ids and len(ids) < MAX_RESULTS_PER_ASSUMPTION:
                ids.append(signal.id)

    # Re-judge earlier web evidence too, so it's held to the current rules and evidence
    # that no longer bears on the assumption drops out.
    # Only for assumptions searched in this check: one the model skipped keeps its evidence.
    searched = {item.get("assumption_id") for item in plan.get("searches", []) if item.get("queries")}
    previous: dict[str, list[SignalLink]] = {}
    for a_id, (_, assumption) in targets.items():
        if a_id not in searched:
            continue
        old = [l for l in assumption.links if known.get(l.signal_id) and known[l.signal_id].source in WEB_SOURCES]
        if old:
            previous[a_id] = old
            ids = found.setdefault(a_id, [])
            ids += [l.signal_id for l in old if l.signal_id not in ids]

    if not found:
        return []

    web_ids = sorted({sid for ids in found.values() for sid in ids})
    # Judge the results in batches, so the answer stays well inside what the model can write
    # however big the roadmap is: a few assumptions and a bounded number of results per call.
    def judge(batch):
        batch_ids = sorted({sid for ids in batch.values() for sid in ids})
        sources = "\n\n".join(
            f'<source id="{sid}" title="{known[sid].title}" url="{known[sid].url}">\n{known[sid].excerpt}\n</source>'
            for sid in batch_ids
        )
        per_assumption = "\n".join(
            f"- {a_id}: {targets[a_id][1].statement} (results: {', '.join(ids)})" for a_id, ids in batch.items()
        )
        return llm.complete_json(
            ASSESS_SYSTEM,
            ASSESS_PROMPT.format(sources=sources, assumptions=per_assumption, strength_rule=STRENGTH_RULE,
                                 per_assumption=MAX_LINKS_PER_ASSUMPTION),
            ASSESS_SCHEMA,
        ).get("links", [])

    # The batches are judged a few at a time; their answers are kept in batch order.
    with ThreadPoolExecutor(max_workers=JUDGE_WORKERS) as pool:
        links = [link for answer in pool.map(judge, _batches(found, MAX_PAIRS_PER_CALL)) for link in answer]
    assessment = {"links": links}

    before = {bet.id: (bet.risk_rating, {a.id: a.holding for a in bet.assumptions}) for bet in book.bets}
    for a_id, old in previous.items():  # replaced by this check's judgement of them
        assumption = targets[a_id][1]
        assumption.links = [l for l in assumption.links if l not in old]
    added: dict[str, list[SignalLink]] = {}
    for raw in assessment.get("links", []):
        a_id, sid = raw.get("assumption_id"), raw.get("signal_id")
        if a_id not in found or sid not in found[a_id]:
            continue  # only results actually retrieved for this assumption
        assumption = targets[a_id][1]
        if any(link.signal_id == sid and link.quote == raw["quote"] for link in assumption.links):
            continue
        if len(added.get(a_id, [])) >= MAX_LINKS_PER_ASSUMPTION:
            continue
        link = SignalLink(
            signal_id=sid,
            quote=raw["quote"],
            stance=Stance(raw["stance"].lower()),
            strength=_strength(raw.get("strength")),
            rationale=raw["rationale"],
            verified=verify_quote(raw["quote"], known[sid]),
        )
        assumption.links.append(link)
        added.setdefault(a_id, []).append(link)

    cited = {link.signal_id for links in added.values() for link in links}
    book.signals += [known[sid] for sid in web_ids if sid in cited and sid not in {s.id for s in book.signals}]

    return raise_flags(book, before, added, known, now)


def raise_flags(
    book: Book, before: dict, added: dict[str, list[SignalLink]], known: dict[str, Signal], now: datetime,
) -> list[Flag]:
    """Re-score every bet and flag those whose rating or assumptions changed, naming the evidence that did it."""
    flags = []
    for bet in book.bets:
        score_bet(bet)
        old_rating, old_holding = before[bet.id]
        flipped = [a for a in bet.assumptions if old_holding.get(a.id) is not None and a.holding != old_holding[a.id]]
        if bet.risk_rating == old_rating and not flipped:
            continue
        if bet.risk_rating != old_rating:
            if "NR" in (bet.risk_rating, old_rating):  # first rating: D or E is bad news
                worse = bet.risk_rating in ("D", "E", "NR")
            else:
                worse = RATING_ORDER.index(bet.risk_rating) > RATING_ORDER.index(old_rating)
        else:
            worse = any(not a.holding for a in flipped)

        reasons = []
        if bet.risk_rating != old_rating:
            reasons.append(f"Rating changed from {old_rating} to {bet.risk_rating}.")
        for a in flipped:
            wanted = Stance.CONTRADICTS if not a.holding else Stance.SUPPORTS
            cause = next((l for l in added.get(a.id, []) if l.verified and l.stance == wanted), None)
            state = {
                "contradicted": "no longer holds",
                "weak": "is now only weakly supported",
            }.get(a.status, "now holds" if a.holding else "no longer holds")
            source = f", based on {known[cause.signal_id].title}" if cause else ""
            reasons.append(f"\u201c{a.statement}\u201d {state} ({a.confidence:.0%}){source}.")

        flag = Flag(
            bet_id=bet.id,
            direction="weakened" if worse else "strengthened",
            assumption_ids=[a.id for a in flipped],
            explanation=" ".join(reasons),
            raised_at=now,
        )
        book.flags.append(flag)
        flags.append(flag)
    return flags
