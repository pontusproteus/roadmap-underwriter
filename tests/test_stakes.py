"""What's at stake and how it's built shape the review, the value view and the estimates."""

import pytest

from roadmap_underwriter import economics, edits
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.models import Economics
from roadmap_underwriter.summary import digest
from roadmap_underwriter.underwriter import format_prompt


def test_side_project_solo_build_changes_the_review():
    book = build_demo_book(with_web_check=False)
    side = format_prompt(book.signals, stakes="side", build="solo-ai")
    assert "Don't judge it as a funded venture" in side and "what used to take a team weeks" in side
    plain = format_prompt(book.signals)
    assert "side project" not in plain and "AI coding tools" not in plain


def test_stakes_and_build_reach_the_summary():
    book = build_demo_book(with_web_check=False)
    book.stakes, book.build = "side", "solo-ai"
    text = digest(book)
    assert "side project" in text and "AI coding tools" in text


def test_set_stakes_and_build_validate_and_ask_for_reassessment():
    book = build_demo_book(with_web_check=False)
    edits.set_stage(book, stakes="side", build="solo-ai")
    assert (book.stakes, book.build) == ("side", "solo-ai") and book.needs_reassessment
    with pytest.raises(ValueError):
        edits.set_stage(book, stakes="huge")
    with pytest.raises(ValueError):
        edits.set_stage(book, build="army")


def test_side_projects_get_side_project_suggestions():
    book = build_demo_book()
    book.stakes = "side"
    labels = {r.label for r in economics.portfolio(book)}
    assert labels <= {s[0] for s in economics.SIDE_SUGGESTIONS.values()}
    assert not any("Back it" == r.label for r in economics.portfolio(book))


def test_time_budget_kept_only_for_side_projects():
    raw = {"estimates": [{"bet_id": "bet-2", "value_per_year": 0, "cost_weeks": 0.4, "delay_per_month": 0,
                          "time_budget_hours": 40, "basis": "A weekend or two."}]}
    side = build_demo_book(with_web_check=False)
    side.stakes, side.build = "side", "solo-ai"
    llm = RecordedLLM(raw)
    economics.estimate_economics(side, llm)
    assert side.bets[1].economics.time_budget_hours == 40
    assert "one person's work, with AI coding help" in llm.prompts[0] and "break-even" in llm.prompts[0].lower()

    team = build_demo_book(with_web_check=False)
    economics.estimate_economics(team, RecordedLLM(raw))
    assert team.bets[1].economics.time_budget_hours is None


def test_stakes_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app

    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    res = client.patch("/api/books/demo/stage", json={"stakes": "side", "build": "solo-ai"})
    assert res.status_code == 200, res.text
    book = client.get(f"/api/books/{res.json()['id']}").json()
    assert (book["stakes"], book["build"]) == ("side", "solo-ai")
    assert client.patch("/api/books/demo/stage", json={"stakes": "huge"}).status_code == 400
