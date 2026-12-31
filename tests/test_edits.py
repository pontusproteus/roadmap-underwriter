from datetime import datetime, timezone

import pytest

from roadmap_underwriter import edits
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.notes import add_note
from roadmap_underwriter.reassess import reassess

NOW = datetime(2027, 1, 5, tzinfo=timezone.utc)


def demo():
    return build_demo_book()


# --- direct edits ------------------------------------------------------------------------


def test_edit_and_remove_bets():
    book = demo()
    edits.edit_bet(book, "bet-3", title="Euro invoicing", horizon="next")
    bet = book.bets[2]
    assert (bet.title, bet.horizon.value, bet.edited) == ("Euro invoicing", "next", True)
    edits.remove_bet(book, "bet-1")
    assert [b.id for b in book.bets] == ["bet-2", "bet-3"]
    assert all(o.bet_id != "bet-1" for c in book.competitors for o in c.overlaps)
    assert all(p.bet_id != "bet-1" for p in book.positioning) and all(f.bet_id != "bet-1" for f in book.flags)
    with pytest.raises(ValueError, match="now, next or later"):
        edits.edit_bet(book, "bet-2", horizon="soon")


def test_edit_add_and_remove_assumptions():
    book = demo()
    edits.edit_assumption(book, "bet-2-a2", statement="Unstated: users will send drafts after editing them", type="strategic")
    a = book.bets[1].assumptions[1]
    assert (a.statement, a.type.value, a.edited) == ("Users will send drafts after editing them", "strategic", True)

    new = edits.add_assumption(book, "bet-2", "Accounting integrations expose overdue invoices", "effort")
    assert new.id == "bet-2-a4" and new.edited and new.status == "untested"
    edits.remove_assumption(book, "bet-2-a4")
    assert [x.id for x in book.bets[1].assumptions] == ["bet-2-a1", "bet-2-a2", "bet-2-a3"]
    with pytest.raises(ValueError, match="isn't on this roadmap"):
        edits.remove_assumption(book, "bet-2-a4")


# --- context -----------------------------------------------------------------------------


def test_answers_and_context_become_sources_and_flag_reassessment():
    book = demo()
    q = book.questions[0]
    first = edits.add_context(book, "Committed: the board approved it in November.", q.id)
    assert q.answer_id == first.id and book.needs_reassessment
    second = edits.add_context(book, "Committed, approved in November.", q.id)  # answering again replaces it
    ids = {s.id for s in book.signals}
    assert second.id in ids and first.id not in ids and q.answer_id == second.id

    general = edits.add_context(book, "Our customers are UK sole traders, not agencies.")
    assert general.title == "Your context" and general.source == "clarification"
    edits.remove_context(book, general.id)
    assert general.id not in {s.id for s in book.signals}
    edits.remove_context(book, second.id)
    assert q.answer_id is None


# --- documents ---------------------------------------------------------------------------


def test_editing_a_document_rechecks_quotes():
    book = demo()
    roadmap = next(d for d in edits.documents(book) if d["name"] == "roadmap.md")
    assert "## Open-banking payment links on invoices" in roadmap["text"]

    text = roadmap["text"].replace("41% of respondents", "a third of respondents")
    text = "## Context\n\nAdded a section at the top, so section numbers shift.\n\n" + text
    lost = edits.edit_document(book, "roadmap.md", text)

    links = {l.quote: l for b in book.bets for a in b.assumptions for l in a.links}
    survey = links["41% of respondents said they would prefer to be paid by bank transfer"]
    assert not survey.verified and lost >= 1          # the quoted words are gone
    moved = links["Late payment is the problem customers raise most often in support tickets."]
    assert moved.verified and moved.signal_id == "doc:roadmap.md#4"  # followed the text to its new section
    assert book.needs_reassessment


# --- re-assessment -----------------------------------------------------------------------


def revised(**changes):
    """A model response revising the demo: keeps bet-1 and bet-2, drops bet-3, adds a bet."""
    base = {
        "bets": [
            {"id": "bet-1", "title": "Pay by bank (revised)", "horizon": "next", "inferred": False, "case": "c",
             "assumptions": [
                 {"id": "bet-1-a1", "statement": "Owners prefer bank transfer", "type": "demand", "confidence": 0.8, "unstated": False,
                  "evidence": [{"signal_id": "doc:roadmap.md#2", "quote": "41% of respondents said they would prefer to be paid by bank transfer",
                                "stance": "supports", "rationale": "survey"}]},
                 {"id": "bet-1-a4", "statement": "No competitor launches first", "type": "competitive", "confidence": 0.4, "unstated": True, "evidence": []},
             ]},
            {"id": "bet-2", "title": "Model's title", "horizon": "now", "inferred": False, "case": "c",
             "assumptions": [{"id": "bet-2-a1", "statement": "Late payment is the top pain", "type": "demand", "confidence": 0.8, "unstated": False, "evidence": []}]},
            {"id": "", "title": "Reconciliation", "horizon": "later", "inferred": True, "case": "c",
             "assumptions": [{"id": "", "statement": "New one", "type": "demand", "confidence": 0.3, "unstated": False, "evidence": []}]},
        ],
        "questions": [{"bet": 3, "question": "Is reconciliation in scope?", "why": "Guessed from the PRD."}],
    }
    return base | changes


def test_reassess_keeps_ids_evidence_and_your_edits():
    book = demo()
    note = add_note(book, "bet-1-a1", "Two customers asked for it.", "Calls", "supports", "medium")
    edits.edit_bet(book, "bet-2", title="Chasers (my name)", horizon="next")
    mine = edits.add_assumption(book, "bet-2", "Users trust drafts they can edit", "demand")
    answered = book.questions[0]
    edits.add_context(book, "UK sole traders.", answered.id)

    reassess(book, RecordedLLM(revised()), now=NOW)

    assert [b.id for b in book.bets] == ["bet-1", "bet-2", "bet-4"]  # bet-3 dropped; the new bet doesn't reuse its id
    bet1, bet2, new = book.bets
    assert bet1.title == "Pay by bank (revised)" and bet1.horizon.value == "next"
    a1 = bet1.assumptions[0]
    assert note.id in {l.signal_id for l in a1.links}, "your note carried over"
    a4 = bet1.assumptions[1]
    assert any(l.signal_id.startswith("web:") for l in a4.links), "web evidence carried over"

    assert (bet2.title, bet2.horizon.value, bet2.edited) == ("Chasers (my name)", "next", True)
    assert mine.id in {a.id for a in bet2.assumptions}, "your own assumption survives even if the model left it out"

    assert new.inferred and new.assumptions[0].id == "bet-4-a1"
    assert all(o.bet_id in {"bet-1", "bet-2", "bet-4"} for c in book.competitors for o in c.overlaps)
    assert answered in book.questions and book.questions[-1].bet_id == "bet-4"
    assert book.assessed_at == NOW and not book.needs_reassessment


def test_reassess_keeps_an_edited_assumptions_wording():
    book = demo()
    edits.edit_assumption(book, "bet-1-a1", statement="Owners hate card fees")
    reassess(book, RecordedLLM(revised()), now=NOW)
    a1 = book.bets[0].assumptions[0]
    assert (a1.statement, a1.edited) == ("Owners hate card fees", True)


def test_editing_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app
    from roadmap_underwriter.web.app import app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})

    res = client.patch("/api/books/demo/bets/bet-3", json={"horizon": "next"})
    assert res.status_code == 200
    book_id = res.json()["id"]
    assert book_id != "demo"
    added = client.post(f"/api/books/{book_id}/bets/bet-3/assumptions", json={"statement": "Rates can be locked", "type": "effort"}).json()
    assert added["assumption_id"] == "bet-3-a3"
    assert client.patch(f"/api/books/{book_id}/assumptions/bet-3-a3", json={"type": "strategic"}).status_code == 200
    q = client.get(f"/api/books/{book_id}").json()["questions"][0]
    ctx = client.post(f"/api/books/{book_id}/context", json={"text": "Committed for Q1.", "question_id": q["id"]}).json()
    book = client.get(f"/api/books/{book_id}").json()
    assert book["needs_reassessment"] and book["questions"][0]["answer_id"] == ctx["context_id"]
    docs = client.get(f"/api/books/{book_id}/documents").json()
    assert {d["name"] for d in docs} == {"roadmap.md", "prd-pay-by-bank.md"}
    prd = next(d for d in docs if d["name"] == "prd-pay-by-bank.md")
    assert client.put(f"/api/books/{book_id}/documents/prd-pay-by-bank.md", json={"text": prd["text"]}).json()["quotes_lost"] == 0
    assert client.delete(f"/api/books/{book_id}/bets/bet-3").status_code == 200
    assert [b["id"] for b in client.get(f"/api/books/{book_id}").json()["bets"]] == ["bet-1", "bet-2"]
    assert client.patch(f"/api/books/{book_id}/bets/bet-9", json={"title": "x"}).status_code == 400

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert client.post(f"/api/books/{book_id}/reassess").status_code == 400


def test_reassess_keeps_bet_ids_even_when_the_model_loses_them():
    """Seen in real use: the model returned new bet ids but kept assumption ids,
    which detached competitor links, positioning and flags."""
    book = demo()
    overlaps_before = sum(len(c.overlaps) for c in book.competitors)
    response = revised()
    response["bets"][0]["id"] = ""            # lost, but its assumptions are bet-1's
    response["bets"][1]["id"] = "bet-77"      # unknown, but its assumption is bet-2's
    response["bets"].append({"id": "", "title": "Multi-currency invoicing", "horizon": "later", "inferred": False,
                             "case": "c", "assumptions": []})  # matched by title
    reassess(book, RecordedLLM(response), now=NOW)

    assert [b.id for b in book.bets] == ["bet-1", "bet-2", "bet-4", "bet-3"]
    assert sum(len(c.overlaps) for c in book.competitors) == overlaps_before
    assert {p.bet_id for p in book.positioning} == {"bet-1", "bet-2", "bet-3"}
    assert any(f.bet_id == "bet-1" for f in book.flags)


def test_add_a_bet_yourself():
    book = build_demo_book(with_web_check=False)
    bet = edits.add_bet(book, "Pay-by-bank refunds", "later", "Two customers asked for it.")
    assert bet in book.bets and bet.added and bet.risk_rating == "NR" and bet.why == "Two customers asked for it."
    assert book.needs_reassessment and "bets" in book.pending
    from roadmap_underwriter.reassess import _current
    assert "Two customers asked for it." in _current(book)  # the reason reaches the next assessment
    with pytest.raises(ValueError, match="already a bet"):
        edits.add_bet(book, "pay-by-bank refunds", "now")
    with pytest.raises(ValueError, match="now, next or later"):
        edits.add_bet(book, "Something", "soon")


def test_reassessing_keeps_a_bet_you_added():
    book = build_demo_book(with_web_check=False)
    bet = edits.add_bet(book, "Pay-by-bank refunds", "later")
    raw = {"bets": [{"id": b.id, "title": b.title, "horizon": b.horizon.value, "case": "",
                     "assumptions": []} for b in book.bets if b.id != bet.id], "questions": []}
    reassess(book, RecordedLLM(raw))
    kept = next(b for b in book.bets if b.id == bet.id)
    assert kept.title == "Pay-by-bank refunds" and kept.added


def test_edit_a_bets_reason_and_tickets():
    book = build_demo_book(with_web_check=False)
    edits.edit_bet(book, "bet-1", why="Card fees are the top complaint.", tickets="kan-12, #34")
    bet = book.bets[0]
    assert bet.why == "Card fees are the top complaint." and bet.tickets == ["KAN-12", "#34"]
    assert book.needs_reassessment
    with pytest.raises(ValueError, match="KAN-12"):
        edits.edit_bet(book, "bet-1", tickets="not a ticket")
    raw = {"bets": [{"id": b.id, "title": b.title, "horizon": b.horizon.value, "case": "", "assumptions": []}
                    for b in book.bets], "questions": []}
    reassess(book, RecordedLLM(raw))
    assert book.bets[0].why == "Card fees are the top complaint."  # kept as written
