from datetime import datetime, timezone

import pytest

from roadmap_underwriter import edits
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.reassess import reassess
from roadmap_underwriter.underwriter import LATER_QUESTIONS, format_prompt

NOW = datetime(2027, 1, 5, tzinfo=timezone.utc)


def demo():
    return build_demo_book(with_web_check=False)


def test_questions_point_at_assumptions_and_offer_answers():
    book = demo()
    q = book.questions[0]
    assert q.bet_id == "bet-1" and q.assumption_id == "bet-1-a2"
    assert q.options == ["Mostly other businesses", "Mostly individuals", "About half and half"]
    assert "payer trust" in q.would_change
    assert book.questions[1].assumption_id is None  # about the bet as a whole


def test_prompt_says_zero_questions_is_fine_and_caps_them():
    prompt = format_prompt(demo().signals, max_questions=2)
    assert "Asking nothing is a good result" in prompt and "Ask at most 2." in prompt


def _answer_to(clar_id):
    """A revision where bet-1-a2 now holds on the team's answer, and the model asks three new questions."""
    return {
        "bets": [
            {"id": "bet-1", "title": "Pay by bank", "horizon": "now", "inferred": False, "case": "c",
             "assumptions": [
                 {"id": "bet-1-a2", "statement": "Payers will trust the flow", "type": "demand", "confidence": 0.8,
                  "unstated": False, "evidence": [{"signal_id": clar_id, "quote": "Mostly other businesses",
                                                   "stance": "supports", "strength": "direct", "rationale": "r"}]},
                 {"id": "", "statement": "Brand new", "type": "effort", "confidence": 0.3, "unstated": False, "evidence": []},
             ]},
        ],
        "questions": [
            {"bet": 1, "assumption": 2, "question": f"Q{i}?", "why": "w", "would_change": "c", "options": ["a", "b"]}
            for i in range(3)
        ],
    }


def test_reassess_records_changes_caps_questions_and_keeps_dont_know():
    book = demo()
    trust, committed, currency = book.questions
    clar = edits.add_context(book, "Mostly other businesses", trust.id)
    edits.set_unknown(book, currency.id)
    before = {a.id: a.status for b in book.bets for a in b.assumptions}

    llm = RecordedLLM(_answer_to(clar.id))
    reassess(book, llm, now=NOW)

    assert "doesn't know the answer to yet" in llm.prompts[-1] and currency.question in llm.prompts[-1]
    open_q = [q for q in book.questions if not q.answer_id and not q.unknown]
    assert 1 <= len(open_q) <= LATER_QUESTIONS, "re-assessing asks at most two new questions, one per assumption"
    assert committed not in book.questions, "an unanswered old question is replaced"
    assert trust in book.questions and currency in book.questions and currency.unknown

    by_id = {c.assumption_id: c for c in book.changes}
    moved = by_id["bet-1-a2"]
    assert moved.before == before["bet-1-a2"] and moved.after == "holding" and moved.answers == [clar.id]
    new = next(c for c in book.changes if c.statement == "Brand new")
    assert new.before is None and new.after == "untested"
    assert by_id["bet-1-a3"].after is None   # dropped from the revision
    assert by_id["bet-2-a1"].after is None   # its bet was dropped
    assert book.changes_at == NOW


def test_dont_know_yet():
    book = demo()
    q = book.questions[0]
    edits.set_unknown(book, q.id)
    assert q.unknown and not book.needs_reassessment
    edits.add_context(book, "Mostly individuals", q.id)
    assert not q.unknown, "answering after all reopens it as answered"
    with pytest.raises(ValueError):
        edits.set_unknown(book, q.id)
    with pytest.raises(ValueError):
        edits.set_unknown(book, "q-nope")


def test_question_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    res = client.patch("/api/books/demo/questions/q-demo3", json={"unknown": True})
    assert res.status_code == 200, res.text
    book = client.get(f"/api/books/{res.json()['id']}").json()
    assert next(q for q in book["questions"] if q["id"] == "q-demo3")["unknown"]
    assert client.patch("/api/books/demo/questions/q-nope", json={"unknown": True}).status_code == 400


def test_questions_that_change_nothing_are_dropped_by_rule():
    from roadmap_underwriter.demo import build_demo_book
    from roadmap_underwriter.underwriter import build_questions

    bets = build_demo_book().bets
    a1, a2 = bets[0].assumptions[0], bets[0].assumptions[1]
    a2.importance = "low"
    raw = [
        {"bet": 1, "assumption": 1, "question": "Only sharpens wording?", "why": "", "would_change": "", "decides": "detail", "options": []},
        {"bet": 1, "assumption": 2, "question": "About a minor assumption?", "why": "", "would_change": "", "decides": "status", "options": []},
        {"bet": 1, "assumption": 1, "question": "Decides it?", "why": "", "would_change": "", "decides": "status", "options": []},
        {"bet": 1, "assumption": 1, "question": "Same assumption again?", "why": "", "would_change": "", "decides": "status", "options": []},
        {"bet": 0, "assumption": 0, "question": "Who is the customer?", "why": "", "would_change": "", "decides": "on_roadmap", "options": []},
    ]
    kept = [q.question for q in build_questions(raw, bets)]
    assert kept == ["Decides it?", "Who is the customer?"]
    # an assumption asked about in an earlier round isn't asked about again
    assert [q.question for q in build_questions(raw, bets, asked={a1.id})] == ["Who is the customer?"]


def test_answers_say_why_a_reassessment_is_due():
    from roadmap_underwriter import edits
    from roadmap_underwriter.demo import build_demo_book

    book = build_demo_book()
    q = book.questions[0]
    edits.add_context(book, "They're committed for Q1.", q.id)
    edits.add_context(book, "Another answer.", q.id)
    assert book.needs_reassessment and book.pending == ["answers"]
    edits.set_stage(book, "scaling")
    assert book.pending == ["answers", "stage"]
