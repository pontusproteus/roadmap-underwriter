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
from urllib.parse import urlparse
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

First name the product's category as a buyer would search for it, in 2 to 5 words \
(e.g. "invoicing software for small businesses"). Then write 3 to 4 more web \
searches that would find competitors to the product and its bets: "alternatives \
to" searches naming the best-known product in the category, and searches for the \
specific capability in a bet. Keep each short."""

DISCOVER_SCHEMA = {
    "type": "object",
    "properties": {"category": {"type": "string"}, "queries": {"type": "array", "items": {"type": "string"}}},
    "required": ["category", "queries"],
}

ANALYSE_SYSTEM = """You map a product's competitors using only the search results \
given. You never name a product that isn't in the results, and every quote is \
copied verbatim from the result it cites. Many results are vendors writing \
about their own market, often ranking themselves first: treat their claims about \
themselves and their rivals as marketing. When the results don't show an \
advantage, you say so plainly instead of guessing. Write the way an experienced product person talks to a colleague: everyday words, no consultancy or AI jargon (not "commodity feature", "moat", "table stakes", "underwritten", "de-risk", "north star"). If a technical idea is needed, say what it means in plain words."""

ANALYSE_PROMPT = """Search results:

{sources}

Our product: {project}
{context}

Our roadmap bets:
{bets}

1. competitors: every distinct product or company in the results that a customer \
could use instead of ours, or that does what one of our bets plans. For each: name; \
website: the product's own site, only if it appears in the results as a result URL \
or in result text, otherwise ""; a one-sentence summary of what it does; and \
evidence: signal_id plus a quote of at most 30 words copied character-for-character \
from that result showing what it does. Prefer evidence from the product's own page \
when the results include one.
   comparability, judged only from what the results say: customer: who it's for, in a few words (e.g. "enterprise product marketing teams"); customer_match: "same" if it serves the same customers as our product (as our context and bets describe them), "adjacent" if a neighbouring group, "different" otherwise; pricing: its price or pricing model only if a result states it (e.g. "from $29/month", "free and open source"), otherwise ""; maturity: "established" (widely used or long-running), "growing", "early" (new, beta or small) or "unknown" if the results don't show it.
   overlaps: for each of our bets it competes with, the bet_id, degree ("direct" if \
it does the same thing, "partial" if it covers part of it or a close substitute), \
a verbatim quote from a result, its signal_id, and a one-sentence rationale.
   Leave out articles, directories and publishers unless they are themselves a product.
2. positioning: for each bet, "advantage": where the bet might stand out against \
these competitors, and "exposure": where it doesn't, or where a competitor is \
ahead. One to three sentences each, citing result ids in square brackets, e.g. \
[web:1a2b3c4d5e] or [hn:12345]. If nothing in the results shows an advantage, say that it's unclear."""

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
                    "website": {"type": "string"},
                    "summary": {"type": "string"},
                    **_QUOTE,
                    "customer": {"type": "string"},
                    "customer_match": {"type": "string", "enum": ["same", "adjacent", "different"]},
                    "pricing": {"type": "string"},
                    "maturity": {"type": "string", "enum": ["established", "growing", "early", "unknown"]},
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
                "required": ["name", "website", "summary", "signal_id", "quote", "customer", "customer_match",
                             "pricing", "maturity", "overlaps"],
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


def _host(url: str | None) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _name_matches_host(name: str, host: str) -> bool:
    """Whether a host name looks like the product's own domain, e.g. Compttr and compttr.com."""
    squashed = re.sub(r"[^a-z0-9]", "", name.lower())
    first = re.sub(r"[^a-z0-9]", "", name.lower().split()[0]) if name.split() else ""
    labels = re.split(r"[.\-]", host)[:-1]  # ignore the top-level domain
    return any(
        (len(squashed) >= 4 and squashed in label)
        or (len(first) >= 3 and label == first)
        or (len(first) >= 5 and label.endswith(first))  # getperspective.ai for Perspective AI
        for label in labels
    )


def _website_matches_host(website: str | None, host: str) -> bool:
    site = _host(website)
    return bool(site) and (host == site or host.endswith("." + site))


def attribute_sources(book: Book) -> None:
    """Label who wrote the page each competitor was found on: itself, another competitor, or neither.

    Deterministic, so it's also applied to books mapped before these labels existed.
    """
    pages = {s.id: s for s in book.signals}
    for comp in book.competitors:
        # Older books stored an article URL here; a product website is always a site root.
        if comp.url and urlparse(comp.url).path not in ("", "/"):
            comp.url = None
    for comp in book.competitors:
        host = _host(pages[comp.signal_id].url) if comp.signal_id in pages else ""
        if not host:
            continue
        publisher = next((c for c in book.competitors if _name_matches_host(c.name, host)), None) or next(
            (c for c in book.competitors if _website_matches_host(c.url, host)), None
        )
        if publisher is comp:
            comp.evidence_from, comp.evidence_publisher = "own", None
        elif publisher:
            comp.evidence_from, comp.evidence_publisher = "competitor", publisher.name
        else:
            comp.evidence_from, comp.evidence_publisher = "independent", None


def _seen_website(website: str, found: dict[str, Signal]) -> str | None:
    """Keep a website only if its domain appears in the results (as a URL or in text)."""
    host = _host(website if "//" in website else f"https://{website}")
    if not host or "." not in host:
        return None
    for s in found.values():
        if _host(s.url) == host or _host(s.url).endswith("." + host) or host in s.excerpt.lower():
            return f"https://{host}"
    return None


def map_competitors(
    book: Book,
    llm: LLM,
    search: Search,
    max_queries: int = 6,
    max_results: int = 5,
    now: datetime | None = None,
) -> list[Competitor]:
    """Replace the book's competitor map in place. Returns the competitors kept."""
    now = now or datetime.now(timezone.utc)
    context, bets = _context(book), _bets(book)
    plan = llm.complete_json(
        DISCOVER_SYSTEM, DISCOVER_PROMPT.format(project=book.project, context=context, bets=bets), DISCOVER_SCHEMA
    )

    # Always search the category itself, so the obvious incumbents are found too.
    category = str(plan.get("category", "")).strip()
    generic = ("software", "tool", "tools", "app", "apps", "platform", "platforms")
    best = f"best {category}" if category.lower().endswith(generic) else f"best {category} software"
    queries = [best, f"{category} alternatives"] if category else []
    for q in plan.get("queries", []):
        if q.strip() and q.strip().lower() not in {x.lower() for x in queries}:
            queries.append(q.strip())

    found: dict[str, Signal] = {}
    for query in queries[:max_queries]:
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
                url=_seen_website(raw.get("website") or "", found),
                summary=raw.get("summary", ""),
                signal_id=signal.id,
                quote=raw["quote"],
                overlaps=overlaps,
                customer=str(raw.get("customer") or "")[:120],
                customer_match=raw.get("customer_match") if raw.get("customer_match") in ("same", "adjacent", "different") else "",
                pricing=str(raw.get("pricing") or "")[:120],
                maturity=raw.get("maturity") if raw.get("maturity") in ("established", "growing", "early", "unknown") else "",
            )
        )

    for raw in result.get("positioning", []):
        if raw.get("bet_id") in bet_ids and raw["bet_id"] not in {p.bet_id for p in book.positioning}:
            book.positioning.append(
                Positioning(bet_id=raw["bet_id"], advantage=raw.get("advantage", ""), exposure=raw.get("exposure", ""))
            )
            for text in (raw.get("advantage", ""), raw.get("exposure", "")):
                cited.update(sid for sid in re.findall(r"\[([a-z]+:[^\]]+)\]", text) if sid in found)

    known = {s.id for s in book.signals}
    book.signals += [found[sid] for sid in found if sid in cited and sid not in known]
    attribute_sources(book)
    return book.competitors
