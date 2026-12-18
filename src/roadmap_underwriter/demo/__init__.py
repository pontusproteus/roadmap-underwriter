"""The demo book: real ingest, real verification and scoring, canned model output.

Only the model step is pre-recorded, so the demo runs without an API key and
still exercises everything downstream of the model.
"""

import json
from pathlib import Path

from roadmap_underwriter.ingest import ingest
from roadmap_underwriter.models import Book
from roadmap_underwriter.underwriter import underwrite

HERE = Path(__file__).parent
DOCS = HERE / "docs"
EXTRACTION = HERE / "extraction.json"


class RecordedLLM:
    def __init__(self, result: dict) -> None:
        self.result = result

    def complete_json(self, system: str, prompt: str, schema: dict) -> dict:
        return self.result


def build_demo_book() -> Book:
    recorded = RecordedLLM(json.loads(EXTRACTION.read_text()))
    return underwrite(ingest([DOCS]), recorded, project="Ledgerly (demo)")
