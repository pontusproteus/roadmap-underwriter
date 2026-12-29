from datetime import date

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from roadmap_underwriter.demo import build_demo_book  # noqa: E402
from roadmap_underwriter.notes import add_note, remove_note, set_trust  # noqa: E402
from roadmap_underwriter.summary import digest  # noqa: E402
from roadmap_underwriter.web.app import app  # noqa: E402

client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})


def untested(book):
    """bet-2's strategic assumption in a demo book with its evidence removed, base confidence 0.7."""
    a = next(a for a in book.bets[1].assumptions if a.type.value == "strategic")
    a.links = []
    return a


@pytest.mark.parametrize("trust, stance, confidence, status", [
    ("low", "supports", 0.35, "weak"),          # some support, but can't carry it alone
    ("medium", "supports", 0.70, "holding"),
    ("high", "supports", 0.70, "holding"),
    ("low", "contradicts", 0.30, "untested"),  # capped at 0.35, then -0.05; too weak to overturn it alone
    ("medium", "contradicts", 0.25, "contradicted"),
    ("high", "contradicts", 0.15, "contradicted"),
])
def test_trust_sets_how_much_a_note_counts(trust, stance, confidence, status):
    book = build_demo_book(with_web_check=False)
    a = untested(book)
    add_note(book, a.id, "Owners told us they forget to chase.", "Call with a customer", stance, trust, date(2026, 12, 12))
    assert (a.confidence, a.status) == (confidence, status)


def test_change_trust_and_remove():
    book = build_demo_book(with_web_check=False)
    a = untested(book)
    note = add_note(book, a.id, "Three owners said this.", "Sales calls, Dec", "supports", "low")
    assert a.status == "weak"
    set_trust(book, note.id, "high")
    assert a.status == "holding"
    remove_note(book, note.id)
    assert a.status == "untested" and note.id not in {s.id for s in book.signals}


def test_notes_reach_the_summary_with_their_trust():
    book = build_demo_book(with_web_check=False)
    a = untested(book)
    note = add_note(book, a.id, "Finance leads want this.", "Interview, 3 Dec", "supports", "medium")
    text = digest(book)
    assert f"supports by {note.id} (a team note, medium trust)" in text and "Interview, 3 Dec" in text


@pytest.mark.parametrize("kwargs, message", [
    ({"text": " "}, "Write what was said"),
    ({"source": ""}, "where it came from"),
    ({"stance": "neutral"}, "supports"),
    ({"trust": "total"}, "low, medium or high"),
    ({"assumption_id": "bet-9-a1"}, "isn't in this roadmap"),
])
def test_bad_notes_are_refused(kwargs, message):
    book = build_demo_book(with_web_check=False)
    args = {"assumption_id": "bet-1-a1", "text": "t", "source": "s", "stance": "supports", "trust": "low"} | kwargs
    with pytest.raises(ValueError, match=message):
        add_note(book, **args)


def test_notes_api_round_trip(monkeypatch, tmp_path):
    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    body = {"assumption_id": "bet-3-a2", "text": "Two prospects asked for euro invoicing this month.",
            "source": "Sales calls, Dec", "stance": "supports", "trust": "medium", "on": "2026-12-15"}
    res = client.post("/api/books/demo/notes", json=body)
    assert res.status_code == 200, res.text
    book_id = res.json()["id"]
    assert book_id != "demo"  # the demo itself never changes
    book = client.get(f"/api/books/{book_id}").json()
    assert book["project"] == "Ledgerly (your copy)"
    note = next(s for s in book["signals"] if s["source"] == "note")
    assert note["title"] == "Sales calls, Dec" and note["observed_at"].startswith("2026-12-15")

    assert client.put(f"/api/books/{book_id}/notes/{note['id']}", json={"trust": "high"}).json()["id"] == book_id
    links = [l for b in client.get(f"/api/books/{book_id}").json()["bets"] for a in b["assumptions"] for l in a["links"]
             if l["signal_id"] == note["id"]]
    assert links[0]["trust"] == "high"

    assert client.delete(f"/api/books/{book_id}/notes/{note['id']}").status_code == 200
    assert all(s["source"] != "note" for s in client.get(f"/api/books/{book_id}").json()["signals"])
    assert client.post("/api/books/demo/notes", json=body | {"on": "12/15/2026"}).status_code == 400
    assert client.delete(f"/api/books/{book_id}/notes/note:missing").status_code == 400
