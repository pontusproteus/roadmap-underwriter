"""Evaluation suite: how well does the assessment work on roadmaps with known answers?

Each case in evals/cases/ is a roadmap whose bets and weak spots are written down
in advance. A run assesses every case with the real model and measures:

- citation faithfulness: share of quotes found word for word in their source
  (target from docs/v1-scope.md: 95% or more)
- bet recall: share of the roadmap's items it found
- assumption recall: share of the planted weak spots it raised as assumptions
- rating sanity: bets that must not be rated well (no evidence, contradicted) aren't
- unstated coverage: share of bets with at least one unstated assumption

Matching is by keywords, so it's deliberately simple and transparent: a label
matches when every word in one of its alternatives appears in the text. That
under-counts paraphrases; read the report's misses before concluding anything.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from roadmap_underwriter.ingest import ingest
from roadmap_underwriter.llm import LLM
from roadmap_underwriter.models import Bet, Book, Signal
from roadmap_underwriter.underwriter import underwrite

PACKAGE = Path(__file__).parent
TARGET_FAITHFULNESS = 0.95


def matches(text: str, alternatives: list[list[str]]) -> bool:
    text = text.lower()
    return any(all(word.lower() in text for word in words) for words in alternatives)


def case_signals(case: dict, tmp: Path) -> list[Signal]:
    if "sample" in case:
        return ingest([PACKAGE / "demo" / "samples" / f"{case['sample']}.md"])
    if case.get("documents_from") == "demo":
        return ingest([PACKAGE / "demo" / "docs"])
    path = tmp / f"{case['id']}.md"
    path.write_text(case["text"], encoding="utf-8")
    return ingest([path])


@dataclass
class CaseResult:
    id: str
    quotes: int = 0
    verified: int = 0
    bets_expected: int = 0
    bets_found: int = 0
    assumptions_expected: int = 0
    assumptions_found: int = 0
    ratings_checked: int = 0
    ratings_ok: int = 0
    bets_with_unstated: int = 0
    bets_total: int = 0
    misses: list[str] = field(default_factory=list)


def score_case(case: dict, book: Book) -> CaseResult:
    r = CaseResult(id=case["id"])
    links = [l for b in book.bets for a in b.assumptions for l in a.links]
    r.quotes, r.verified = len(links), sum(l.verified for l in links)
    r.bets_total = len(book.bets)
    r.bets_with_unstated = sum(any(a.unstated for a in b.assumptions) for b in book.bets)

    for expected in case["bets"]:
        r.bets_expected += 1
        bet: Bet | None = next((b for b in book.bets if matches(b.title, expected["match"])), None)
        if not bet:
            r.misses.append(f"Bet not found: {expected['name']}")
            r.assumptions_expected += len(expected.get("assumptions", []))
            r.misses += [f"Assumption not raised (bet missing): {a['name']}" for a in expected.get("assumptions", [])]
            continue
        r.bets_found += 1
        for label in expected.get("assumptions", []):
            r.assumptions_expected += 1
            if any(matches(a.statement, label["match"]) for a in bet.assumptions):
                r.assumptions_found += 1
            else:
                r.misses.append(f"Assumption not raised for \u201c{bet.title}\u201d: {label['name']}")
        if "rating_in" in expected:
            r.ratings_checked += 1
            if bet.risk_rating in expected["rating_in"]:
                r.ratings_ok += 1
            else:
                r.misses.append(f"Rated {bet.risk_rating}, expected one of {', '.join(expected['rating_in'])}: {bet.title}")
    return r


def load_cases(folder: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def run(cases: list[dict], llm: LLM, tmp: Path) -> list[CaseResult]:
    results = []
    for case in cases:
        book = underwrite(case_signals(case, tmp), llm, project=case["id"])
        results.append(score_case(case, book))
    return results


def _pct(n: int, d: int) -> str:
    return f"{n / d:.0%} ({n}/{d})" if d else "n/a"


def totals(results: list[CaseResult]) -> dict[str, tuple[int, int]]:
    s = lambda attr: sum(getattr(r, attr) for r in results)  # noqa: E731
    return {
        "Citation faithfulness": (s("verified"), s("quotes")),
        "Bet recall": (s("bets_found"), s("bets_expected")),
        "Assumption recall": (s("assumptions_found"), s("assumptions_expected")),
        "Rating sanity": (s("ratings_ok"), s("ratings_checked")),
        "Bets with an unstated assumption": (s("bets_with_unstated"), s("bets_total")),
    }


def report(results: list[CaseResult], model: str, when: datetime | None = None) -> str:
    when = when or datetime.now(timezone.utc)
    t = totals(results)
    faithful = t["Citation faithfulness"]
    verdict = (
        "meets" if faithful[1] and faithful[0] / faithful[1] >= TARGET_FAITHFULNESS else "is below"
    )
    lines = [
        f"# Evaluation run, {when:%d %b %Y %H:%M} UTC",
        "",
        f"Model: `{model}`. Cases: {len(results)}.",
        "",
        "| Measure | Result |",
        "|---|---|",
        *[f"| {name} | {_pct(*nd)} |" for name, nd in t.items()],
        "",
        f"Citation faithfulness {verdict} the {TARGET_FAITHFULNESS:.0%} target.",
        "",
        "## By case",
        "",
        "| Case | Faithfulness | Bets | Assumptions | Ratings |",
        "|---|---|---|---|---|",
        *[
            f"| {r.id} | {_pct(r.verified, r.quotes)} | {_pct(r.bets_found, r.bets_expected)} | "
            f"{_pct(r.assumptions_found, r.assumptions_expected)} | {_pct(r.ratings_ok, r.ratings_checked)} |"
            for r in results
        ],
        "",
        "## Misses",
        "",
        "Matching is by keyword, so check whether a miss is a real gap or a paraphrase.",
        "",
    ]
    misses = [f"- **{r.id}:** {m}" for r in results for m in r.misses]
    lines += misses or ["None."]
    return "\n".join(lines) + "\n"
