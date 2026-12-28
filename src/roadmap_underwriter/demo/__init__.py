"""The demo book: real ingest, verification, scoring and monitoring, recorded model and search output.

Only the model calls and web results are pre-recorded, so the demo runs
without API keys and still exercises everything downstream of them.
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from roadmap_underwriter.connectors.tavily import signals_from_results
from roadmap_underwriter.ingest import ingest
from roadmap_underwriter.landscape import map_competitors
from roadmap_underwriter.models import Book
from roadmap_underwriter.monitor import check_web
from roadmap_underwriter.summary import write_summary
from roadmap_underwriter.directions import write_directions
from roadmap_underwriter.underwriter import underwrite

HERE = Path(__file__).parent
DOCS = HERE / "docs"
EXTRACTION = HERE / "extraction.json"
WEB = HERE / "web.json"
COMPETITORS = HERE / "competitors.json"
SUMMARY = HERE / "summary.json"
DIRECTIONS = HERE / "directions.json"
ECONOMICS = HERE / "economics.json"
CHECKED_AT = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


class RecordedLLM:
    """Replays recorded model responses in order."""

    def __init__(self, *results: dict) -> None:
        self.results = list(results)
        self.prompts: list[str] = []

    def complete_json(self, system: str, prompt: str, schema: dict) -> dict:
        self.prompts.append(prompt)
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


def build_demo_book(with_web_check: bool = True) -> Book:
    book = underwrite(ingest([DOCS]), RecordedLLM(json.loads(EXTRACTION.read_text(encoding="utf-8"))), project="Ledgerly (demo)")
    book.assessed_at = CHECKED_AT
    for i, q in enumerate(book.questions, start=1):  # stable ids, so the static demo doesn't change on every build
        q.id = f"q-demo{i}"
    if not with_web_check:
        return book

    web = json.loads(WEB.read_text(encoding="utf-8"))
    ids = {s.url: s.id for results in web["results"].values() for s in signals_from_results(results, CHECKED_AT)}
    links = [
        {**{k: v for k, v in link.items() if k != "signal_url"}, "signal_id": ids[link["signal_url"]]}
        for link in web["assessment"]["links"]
    ]

    def search(query: str, max_results: int) -> list:
        return signals_from_results(web["results"].get(query, []), CHECKED_AT)[:max_results]

    check_web(book, RecordedLLM(web["plan"], {"links": links}), search, now=CHECKED_AT)
    _map_demo_competitors(book)
    _summarise_demo(book)
    _demo_directions(book)
    _demo_economics(book)
    return book


def _web_ids(book: Book) -> dict[str, str]:
    return {s.url: s.id for s in book.signals if s.source == "web"}


def _summarise_demo(book: Book) -> None:
    ids = _web_ids(book)
    cite = lambda text: re.sub(r"\[\[(.+?)\]\]", lambda m: f"[{ids[m.group(1)]}]", text)  # noqa: E731
    raw = json.loads(SUMMARY.read_text(encoding="utf-8"))["summary"]
    raw = raw | {
        "headline": cite(raw["headline"]),
        "verdict": cite(raw["verdict"]),
        "sections": [sec | {"body": cite(sec["body"])} for sec in raw["sections"]],
        "next_steps": [cite(x) for x in raw["next_steps"]],
    }
    write_summary(book, RecordedLLM(raw), now=CHECKED_AT)


def _demo_economics(book: Book) -> None:
    from roadmap_underwriter.economics import estimate_economics, refresh

    raw = json.loads(ECONOMICS.read_text(encoding="utf-8"))["economics"]
    estimate_economics(book, RecordedLLM(raw), now=CHECKED_AT)
    refresh(book)
    from roadmap_underwriter import learning

    learning.refresh(book)


def _demo_directions(book: Book) -> None:
    ids = _web_ids(book)
    cite = lambda text: re.sub(r"\[\[(.+?)\]\]", lambda m: f"[{ids[m.group(1)]}]", text)  # noqa: E731
    raw = json.loads(DIRECTIONS.read_text(encoding="utf-8"))["directions"]
    raw = {"ideas": [{k: cite(v) for k, v in idea.items()} for idea in raw["ideas"]]}
    write_directions(book, RecordedLLM(raw), now=CHECKED_AT)


def _map_demo_competitors(book: Book) -> None:
    rec = json.loads(COMPETITORS.read_text(encoding="utf-8"))
    ids = {s.url: s.id for results in rec["results"].values() for s in signals_from_results(results, CHECKED_AT)}

    def with_id(item: dict) -> dict:
        out = {k: v for k, v in item.items() if k != "signal_url"}
        return out | {"signal_id": ids[item["signal_url"]]}

    def cite(text: str) -> str:
        return re.sub(r"\[\[(.+?)\]\]", lambda m: f"[{ids[m.group(1)]}]", text)

    analysis = {
        "competitors": [
            with_id(c) | {"overlaps": [with_id(o) for o in c["overlaps"]]} for c in rec["analysis"]["competitors"]
        ],
        "positioning": [
            p | {"advantage": cite(p["advantage"]), "exposure": cite(p["exposure"])} for p in rec["analysis"]["positioning"]
        ],
    }

    def search(query: str, max_results: int) -> list:
        return signals_from_results(rec["results"].get(query, []), CHECKED_AT)[:max_results]

    map_competitors(book, RecordedLLM(rec["discovery"], analysis), search, now=CHECKED_AT)
