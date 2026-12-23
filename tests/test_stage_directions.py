import pytest

from roadmap_underwriter import edits
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.directions import write_directions
from roadmap_underwriter.models import Stage
from roadmap_underwriter.summary import digest
from roadmap_underwriter.underwriter import format_prompt


def test_stage_changes_what_the_review_asks():
    book = build_demo_book(with_web_check=False)
    exploring = format_prompt(book.signals, Stage.EXPLORING, "Would PMs use this?")
    assert "Don't judge it as a funded commercial product" in exploring
    assert "Would PMs use this?" in exploring
    assert "funded commercial" not in format_prompt(book.signals)


def test_stage_in_summary_digest():
    book = build_demo_book(with_web_check=False)
    book.stage, book.learning_goal = Stage.EXPLORING, "Is the problem real?"
    text = digest(book)
    assert "Product stage: exploring" in text and "cheapest tests" in text and "Is the problem real?" in text


def test_changing_stage_asks_for_reassessment():
    book = build_demo_book(with_web_check=False)
    edits.set_stage(book, "validating", "")
    assert not book.needs_reassessment  # nothing changed
    edits.set_stage(book, "exploring", "  find the user  ")
    assert book.stage == Stage.EXPLORING and book.learning_goal == "find the user" and book.needs_reassessment
    with pytest.raises(ValueError):
        edits.set_stage(book, "mature")


def test_directions_must_cite_real_evidence():
    book = build_demo_book(with_web_check=False)
    idea = {"title": "T", "idea": "I", "first_test": "F"}
    raw = {"ideas": [
        idea | {"angle": "narrower_start", "prompted_by": "Demand is unsized [bet-3] [web:made-up]"},
        idea | {"angle": "different_user", "prompted_by": "No reference at all"},
        idea | {"angle": "different_job", "prompted_by": "Only an invented one [bet-99]"},
        idea | {"angle": "narrower_start", "prompted_by": "A second idea for the same angle [bet-1]"},
        idea | {"angle": "flip_a_finding", "prompted_by": "Competitor gives it away [bet-1]"},
    ]}
    d = write_directions(book, RecordedLLM(raw))
    assert [i.angle for i in d.ideas] == ["flip_a_finding", "narrower_start"]  # in angle order
    narrower = d.ideas[1]
    assert narrower.cites == ["bet-3"] and "web:made-up" not in narrower.prompted_by
    assert book.directions is d and d.stage == book.stage


def test_demo_has_directions():
    book = build_demo_book()
    assert len(book.directions.ideas) == 4 and all(i.cites for i in book.directions.ideas)


def test_stage_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app

    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    res = client.patch("/api/books/demo/stage", json={"stage": "exploring", "goal": "Is it useful?"})
    assert res.status_code == 200, res.text
    book = client.get(f"/api/books/{res.json()['id']}").json()
    assert book["stage"] == "exploring" and book["learning_goal"] == "Is it useful?" and book["needs_reassessment"]
    assert client.patch("/api/books/demo/stage", json={"stage": "huge"}).status_code == 400
