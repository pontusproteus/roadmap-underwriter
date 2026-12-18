import json
from pathlib import Path

from roadmap_underwriter.models import Book

DEMO = Path(__file__).parents[1] / "src" / "roadmap_underwriter" / "demo" / "book.json"


def test_demo_book_loads():
    book = Book.model_validate(json.loads(DEMO.read_text()))
    assert book.bets
    assert all(bet.assumptions for bet in book.bets)
