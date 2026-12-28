"""Bulk customer evidence: transcripts, support tickets and call notes.

Customer evidence comes in piles, and sorting it against a roadmap's assumptions is
exactly the brute-force reading AI is good at. But it's also the evidence people
trust most, so nothing the model finds counts until a person has accepted it:

1. You upload files and say what they are (interviews, support tickets...) and how
   much to trust them.
2. The model reads them against every assumption and suggests quotes, for or against.
   Each quote is checked word for word; ones that can't be found are dropped.
3. Suggestions wait for review. Accepted ones become evidence with the trust you
   chose; rejected ones are thrown away. Sections nobody cites aren't kept.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from roadmap_underwriter.ingest import load_text, split_sections
from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Book, Signal, SignalLink, Stance
from roadmap_underwriter.underwriter import STRENGTH_RULE, _strength, score_bet, verify_quote

KINDS = {
    "interview": "Customer interview",
    "ticket": "Support ticket",
    "sales": "Sales call notes",
    "survey": "Survey responses",
    "other": "Customer feedback",
}
TRUSTS = ("low", "medium", "high")
MAX_FILES = 20
MAX_CHARS = 300_000        # per upload
CHUNK_CHARS = 50_000       # per model call
MAX_CSV_ROWS = 400

SYSTEM = """You read customer evidence (interview transcripts, support tickets, call notes, \
survey answers) against a product roadmap's assumptions. You find what customers actually \
said or did that bears on each assumption, for or against. Judge only what the text says. \
Every quote is copied verbatim. A customer describing their own behaviour, need or \
willingness to pay is direct evidence; a customer guessing what others want, or a \
salesperson's summary, is indirect. Don't stretch: leave out anything that only loosely \
relates."""

PROMPT = """Roadmap assumptions:
{assumptions}

Customer evidence ({kind}), in sections, each with an id:

{sources}

For each passage that bears on an assumption, give: assumption_id, signal_id, a quote of at \
most 30 words copied character-for-character from that section, the stance (supports, \
contradicts or neutral), the strength, and a one-sentence rationale in plain words. At most \
4 per assumption: the strongest ones, for and against.

{strength_rule}"""

SCHEMA = {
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
                    "stance": {"type": "string", "enum": ["supports", "contradicts", "neutral"]},
                    "strength": {"type": "string", "enum": ["direct", "indirect"]},
                    "rationale": {"type": "string"},
                },
                "required": ["assumption_id", "signal_id", "quote", "stance", "strength", "rationale"],
            },
        }
    },
    "required": ["links"],
}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:40] or "file"


def sections_from(name: str, data: bytes | str, path: Path | None = None) -> list[tuple[str, str]]:
    """Split a file into sections. CSV exports (support tickets, survey answers) become one section per row."""
    if name.lower().endswith(".csv"):
        text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
        rows = list(csv.DictReader(io.StringIO(text)))[:MAX_CSV_ROWS]
        out = []
        for i, row in enumerate(rows, start=1):
            filled = {k: str(v).strip() for k, v in row.items() if k and v and str(v).strip()}
            if filled and not all(re.fullmatch(r"[\d\s#./-]+", v) for v in filled.values()):  # skip rows that are only ids
                body = "\n".join(f"{k}: {v}" for k, v in filled.items())
                out.append((f"row {i}", body))
        return out
    text = load_text(path) if path else (data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data)
    return [(h, b) for h, b in split_sections(text) if b.strip()]


def add_customer_evidence(
    book: Book, files: list[tuple[str, list[tuple[str, str]]]], kind: str, trust: str, llm: LLM,
    now: datetime | None = None,
) -> dict:
    """Read the files against every assumption and add suggestions for review. Returns counts."""
    if kind not in KINDS:
        raise ValueError("Choose what kind of evidence this is.")
    if trust not in TRUSTS:
        raise ValueError("Choose low, medium or high trust.")
    if not files or len(files) > MAX_FILES:
        raise ValueError(f"Choose between 1 and {MAX_FILES} files.")
    now = now or datetime.now(timezone.utc)
    targets = {a.id: (bet, a) for bet in book.bets for a in bet.assumptions}
    if not targets:
        raise ValueError("This roadmap has no assumptions to test yet. Assess it first.")

    existing = {s.id for s in book.signals}
    new: list[Signal] = []
    total = 0
    for name, sections in files:
        base = f"cust:{_slug(name)}"
        n = 2
        while any(s.startswith(base + "#") for s in existing | {x.id for x in new}):
            base = f"cust:{_slug(name)}-{n}"
            n += 1
        for i, (head, body) in enumerate(sections, start=1):
            total += len(body)
            if total > MAX_CHARS:
                raise ValueError("That's more text than one upload can take (about 300,000 characters). Split it into smaller batches.")
            title = f"{KINDS[kind]}: {name}" + (f" \u2014 {head}" if head and head != name else "")
            new.append(Signal(id=f"{base}#{i}", source="customer", title=title, url=None, excerpt=body, observed_at=now))
    if not new:
        raise ValueError("No readable text was found in those files.")

    listing = "\n".join(f"- {a.id} | bet: {bet.title} | {a.type.value}: {a.statement}" for bet, a in targets.values())
    by_id = {s.id: s for s in new}
    chunks, current, size = [], [], 0
    for s in new:
        if current and size + len(s.excerpt) > CHUNK_CHARS:
            chunks.append(current); current, size = [], 0
        current.append(s); size += len(s.excerpt)
    chunks.append(current)

    suggestions, dropped = [], 0
    for chunk in chunks:
        sources = "\n\n".join(f'<source id="{s.id}" title="{s.title}">\n{s.excerpt}\n</source>' for s in chunk)
        raw = llm.complete_json(SYSTEM, PROMPT.format(assumptions=listing, kind=KINDS[kind].lower(), sources=sources,
                                                      strength_rule=STRENGTH_RULE), SCHEMA)
        ids = {s.id for s in chunk}
        for r in raw.get("links", []):
            if r.get("assumption_id") not in targets or r.get("signal_id") not in ids:
                continue
            if not verify_quote(r["quote"], by_id[r["signal_id"]]):
                dropped += 1
                continue
            bet, _ = targets[r["assumption_id"]]
            suggestions.append({
                "id": f"s-{uuid.uuid4().hex[:8]}", "bet_id": bet.id, "assumption_id": r["assumption_id"],
                "signal_id": r["signal_id"], "quote": r["quote"], "stance": r["stance"].lower(),
                "strength": _strength(r.get("strength")), "rationale": r["rationale"], "trust": trust, "kind": kind,
            })

    cited = {x["signal_id"] for x in suggestions}
    book.signals += [s for s in new if s.id in cited]  # sections with nothing in them aren't kept
    book.pending_evidence = (book.pending_evidence or []) + suggestions
    return {"files": len(files), "sections": len(new), "suggestions": len(suggestions), "dropped": dropped}


def review(book: Book, accept: list[str], reject: list[str]) -> dict:
    """Accept suggestions as evidence with their trust level, or throw them away."""
    targets = {a.id: (bet, a) for bet in book.bets for a in bet.assumptions}
    keep, accepted, rejected = [], 0, 0
    touched = set()
    for s in book.pending_evidence:
        if s["id"] in accept and s["assumption_id"] in targets:
            bet, a = targets[s["assumption_id"]]
            if not any(l.signal_id == s["signal_id"] and l.quote == s["quote"] for l in a.links):
                a.links.append(SignalLink(signal_id=s["signal_id"], quote=s["quote"], stance=Stance(s["stance"]),
                                          strength=s.get("strength"), rationale=s["rationale"], verified=True, trust=s["trust"]))
            touched.add(bet.id)
            accepted += 1
        elif s["id"] in reject or s["assumption_id"] not in targets:
            rejected += 1
        else:
            keep.append(s)
    book.pending_evidence = keep
    for bet in book.bets:
        if bet.id in touched:
            score_bet(bet)
    used = {l.signal_id for b in book.bets for a in b.assumptions for l in a.links} | {s["signal_id"] for s in keep}
    book.signals = [s for s in book.signals if s.source != "customer" or s.id in used]
    return {"accepted": accepted, "rejected": rejected, "waiting": len(keep)}
