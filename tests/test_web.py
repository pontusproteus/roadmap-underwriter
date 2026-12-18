import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from roadmap_underwriter.demo import build_demo_book  # noqa: E402
from roadmap_underwriter.underwriter import citation_report  # noqa: E402
from roadmap_underwriter.web.app import app  # noqa: E402

client = TestClient(app)


def test_demo_book_is_mostly_verified():
    book = build_demo_book()
    ok, total = citation_report(book)
    assert total - ok == 1  # one deliberately unverifiable quote, to show the check working
    assert [b.horizon.value for b in book.bets] == ["now", "next", "later"]


def test_index_and_demo_api():
    assert "Roadmap Underwriter" in client.get("/").text
    assert client.get("/api/books").json()[0]["id"] == "demo"
    book = client.get("/api/books/demo").json()
    assert book["bets"] and book["signals"]


def test_unknown_and_unsafe_book_ids_404():
    assert client.get("/api/books/nope").status_code == 404
    assert client.get("/api/books/..%2Fsecrets").status_code == 404


def test_underwrite_refuses_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert client.get("/api/status").json() == {"live": False}
    res = client.post("/api/underwrite", data={"project": "x"}, files={"files": ("a.md", b"# A\ntext")})
    assert res.status_code == 400
