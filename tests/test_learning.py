"""What to learn next: riskiest ranking, tests, results as evidence, interview guides, idea intake."""

import json

import pytest

from roadmap_underwriter import learning
from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.idea import idea_markdown
from roadmap_underwriter.underwriter import format_prompt


def _book():
    book = build_demo_book()
    learning.refresh(book)
    return book


def test_ranking_follows_the_rules():
    book = _book()
    rows = learning.riskiest(book)
    assert rows == sorted(rows, key=lambda r: -r.risk)
    for r in rows:
        assert 0 <= r.risk <= 1 and r.reason
    # an untested assumption the bet can't do without outranks a holding one
    a = book.bets[0].assumptions[0]
    a.importance, a.status = "high", "untested"
    top = learning.riskiest(book)[0]
    assert top.assumption_id == a.id and top.risk == pytest.approx(1.0)


def test_record_result_becomes_evidence_and_rescores():
    book = _book()
    bet = book.bets[0]
    a = bet.assumptions[0]
    before = len(a.links)
    e = learning.add_experiment(book, a.id, "Five calls with bookkeepers", method="Conversations", due="2027-01-20")
    assert e["status"] == "planned"
    with pytest.raises(ValueError):
        learning.update_experiment(book, e["id"], status="done")
    learning.record_result(book, e["id"], "Four of five said they would switch this quarter. One didn't care.", "supports", "high")
    sig = next(s for s in book.signals if s.id == f"exp:{e['id']}")
    assert sig.source == "experiment"
    link = a.links[-1]
    assert len(a.links) == before + 1 and link.signal_id == sig.id and link.verified and link.stance.value == "supports"
    # recording again replaces the earlier result rather than adding a second
    learning.record_result(book, e["id"], "On a follow-up, only two would switch.", "contradicts", "medium")
    assert len(a.links) == before + 1 and a.links[-1].stance.value == "contradicts"
    assert book.experiments[0]["status"] == "done" and book.experiments[0]["outcome"] == "contradicts"
    learning.remove_experiment(book, e["id"])
    assert len(a.links) == before and not any(s.id == sig.id for s in book.signals)


def test_bad_inputs_are_refused():
    book = _book()
    a = book.bets[0].assumptions[0]
    with pytest.raises(ValueError):
        learning.add_experiment(book, a.id, "  ")
    with pytest.raises(ValueError):
        learning.add_experiment(book, a.id, "Test", due="next week")
    with pytest.raises(ValueError):
        learning.add_experiment(book, "nope", "Test")
    e = learning.add_experiment(book, a.id, "Test")
    with pytest.raises(ValueError):
        learning.record_result(book, e["id"], "", "supports")
    with pytest.raises(ValueError):
        learning.record_result(book, e["id"], "Something", "maybe")


class Fake:
    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def complete_json(self, system, prompt, schema):
        self.prompts.append(prompt)
        return self.answer(prompt) if callable(self.answer) else self.answer


def test_suggest_tests_only_for_uncovered_risky_assumptions():
    book = _book()
    risky = [r for r in learning.riskiest(book) if r.status != "holding"]
    covered = risky[0].assumption_id
    learning.add_experiment(book, covered, "Already planned")
    llm = Fake(lambda p: {"tests": [
        {"assumption_id": covered, "title": "dup", "method": "", "plan": "", "success": "", "effort": ""},
        {"assumption_id": risky[1].assumption_id, "title": "Fake door", "method": "Landing page", "plan": "Run ads", "success": "3% sign-up", "effort": "two days"},
        {"assumption_id": "made-up", "title": "x", "method": "", "plan": "", "success": "", "effort": ""},
    ]})
    assert learning.suggest_tests(book, llm) == 1
    assert f"- {covered} |" not in llm.prompts[0], "an assumption with a planned test isn't offered again"
    new = book.experiments[-1]
    assert new["status"] == "suggested" and new["title"] == "Fake door" and new["assumption_id"] == risky[1].assumption_id


def test_interview_guide_keeps_only_known_assumptions():
    book = _book()
    aid = learning.riskiest(book)[0].assumption_id
    llm = Fake({"who": "Bookkeepers at small firms", "opening": "Tell me about last month's close.",
                "questions": [{"question": "When did you last chase a late payment?", "assumption_ids": [aid, "nope"], "listen_for": "time spent"}] * 8,
                "avoid": ["Would you use a tool that…"]})
    guide = learning.write_interview_guide(book, llm)
    assert book.interview_guide["who"].startswith("Bookkeepers")
    assert all(q.assumption_ids == [aid] for q in guide.questions)


def test_idea_brief_and_prompt_rule():
    md = idea_markdown("Ledgerly", {"idea": "Chase late invoices for plumbers", "who": "Sole-trader plumbers", "today": "", "believe": "They hate chasing"})
    assert "## The idea" in md and "## Who has the problem" in md and "How they cope today" not in md
    with pytest.raises(ValueError):
        idea_markdown("x", {"idea": " "})
    from roadmap_underwriter.models import Signal

    from datetime import datetime, timezone

    sig = Signal(id="doc:idea-brief.md#1", source="document", title="brief", excerpt=md, observed_at=datetime.now(timezone.utc))
    assert "Propose the first 2 to 4 bets" in format_prompt([sig], idea=True)
    assert "Propose the first 2 to 4 bets" not in format_prompt([sig])


fastapi = pytest.importorskip("fastapi")


def test_api_experiments_and_idea(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    import roadmap_underwriter.llm as llm_module
    import roadmap_underwriter.web.app as web_app

    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    prompts = []

    class Fake:
        def complete_json(self, system, prompt, schema):
            prompts.append(prompt)
            return {"bets": [{"title": "Check plumbers chase invoices", "horizon": "now", "case": "", "inferred": False,
                              "assumptions": [{"statement": "Plumbers lose hours chasing invoices", "type": "demand", "importance": "high",
                                               "confidence": 0.4, "unstated": False, "evidence": []}]}]}

    monkeypatch.setattr(web_app, "live_enabled", lambda: True)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    monkeypatch.setattr(llm_module, "AnthropicLLM", Fake)

    res = client.post("/api/underwrite", data={"project": "Ledgerly", "stage": "exploring",
                                               "idea": json.dumps({"idea": "Chase invoices for plumbers", "who": "Sole traders"})})
    assert res.status_code == 200, res.text
    assert "Propose the first 2 to 4 bets" in prompts[0] and "Chase invoices for plumbers" in prompts[0]
    book_id = res.json()["id"]
    book = client.get(f"/api/books/{book_id}").json()
    assert book["from_idea"] and book["stage"] == "exploring"
    aid = book["risks"][0]["assumption_id"]
    assert book["risks"][0]["importance"] == "high"

    res = client.post(f"/api/books/{book_id}/experiments", json={"assumption_id": aid, "title": "Ten calls"})
    assert res.status_code == 200, res.text
    book = client.get(f"/api/books/{res.json()['id']}").json()
    eid = book["experiments"][0]["id"]
    assert book["risks"][0]["experiment"] == eid
    assert client.patch(f"/api/books/{book_id}/experiments/{eid}", json={"status": "running"}).status_code == 200
    assert client.post(f"/api/books/{book_id}/experiments/{eid}/result", json={"result": "", "outcome": "supports"}).status_code == 400
    res = client.post(f"/api/books/{book_id}/experiments/{eid}/result",
                      json={"result": "Seven of ten spend a day a month chasing.", "outcome": "supports", "trust": "high"})
    assert res.status_code == 200, res.text
    book = client.get(f"/api/books/{book_id}").json()
    assert any(s["id"] == f"exp:{eid}" for s in book["signals"])
    assert client.delete(f"/api/books/{book_id}/experiments/{eid}").status_code == 200
    assert client.get(f"/api/books/{book_id}").json()["experiments"] == []


def test_one_rule_for_what_needs_a_test():
    """A suggested, finished or set-aside test all count as dealt with; the suggester uses the same rule."""
    book = _book()
    for b in book.bets:
        for a in b.assumptions:
            a.status, a.importance = "untested", "high"
    learning.refresh(book)
    need = [r["assumption_id"] for r in book.risks if r["needs_test"]]
    assert need
    e = learning.add_experiment(book, need[0], "Calls")
    learning.update_experiment(book, e["id"], status="dropped")
    learning.refresh(book)
    assert need[0] not in [r["assumption_id"] for r in book.risks if r["needs_test"]], "Not now counts as a decision"
    llm = Fake(lambda p: {"tests": []})
    learning.suggest_tests(book, llm)
    assert f"- {need[0]} |" not in llm.prompts[0]


def test_suggest_checks_for_one_bets_assumptions_only():
    book = _book()
    bet = book.bets[-1]
    a = bet.assumptions[0]
    a.status, a.importance = "untested", "low"  # below the bar, but asked for by name
    learning.refresh(book)
    llm = Fake(lambda p: {"tests": [{"assumption_id": a.id, "title": "Ask three customers", "method": "Calls",
                                       "plan": "", "success": "Two of three say yes", "effort": "a day"}]})
    assert learning.suggest_tests(book, llm, only=[a.id]) == 1
    assert f"- {a.id} |" in llm.prompts[0] and llm.prompts[0].count(" | bet: ") == 1
    assert book.experiments[-1]["success"] == "Two of three say yes"
    assert learning.suggest_tests(book, llm, only=[a.id]) == 0, "not suggested twice"


def test_one_test_can_settle_several_assumptions_and_existing_tests_are_reused():
    book = _book()
    for b in book.bets:
        for a in b.assumptions:
            a.status, a.importance = "untested", "high"
    learning.refresh(book)
    ids = [r["assumption_id"] for r in book.risks if r["needs_test"]][:4]
    old = learning.add_experiment(book, ids[3], "Ten calls", status="suggested")
    learning.refresh(book)
    llm = Fake(lambda p: {"tests": [
        {"reuse": "", "assumption_ids": [ids[0], ids[1]], "title": "Side-by-side on one real decision", "method": "Trial",
         "plan": "", "success": "Two of three prefer it", "effort": "a day"},
        {"reuse": old["id"], "assumption_ids": [ids[2]], "title": "", "method": "", "plan": "", "success": "", "effort": ""},
    ]})
    assert learning.suggest_tests(book, llm) == 1
    assert "Ten calls" in llm.prompts[0], "the model sees the tests already there"
    new = book.experiments[-1]
    assert learning.covers(new) == [ids[0], ids[1]]
    assert ids[2] in learning.covers(next(e for e in book.experiments if e["id"] == old["id"]))
    learning.refresh(book)
    assert not any(r["needs_test"] for r in book.risks if r["assumption_id"] in ids[:3])
    # one result becomes evidence on both assumptions
    learning.update_experiment(book, new["id"], status="planned")
    learning.record_result(book, new["id"], "Two of three preferred the tool.", "supports")
    for aid in ids[:2]:
        _, a = learning._find(book, aid)
        assert any(l.signal_id == f"exp:{new['id']}" for l in a.links)


def test_suggestions_stop_while_too_many_are_waiting():
    book = _book()
    a = book.bets[0].assumptions[0]
    for i in range(learning.WAITING_CAP):
        learning.add_experiment(book, a.id, f"T{i}", status="suggested")
    with pytest.raises(RuntimeError, match="waiting for you"):
        learning.suggest_tests(book, Fake({"tests": []}))
