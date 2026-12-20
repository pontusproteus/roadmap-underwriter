"""Competitor map: who else does what this product and its bets plan to do.

1. The model writes discovery searches from the product description and bets.
2. A search connector (Tavily) returns results as signals.
3. The model names competitors found in those results, quoting each page, and
   matches them to the bets they overlap with.
4. Quotes are verified. A competitor whose page quote can't be found is dropped,
   as is any overlap that can't be verified.
5. For each bet, the model says where it might stand out and where it doesn't,
   citing the pages.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Book, Competitor, Overlap, Positioning, Signal
from roadmap_underwriter.underwriter import verify_quote

Search = Callable[[str, int], list[Signal]]

DISCOVER_SYSTEM = """You are a product strategist mapping a product's competition. \
You write web searches that find products, tools and services a customer might \
use instead, including adjacent tools and the incumbents' own features."""

DISCOVER_PROMPT = """Product: {project}

{context}

Roadmap bets:
{bets}

Write 3 to 5 web searches that would find competitors to this product and to its \
bets. Mix category searches (e.g. "AI invoicing software UK"), "alternatives to" \
searches, and searches for the specific capability in a bet. Keep each short."""

DISCOVER_SCHEMA = {
    "type": "object",
    "properties": {"queries": {"type": "array", "items": {"type": "string"}}},
    "required": ["queries"],
}

ANALYSE_SYSTEM = """You map a product's competitors using only the search results \
given. You never name a product that isn't in the results, and every quote is \
copied verbatim from the result it cites. When the results don't show an \
advantage, you say so plainly instead of guessing."""

ANALYSE_PROMPT = """Search results:

{sources}

Our product: {project}
{context}

Our roadmap bets:
{bets}

1. competitors: every distinct product or company in the results that a customer \
could use instead of ours, or that does what one of our bets plans. For each: name, \
url, a one-sentence summary of what it does, and evidence: signal_id plus a quote of \
at most 30 words copied character-for-character from that result showing what it does.
   overlaps: for each of our bets it competes with, the bet_id, degree ("direct" if \
it does the same thing, "partial" if it covers part of it or a close substitute), \
a verbatim quote from a result, its signal_id, and a one-sentence rationale.
   Leave out articles, directories and publishers unless they are themselves a product.
2. positioning: for each bet, "advantage": where the bet might stand out against \
these competitors, and "exposure": where it doesn't, or where a competitor is \
ahead. One to three sentences each, citing result ids in square brackets, e.g. \
[web:1a2b3c4d5e]. If nothing in the results shows an advantage, say that it's unclear."""

_QUOTE = {"signal_id": {"type": "string"}, "quote": {"type": "string"}}
ANALYSE_SCHEMA = {
    "type": "object",
    "properties": {
        "competitors": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "url": {"type": "string"},
                    "summary": {"type": "string"},
                    **_QUOTE,
                    "overlaps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "bet_id": {"type": "string"},
                                "degree": {"type": "string", "enum": ["direct", "partial"]},
                                **_QUOTE,
                                "rationale": {"type": "string"},
                            },
                            "required": ["bet_id", "degree", "signal_id", "quote", "rationale"],
                        },
                    },
                },
                "required": ["name", "url", "summary", "signal_id", "quote", "overlaps"],
            },
        },
        "positioning": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "bet_id": {"type": "string"},
                    "advantage": {"type": "string"},
                    "exposure": {"type": "string"},
                },
                "required": ["bet_id", "advantage", "exposure"],
            },
        },
    },
    "required": ["competitors", "positioning"],
}


def _context(book: Book) -> str:
    docs = [s for s in book.signals if s.source == "document"]
    return docs[0].excerpt[:800] if docs else ""


def _bets(book: Book) -> str:
    return "\n".join(f"- {b.id} ({b.horizon.value}): {b.title}. {b.case[:300]}" for b in book.bets)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "competitor"


def map_competitors(
    book: Book,
    llm: LLM,
    search: Search,
    max_queries: int = 5,
    max_results: int = 5,
    now: datetime | None = None,
) -> list[Competitor]:
    """Replace the book's competitor map in place. Returns the competitors kept."""
    now = now or datetime.now(timezone.utc)
    context, bets = _context(book), _bets(book)
    plan = llm.complete_json(
        DISCOVER_SYSTEM, DISCOVER_PROMPT.format(project=book.project, context=context, bets=bets), DISCOVER_SCHEMA
    )

    found: dict[str, Signal] = {}
    for query in plan.get("queries", [])[:max_queries]:
        for signal in search(query, max_results):
            found.setdefault(signal.id, signal)

    book.competitors, book.positioning, book.competitors_mapped = [], [], now
    if not found:
        return []

    sources = "\n\n".join(
        f'<source id="{s.id}" title="{s.title}" url="{s.url}">\n{s.excerpt}\n</source>' for s in found.values()
    )
    result = llm.complete_json(
        ANALYSE_SYSTEM,
        ANALYSE_PROMPT.format(sources=sources, project=book.project, context=context, bets=bets),
        ANALYSE_SCHEMA,
    )

    bet_ids = {b.id for b in book.bets}
    cited: set[str] = set()
    seen: set[str] = set()
    for raw in result.get("competitors", []):
        signal = found.get(raw.get("signal_id", ""))
        cid = _slug(raw.get("name", ""))
        if not signal or cid in seen or not verify_quote(raw.get("quote", ""), signal):
            continue  # never keep a competitor we can't show on a page
        overlaps = []
        for o in raw.get("overlaps", []):
            page = found.get(o.get("signal_id", ""))
            if o.get("bet_id") not in bet_ids or not verify_quote(o.get("quote", ""), page):
                continue
            overlaps.append(
                Overlap(
                    bet_id=o["bet_id"],
                    degree="direct" if str(o.get("degree", "")).lower() == "direct" else "partial",
                    signal_id=page.id,
                    quote=o["quote"],
                    rationale=o.get("rationale", ""),
                    verified=True,
                )
            )
            cited.add(page.id)
        seen.add(cid)
        cited.add(signal.id)
        book.competitors.append(
            Competitor(
                id=cid,
                name=raw["name"],
                url=raw.get("url") or signal.url,
                summary=raw.get("summary", ""),
                signal_id=signal.id,
                quote=raw["quote"],
                overlaps=overlaps,
            )
        )

    for raw in result.get("positioning", []):
        if raw.get("bet_id") in bet_ids and raw["bet_id"] not in {p.bet_id for p in book.positioning}:
            book.positioning.append(
                Positioning(bet_id=raw["bet_id"], advantage=raw.get("advantage", ""), exposure=raw.get("exposure", ""))
            )
            for text in (raw.get("advantage", ""), raw.get("exposure", "")):
                cited.update(sid for sid in re.findall(r"\[(web:[^\]]+)\]", text) if sid in found)

    known = {s.id for s in book.signals}
    book.signals += [found[sid] for sid in found if sid in cited and sid not in known]
    return book.competitors
