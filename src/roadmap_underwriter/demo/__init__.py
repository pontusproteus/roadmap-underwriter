"""The demo book: real ingest, verification, scoring and monitoring, recorded model and search output.

Only the model calls and web results are pre-recorded, so the demo runs
without API keys and still exercises everything downstream of them.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from roadmap_underwriter.connectors.tavily import signals_from_results
from roadmap_underwriter.ingest import ingest
from roadmap_underwriter.models import Book
from roadmap_underwriter.monitor import check_web
from roadmap_underwriter.underwriter import underwrite

HERE = Path(__file__).parent
DOCS = HERE / "docs"
EXTRACTION = HERE / "extraction.json"
WEB = HERE / "web.json"
CHECKED_AT = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


class RecordedLLM:
    """Replays recorded model responses in order."""

    def __init__(self, *results: dict) -> None:
        self.results = list(results)

    def complete_json(self, system: str, prompt: str, schema: dict) -> dict:
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


def build_demo_book(with_web_check: bool = True) -> Book:
    book = underwrite(ingest([DOCS]), RecordedLLM(json.loads(EXTRACTION.read_text(encoding="utf-8"))), project="Ledgerly (demo)")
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
    return book
