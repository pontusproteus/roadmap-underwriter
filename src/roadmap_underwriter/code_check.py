"""Check the code: test effort and feasibility assumptions against the source itself.

Docs say what the team believes about effort and feasibility; the code shows whether
it's true. Sending a whole codebase would be too big, too costly and mostly irrelevant,
so this reads only a handful of files, each for a stated reason:

1. The model sees the assumptions and the repository's file list (paths only) and,
   for the assumptions code can inform, names files to read and terms to search for.
2. The app reads at most MAX_PER_ASSUMPTION files per assumption and MAX_FILES in all,
   each cut to a fixed length.
3. The model judges each assumption against those files, quoting the actual lines.
   Quotes are verified, bets re-scored by the usual rules, and changes flagged.

Which files were read for which assumption is recorded, so the user can see it.
It's off until the user turns it on for a repository.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from pydantic import BaseModel

from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Book, Flag, Signal, SignalLink, Stance
from roadmap_underwriter.monitor import raise_flags
from roadmap_underwriter.underwriter import STRENGTH_RULE, _strength, verify_quote

MAX_FILES = 15
MAX_PER_ASSUMPTION = 4
MAX_LISTED = 1500  # paths shown to the model


class CodeSource(Protocol):
    repo: str

    def tree(self) -> list[dict]: ...
    def search(self, term: str, limit: int = 3) -> list[str]: ...
    def read(self, path: str) -> str: ...
    def url(self, path: str) -> str: ...


class CodeRead(BaseModel):
    assumption_id: str
    why: str
    paths: list[str]


PLAN_SYSTEM = """You are a pragmatic engineering lead helping a product team check its \
roadmap against its codebase. You pick which assumptions the code can genuinely inform \
(how much work something is, whether it's feasible, what it depends on, whether part \
of it already exists, how maintainable it is) and which files would show it. You never \
pick assumptions about whether customers want something: code can't show that."""

PLAN_PROMPT = """Product: {project}

Assumptions:
{assumptions}

Files in the repository {repo} (paths only{more}):
{files}

For each assumption the code can inform, give:
- assumption_id
- why: one sentence on what the code could show about it
- paths: up to {per} files from the list above most likely to show it
- search_terms: up to 2 short terms (function, class or module names) to search the code for
Skip assumptions the code can't inform. Prefer few, well-chosen files."""

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "assumption_id": {"type": "string"},
                    "why": {"type": "string"},
                    "paths": {"type": "array", "items": {"type": "string"}},
                    "search_terms": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["assumption_id", "why", "paths", "search_terms"],
            },
        }
    },
    "required": ["checks"],
}

ASSESS_SYSTEM = """You judge whether source files support or contradict roadmap assumptions \
about effort, feasibility, dependencies and what already exists. Judge only what the code \
shows, not what you assume about it. Every quote is copied verbatim from the file. Leave \
out files that don't bear on the assumption."""

ASSESS_PROMPT = """Source files:

{sources}

Assumptions, with the files read for each and why:
{assumptions}

For each file that bears on its assumption, give: assumption_id, signal_id, a quote of at \
most 30 words copied character-for-character from that file (a line or two of code or a \
comment), the stance (supports, contradicts or neutral), the strength, and a one-sentence \
rationale in plain words a product manager understands.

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


def code_id(path: str) -> str:
    return f"code:{path}"


def check_code(book: Book, llm: LLM, code: CodeSource, now: datetime | None = None) -> list[Flag]:
    """Update `book` in place with evidence from the code. Returns the new flags."""
    now = now or datetime.now(timezone.utc)
    targets = {a.id: (bet, a) for bet in book.bets for a in bet.assumptions}
    if not targets:
        return []
    tree = code.tree()
    paths = [b["path"] for b in tree]
    listing = "\n".join(f"- {a.id} | bet: {bet.title} | {a.type.value}: {a.statement}" for bet, a in targets.values())
    plan = llm.complete_json(PLAN_SYSTEM, PLAN_PROMPT.format(
        project=book.project, assumptions=listing, repo=code.repo, per=MAX_PER_ASSUMPTION,
        files="\n".join(paths[:MAX_LISTED]), more=f", first {MAX_LISTED} of {len(paths)}" if len(paths) > MAX_LISTED else "",
    ), PLAN_SCHEMA)

    known_paths = set(paths)
    reads: list[CodeRead] = []
    chosen: list[str] = []
    for check in plan.get("checks", []):
        a_id = check.get("assumption_id")
        if a_id not in targets or any(r.assumption_id == a_id for r in reads):
            continue
        picked = [p for p in check.get("paths", []) if p in known_paths]
        for term in check.get("search_terms", [])[:2]:
            picked += code.search(term)
        picked = list(dict.fromkeys(picked))
        room = MAX_FILES - len(set(chosen))
        picked = [p for p in picked if p in chosen][:MAX_PER_ASSUMPTION] + \
                 [p for p in picked if p not in chosen][:max(0, min(room, MAX_PER_ASSUMPTION))]
        picked = picked[:MAX_PER_ASSUMPTION]
        if picked:
            reads.append(CodeRead(assumption_id=a_id, why=str(check.get("why", "")).strip(), paths=picked))
            chosen += [p for p in picked if p not in chosen]

    book.code_checked = now
    book.code_reads = [r.model_dump() for r in reads]
    if not reads:
        return []

    known = {s.id: s for s in book.signals}
    for path in chosen:
        known[code_id(path)] = Signal(id=code_id(path), source="code", title=f"{code.repo}/{path}",
                                      url=code.url(path), excerpt=code.read(path), observed_at=now)
    sources = "\n\n".join(f'<source id="{code_id(p)}" title="{p}">\n{known[code_id(p)].excerpt}\n</source>' for p in chosen)
    per_assumption = "\n".join(
        f"- {r.assumption_id}: {targets[r.assumption_id][1].statement} (files: {', '.join(code_id(p) for p in r.paths)}; why: {r.why})"
        for r in reads
    )
    assessment = llm.complete_json(ASSESS_SYSTEM, ASSESS_PROMPT.format(
        sources=sources, assumptions=per_assumption, strength_rule=STRENGTH_RULE), ASSESS_SCHEMA)

    before = {bet.id: (bet.risk_rating, {a.id: a.holding for a in bet.assumptions}) for bet in book.bets}
    allowed = {r.assumption_id: {code_id(p) for p in r.paths} for r in reads}
    for a_id in allowed:  # this check's judgement replaces earlier code evidence for the same assumption
        a = targets[a_id][1]
        a.links = [l for l in a.links if not l.signal_id.startswith("code:")]
    added: dict[str, list[SignalLink]] = {}
    for raw in assessment.get("links", []):
        a_id, sid = raw.get("assumption_id"), raw.get("signal_id")
        if a_id not in allowed or sid not in allowed[a_id]:
            continue
        link = SignalLink(signal_id=sid, quote=raw["quote"], stance=Stance(raw["stance"].lower()),
                          strength=_strength(raw.get("strength")), rationale=raw["rationale"],
                          verified=verify_quote(raw["quote"], known[sid]))
        targets[a_id][1].links.append(link)
        added.setdefault(a_id, []).append(link)

    cited = {l.signal_id for b in book.bets for a in b.assumptions for l in a.links if l.signal_id.startswith("code:")}
    book.signals = [s for s in book.signals if s.source != "code" or s.id in cited]
    have = {s.id for s in book.signals}
    book.signals += [known[sid] for sid in sorted(cited) if sid not in have and sid in known]
    return raise_flags(book, before, added, known, now)
