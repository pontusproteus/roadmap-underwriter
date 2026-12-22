import json
import re

import pytest

from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.export import export_page, static_page


def embedded(html):
    match = re.search(r"window\.EMBEDDED_BOOK = (\{.*?\});window\.OPEN_VIEW", html, re.S)
    return json.loads(match.group(1).replace("<\\/", "</"))


def test_private_text_is_left_out_by_default_but_quotes_still_work():
    html = export_page(build_demo_book())
    book = embedded(html)
    sources = {s["id"]: s for s in book["signals"]}
    prd = sources["doc:prd-pay-by-bank.md#1"]["excerpt"]
    assert prd == "Card payments cost our customers 1.5\u20132.9% per transaction."  # only the quoted passage
    assert not any(s["source"] == "document" and "Bank transfers are free" in s["excerpt"] for s in book["signals"])
    assert any(s["source"] == "web" and "Invoicr" in s["excerpt"] for s in book["signals"])  # public pages kept
    assert book["questions"] == [] and "window.EXPORTED = true" in html


def test_full_text_only_when_asked():
    book = embedded(export_page(build_demo_book(), include_sources=True))
    assert any("Bank transfers are free" in s["excerpt"] for s in book["signals"])
    assert book["questions"] == []  # working material never leaves


def test_one_bet_and_card_exports():
    html = export_page(build_demo_book(), "card", "bet-1")
    book = embedded(html)
    assert [b["id"] for b in book["bets"]] == ["bet-1"]
    assert [c["name"] for c in book["competitors"]] == ["Invoicr"]
    assert book["summary"] is None and '"card": "bet-1"' in html
    with pytest.raises(ValueError):
        export_page(build_demo_book(), "bet")
    with pytest.raises(ValueError):
        export_page(build_demo_book(), "bet", "bet-9")


def test_embedded_text_cannot_break_out_of_the_script():
    html = static_page({"EMBEDDED_BOOK": {"project": "</script><script>alert(1)</script>"}})
    assert "</script><script>alert(1)" not in html and "<\\/script>" in html


def test_export_endpoint_downloads_a_file():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from roadmap_underwriter.web.app import app

    client = TestClient(app, base_url="http://127.0.0.1:8000")
    res = client.get("/api/books/demo/export", params={"scope": "bet", "bet": "bet-2"})
    assert res.status_code == 200 and res.headers["content-disposition"] == 'attachment; filename="ledgerly-demo-bet-2.html"'
    assert client.get("/api/books/demo/export", params={"scope": "nonsense"}).status_code == 400
