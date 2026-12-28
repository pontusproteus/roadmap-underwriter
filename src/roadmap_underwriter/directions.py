"""Directions: possible ways to take the product, as ideas to consider.

This is a separate step from the review on purpose. The review is sceptical and
asks whether each bet will pay off; asking the same prompt for fresh ideas gets
the obvious ones. Here the model gets the same digest of the evidence, but is
asked for one idea from each of a fixed set of angles, so the ideas spread out
instead of clustering. Every idea must point at the evidence that prompted it;
ideas whose references don't exist in the book are dropped.

Ideas are never scored and never change a rating.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Book, Directions, Idea
from roadmap_underwriter.summary import _clean, digest

ANGLES = {
    "different_user": (
        "A different user",
        "Someone other than the intended user who has the same problem, or a sharper version of it.",
    ),
    "different_job": (
        "A different job",
        "Something else people could use what's been built for, that they'd value more.",
    ),
    "flip_a_finding": (
        "Turn a finding round",
        "Take the strongest evidence against a bet and ask what product that evidence is asking for. "
        "For example, if people abandon tools because they're noisy, the opening may be the quiet one.",
    ),
    "narrower_start": (
        "Start narrower",
        "The smallest, most specific version that one kind of person would want badly.",
    ),
    "adjacent_use": (
        "Use what's there",
        "Something the existing work (its data, its method, its parts) makes easy that isn't on the roadmap.",
    ),
}

SYSTEM = """You help a product team think laterally about where to take their product. \
You are not reviewing the roadmap; that has been done. Your job is to suggest directions \
the team may not have considered, each grounded in something real in the evidence. \
Avoid the obvious next feature. Prefer ideas that surprise a little but survive a second \
look. You use only the facts in the digest, add nothing from your own knowledge about \
named companies, and present every idea as something to consider, not a conclusion. \
Plain British English. Write the way an experienced product person talks to a colleague: \
everyday words, no consultancy or AI jargon."""

PROMPT = """Roadmap review digest:

{digest}

Suggest one direction from each of these angles:
{angles}

For each:
- angle: its key from the list above
- title: a few words
- idea: two or three sentences on what the product would become or add
- prompted_by: one or two sentences on what in the digest suggested it, citing at least \
one bet or source id in square brackets, e.g. [bet-2] or [web:1a2b3c4d5e]
- first_test: the cheapest way to find out whether it's worth pursuing, sized for the \
product's stage
If an angle genuinely has nothing in the digest to build on, skip it rather than invent."""

SCHEMA = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "angle": {"type": "string", "enum": list(ANGLES)},
                    "title": {"type": "string"},
                    "idea": {"type": "string"},
                    "prompted_by": {"type": "string"},
                    "first_test": {"type": "string"},
                },
                "required": ["angle", "title", "idea", "prompted_by", "first_test"],
            },
        }
    },
    "required": ["ideas"],
}

_ANY_REF = re.compile(r"\[((?:bet-\d+)|(?:web|doc|hn|note|clar|code|cust|exp):[^\]]+)\]")


def write_directions(book: Book, llm: LLM, now: datetime | None = None) -> Directions:
    angles = "\n".join(f"- {key}: {name}. {why}" for key, (name, why) in ANGLES.items())
    raw = llm.complete_json(SYSTEM, PROMPT.format(digest=digest(book), angles=angles), SCHEMA)
    known = {b.id for b in book.bets} | {s.id for s in book.signals}

    ideas: list[Idea] = []
    seen: set[str] = set()
    for r in raw.get("ideas", []):
        angle = r.get("angle")
        if angle not in ANGLES or angle in seen:
            continue
        cites = [c for c in _ANY_REF.findall(r.get("prompted_by", "") + " " + r.get("idea", "")) if c in known]
        if not cites:  # an idea must rest on something in the book
            continue
        seen.add(angle)
        ideas.append(
            Idea(
                angle=angle,
                title=r["title"].strip(),
                idea=_clean(r["idea"], known),
                prompted_by=_clean(r["prompted_by"], known),
                first_test=_clean(r["first_test"], known),
                cites=list(dict.fromkeys(cites)),
            )
        )
    ideas.sort(key=lambda i: list(ANGLES).index(i.angle))
    book.directions = Directions(ideas=ideas, written_at=now or datetime.now(timezone.utc), stage=book.stage)
    return book.directions
