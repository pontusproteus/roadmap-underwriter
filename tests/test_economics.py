import pytest

from roadmap_underwriter import economics
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.models import Economics
from roadmap_underwriter.summary import digest


def priced(book, numbers):
    for bet, (value, weeks, delay) in zip(book.bets, numbers):
        bet.economics = Economics(value_per_year=value, cost_weeks=weeks, delay_per_month=delay, set_by="you")


def test_rules_turn_value_and_confidence_into_suggestions():
    book = build_demo_book()
    rows = {r.bet_id: r for r in economics.portfolio(book)}
    assert rows["bet-2"].suggestion == "back"      # B, worth the most
    assert rows["bet-1"].suggestion == "test"      # high value, 32% confidence
    assert rows["bet-3"].suggestion == "stop"      # low value, weak evidence
    assert [r.bet_id for r in economics.portfolio(book)] == ["bet-2", "bet-1", "bet-3"]
    assert rows["bet-2"].expected_value == round(240000 * rows["bet-2"].confidence)
    assert rows["bet-1"].urgency == 2000           # 20k a month over 10 weeks


def test_missing_numbers_and_unrated_bets():
    book = build_demo_book(with_web_check=False)
    assert {r.suggestion for r in economics.portfolio(book)} == {"numbers"}
    priced(book, [(100, 2, 0), (500, 4, 50), (50, 1, 0)])
    book.bets[1].risk_rating = "NR"
    row = next(r for r in economics.portfolio(book) if r.bet_id == book.bets[1].id)
    assert row.suggestion == "test" and row.confidence is None and "nothing tests it yet" in row.reason


def test_well_supported_but_contradicted_low_value_is_not_cheap_win():
    book = build_demo_book()
    bet = book.bets[2]
    bet.risk_rating, bet.confidence = "B", 0.7
    rows = {r.bet_id: r for r in economics.portfolio(book)}
    contradicted = any(a.status == "contradicted" for a in bet.assumptions)
    assert rows[bet.id].suggestion == ("stop" if contradicted else "cheap")


def test_estimates_never_overwrite_your_numbers_and_drop_bad_refs():
    book = build_demo_book(with_web_check=False)
    economics.set_economics(book, "bet-1", "150000", "8", "", "From our finance model")
    raw = {"estimates": [
        {"bet_id": "bet-1", "value_per_year": 1, "cost_weeks": 1, "delay_per_month": 1, "basis": "x"},
        {"bet_id": "bet-2", "value_per_year": 90000, "cost_weeks": 5, "delay_per_month": 3000,
         "basis": "Late payment hurts [bet-2] and [web:invented]."},
        {"bet_id": "bet-3", "value_per_year": -5, "cost_weeks": 3, "delay_per_month": 0, "basis": "negative"},
    ]}
    llm = RecordedLLM(raw)
    assert economics.estimate_economics(book, llm) == 1
    assert "bet-1" not in llm.prompts[0].rsplit("Bets: ", 1)[1], "your numbers aren't sent for re-estimating"
    e1, e2 = book.bets[0].economics, book.bets[1].economics
    assert (e1.value_per_year, e1.set_by, e1.delay_per_month) == (150000, "you", None)
    assert e2.set_by == "model" and "[bet-2]" in e2.basis and "web:invented" not in e2.basis
    assert book.bets[2].economics is None, "a negative estimate is ignored"


def test_set_economics_validates_and_clears():
    book = build_demo_book(with_web_check=False)
    with pytest.raises(ValueError, match="number"):
        economics.set_economics(book, "bet-1", "lots", "1", None)
    with pytest.raises(ValueError):
        economics.set_economics(book, "bet-99", "1", "1", None)
    economics.set_economics(book, "bet-1", "10", "2", "1", "")
    economics.set_economics(book, "bet-1", "", "", "", "")
    assert book.bets[0].economics is None


def test_economics_survive_reassessment_and_reach_the_summary():
    from roadmap_underwriter.reassess import reassess

    book = build_demo_book()
    assert "Value and cost (rough" in digest(book) and "suggestion: back it" in digest(book)
    kept = book.bets[1].economics
    revised = {"bets": [{"id": b.id, "title": b.title, "horizon": b.horizon.value, "inferred": False, "case": b.case,
                         "assumptions": []} for b in book.bets], "questions": []}
    reassess(book, RecordedLLM(revised))
    assert book.bets[1].economics == kept


def test_economics_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    demo = client.get("/api/books/demo").json()
    assert [r["label"] for r in demo["portfolio"]] == ["Back it", "Test first", "Consider stopping"]
    res = client.patch("/api/books/demo/bets/bet-3/economics", json={"value_per_year": 400000, "cost_weeks": 4, "delay_per_month": 1000})
    assert res.status_code == 200, res.text
    copy = client.get(f"/api/books/{res.json()['id']}").json()
    row = next(r for r in copy["portfolio"] if r["bet_id"] == "bet-3")
    assert row["set_by"] == "you" and row["value_per_year"] == 400000
    assert client.patch(f"/api/books/{res.json()['id']}/currency", json={"currency": "dollars!"}).status_code == 400
    usd = client.patch(f"/api/books/{res.json()['id']}/currency", json={"currency": "$"}).json()["id"]
    assert client.get(f"/api/books/{usd}").json()["currency"] == "$"
