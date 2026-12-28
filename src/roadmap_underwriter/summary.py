"""Executive summary: a one-page read of a whole book.

The model writes only from a digest of the book: ratings, assumptions and
their state, flags, competitors and positioning. It adds no facts of its own.
Counts and ratings shown beside the summary are computed from the book, not
written by the model. References in the text ([bet-1], [web:...], [doc:...])
are checked, and any that don't exist in the book are removed.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Book, Stance, Summary, SummarySection
from roadmap_underwriter.underwriter import score_bet

SYSTEM = """You write executive summaries of a roadmap evidence review for a \
head of product. You lead with the conclusion. You use only the facts in the \
digest you are given and add nothing from your own knowledge. You keep three \
things apart: what the evidence shows, what it contradicts, and what nobody has \
tested yet. You advise; the reader decides. Plain British English, no hype. Write the way an experienced product person talks to a colleague: everyday words, no consultancy or AI jargon (not "commodity feature", "moat", "table stakes", "underwritten", "de-risk", "north star"). If a technical idea is needed, say what it means in plain words."""

PROMPT = """Roadmap review digest:

{digest}

Write the executive summary:
- headline: one sentence, the single most important conclusion.
- verdict: two or three sentences on where the roadmap stands overall.
- sections: two to four short sections, each one to three sentences. Choose from: \
where it stands out, where it's exposed, what's untested, what changed. Skip any \
the digest gives you nothing for.
- next_steps: three to five concrete actions, each one that would produce evidence \
for or against a specific bet or assumption.
- caveats: up to three limits of this analysis, for example thin evidence, or \
sources that are vendors writing about themselves.
Reference bets as [bet-1] and sources by id, e.g. [web:1a2b3c4d5e], using only ids \
in the digest. Don't repeat ratings or counts unless they matter to the point."""

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "verdict": {"type": "string"},
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
                "required": ["title", "body"],
            },
        },
        "next_steps": {"type": "array", "items": {"type": "string"}},
        "caveats": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "verdict", "sections", "next_steps", "caveats"],
}

_REF = re.compile(r"\[((?:bet-\d+)|(?:web|doc|hn|note|clar|code|cust|exp):[^\]]+)\]")


def _state(assumption) -> str:
    return {
        "holding": "holding",
        "weak": "weakly supported (real support, not enough to hold)",
        "contradicted": "not holding (evidence goes against it)",
    }.get(assumption.status, "untested")


def digest(book: Book) -> str:
    """A compact, factual description of the book for the model to summarise."""
    titles = {b.id: b.title for b in book.bets}
    sources = {s.id: s for s in book.signals}
    from roadmap_underwriter.stage import summary_rule

    lines = [f"Product: {book.project}", summary_rule(book)]
    docs = [s for s in book.signals if s.source == "document"]
    if docs:
        lines.append(f"Description: {docs[0].excerpt[:600]}")

    lines.append("\nBets:")
    for bet in book.bets:
        label = "not rated (no tested evidence)" if bet.risk_rating == "NR" else f"rating {bet.risk_rating}, confidence {bet.confidence:.0%}"
        lines.append(f"- {bet.id} [{bet.horizon.value}] {bet.title}: {label}{'; inferred, not on the roadmap' if bet.inferred else ''}")
        for a in bet.assumptions:
            cites = [link for link in a.links if link.verified and link.stance != Stance.NEUTRAL]
            ev = "; ".join(
                f"{link.stance.value} by {link.signal_id}"
                + (f" (a team note, {link.trust} trust)" if link.trust else "")
                + (" (the team's own answer)" if link.signal_id.startswith("clar:") else "")
                + (" (indirect: general advice or opinion)" if link.strength == "indirect" else "")
                for link in cites
            ) or "no evidence"
            lines.append(f"    - {a.type.value}, {_state(a)}{', unstated' if a.unstated else ''}: {a.statement} ({ev})")

    latest = [f for f in book.flags if book.last_checked and f.raised_at == book.last_checked]
    if latest:
        lines.append("\nFlags from the latest web check:")
        lines += [f"- {f.bet_id} {f.direction}: {f.explanation}" for f in latest]

    if book.competitors_mapped:
        lines.append(f"\nCompetitors ({len(book.competitors)} found):")
        for c in book.competitors:
            overlaps = ", ".join(f"{o.degree} with {o.bet_id}" for o in c.overlaps) or "product overall"
            host = urlparse(sources[c.signal_id].url or "").hostname if c.signal_id in sources else ""
            who = {"own": "its own website", "competitor": f"a page by {c.evidence_publisher}, a competitor"}.get(
                c.evidence_from, "an independent page"
            )
            lines.append(f"- {c.name}: {c.summary} Overlap: {overlaps}. Evidence: {c.signal_id} on {host}, {who}")
        for p in book.positioning:
            lines.append(f"- Positioning for {p.bet_id} ({titles.get(p.bet_id, '')}): stands out: {p.advantage} | exposed: {p.exposure}")

    from roadmap_underwriter.economics import digest_lines

    lines += digest_lines(book)
    notes = [s for s in book.signals if s.source == "note"]
    if notes:
        lines.append("\nTeam notes (anecdotal evidence the team added, with the trust they gave it):")
        lines += [f"- {s.id} from {s.title}: {s.excerpt[:300]}" for s in notes]

    web = [s for s in book.signals if s.source in ("web", "hackernews")]
    if web:
        lines.append("\nWeb sources (id, publisher, title):")
        lines += [f"- {s.id} {urlparse(s.url or '').hostname}: {s.title}" for s in web]
    return "\n".join(lines)


def _clean(text: str, known: set[str]) -> str:
    text = _REF.sub(lambda m: m.group(0) if m.group(1) in known else "", text)
    return re.sub(r"\s+([.,;:])", r"\1", re.sub(r"[ \t]{2,}", " ", text)).strip()


def write_summary(book: Book, llm: LLM, now: datetime | None = None) -> Summary:
    """Write and attach the book's executive summary. Returns it."""
    for bet in book.bets:  # summarise current scores, not stale saved ones
        score_bet(bet)
    raw = llm.complete_json(SYSTEM, PROMPT.format(digest=digest(book)), SCHEMA)
    known = {b.id for b in book.bets} | {s.id for s in book.signals}
    book.summary = Summary(
        headline=_clean(raw.get("headline", ""), known),
        verdict=_clean(raw.get("verdict", ""), known),
        sections=[
            SummarySection(title=s["title"].strip(), body=_clean(s["body"], known))
            for s in raw.get("sections", [])
            if s.get("title") and s.get("body")
        ][:4],
        next_steps=[_clean(x, known) for x in raw.get("next_steps", []) if x.strip()][:5],
        caveats=[_clean(x, known) for x in raw.get("caveats", []) if x.strip()][:3],
        written_at=now or datetime.now(timezone.utc),
    )
    return book.summary


def is_stale(book: Book) -> bool:
    """True when the book has an assessment, web check or competitor map newer than its summary."""
    if not book.summary:
        return False
    newer = [t for t in (book.assessed_at, book.last_checked, book.competitors_mapped) if t]
    return any(t > book.summary.written_at for t in newer)
