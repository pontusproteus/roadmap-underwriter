import pytest

from roadmap_underwriter import customer
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.reassess import reassess

CALL = ("Interview with Sam, bookkeeper\n\n## Paying suppliers\n\n"
        "I pay suppliers by bank transfer already, the card fees are killing my margins.\n\n"
        "## Chasing\nHonestly I forget to chase until the end of the month.")


def files():
    return [("sam-interview.md", customer.sections_from("sam-interview.md", CALL)),
            ("tickets.csv", customer.sections_from("tickets.csv", b"id,subject,body\n1,Fees,Why are card fees so high?\n2,,\n"))]


def test_sections_from_csv_rows_and_markdown():
    rows = customer.sections_from("t.csv", "id,body\n1,hello\n2,\n3,there\n")
    assert [h for h, _ in rows] == ["row 1", "row 3"] and "body: hello" in rows[0][1]
    md = customer.sections_from("call.md", CALL)
    assert any("card fees are killing my margins" in b for _, b in md)


def suggest(book):
    a = book.bets[0].assumptions[0].id
    return a, {"links": [
        {"assumption_id": a, "signal_id": "cust:sam-interview#2", "quote": "the card fees are killing my margins",
         "stance": "supports", "strength": "direct", "rationale": "A customer says fees hurt."},
        {"assumption_id": a, "signal_id": "cust:sam-interview#2", "quote": "words Sam never said",
         "stance": "supports", "strength": "direct", "rationale": "x"},
        {"assumption_id": "nope", "signal_id": "cust:sam-interview#2", "quote": "card fees", "stance": "supports",
         "strength": "direct", "rationale": "x"},
    ]}


def test_suggestions_wait_for_review_and_unverified_quotes_are_dropped():
    book = build_demo_book(with_web_check=False)
    a, raw = suggest(book)
    before = list(book.bets[0].assumptions[0].links)
    counts = customer.add_customer_evidence(book, files(), "interview", "medium", RecordedLLM(raw))
    assert counts["suggestions"] == 1 and counts["dropped"] == 1
    assert book.bets[0].assumptions[0].links == before, "nothing counts before review"
    assert [s.id for s in book.signals if s.source == "customer"] == ["cust:sam-interview#2"], "uncited sections aren't kept"
    assert book.pending_evidence[0]["trust"] == "medium"


def test_accepting_and_rejecting():
    book = build_demo_book(with_web_check=False)
    a, raw = suggest(book)
    customer.add_customer_evidence(book, files(), "interview", "high", RecordedLLM(raw))
    sid = book.pending_evidence[0]["id"]
    result = customer.review(book, accept=[sid], reject=[])
    assert result == {"accepted": 1, "rejected": 0, "waiting": 0}
    link = book.bets[0].assumptions[0].links[-1]
    assert (link.signal_id, link.trust, link.verified) == ("cust:sam-interview#2", "high", True)

    again = {"links": [dict(raw["links"][0], signal_id="cust:sam-interview-2#2")]}  # same file name gets a new id
    customer.add_customer_evidence(book, files(), "interview", "low", RecordedLLM(again))
    sid = book.pending_evidence[0]["id"]
    customer.review(book, accept=[], reject=[sid])
    assert not book.pending_evidence
    assert sum(1 for s in book.signals if s.source == "customer") == 1, "the accepted section stays, nothing else"


def test_customer_evidence_survives_reassessment():
    book = build_demo_book(with_web_check=False)
    a, raw = suggest(book)
    customer.add_customer_evidence(book, files(), "interview", "high", RecordedLLM(raw))
    customer.review(book, accept=[book.pending_evidence[0]["id"]], reject=[])
    first = book.bets[0]
    revised = {"bets": [{"id": b.id, "title": b.title, "horizon": b.horizon.value, "inferred": False, "case": b.case,
                         "assumptions": [{"id": x.id, "statement": x.statement, "type": x.type.value, "confidence": 0.5,
                                          "unstated": False, "evidence": []} for x in b.assumptions]}
                        for b in book.bets], "questions": []}
    reassess(book, RecordedLLM(revised))
    assert any(l.signal_id == "cust:sam-interview#2" for l in book.bets[0].assumptions[0].links) and first.id == book.bets[0].id


def test_bad_input():
    book = build_demo_book(with_web_check=False)
    with pytest.raises(ValueError):
        customer.add_customer_evidence(book, files(), "gossip", "medium", RecordedLLM({}))
    with pytest.raises(ValueError):
        customer.add_customer_evidence(book, files(), "interview", "total", RecordedLLM({}))
    with pytest.raises(ValueError, match="No readable text"):
        customer.add_customer_evidence(book, [("empty.md", [])], "interview", "medium", RecordedLLM({}))


def test_customer_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.llm as llm_module
    import roadmap_underwriter.web.app as web_app

    book = build_demo_book()
    a, raw = suggest(book)
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    monkeypatch.setattr(web_app, "live_enabled", lambda: True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(llm_module, "AnthropicLLM", lambda: RecordedLLM(raw))
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    res = client.post("/api/books/demo/customer-evidence", data={"kind": "interview", "trust": "medium"},
                      files=[("files", ("sam-interview.md", CALL.encode(), "text/markdown"))])
    assert res.status_code == 200, res.text
    copy = res.json()["id"]
    pending = client.get(f"/api/books/{copy}").json()["pending_evidence"]
    assert len(pending) == 1
    done = client.post(f"/api/books/{copy}/customer-evidence/review", json={"accept": [pending[0]["id"]]}).json()
    assert done["accepted"] == 1
    bad = client.post("/api/books/demo/customer-evidence", data={"kind": "interview", "trust": "medium"},
                      files=[("files", ("x.docx", b"x", "application/octet-stream"))])
    assert bad.status_code == 400
