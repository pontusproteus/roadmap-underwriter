import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from roadmap_underwriter.demo import build_demo_book  # noqa: E402
from roadmap_underwriter.underwriter import citation_report  # noqa: E402
from roadmap_underwriter.web.app import app  # noqa: E402

# Behave like the app's own page: local host, plus the header every change carries.
client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})


def test_demo_book_is_mostly_verified():
    book = build_demo_book()
    ok, total = citation_report(book)
    assert total - ok == 1  # one deliberately unverifiable quote, to show the check working
    assert [b.horizon.value for b in book.bets] == ["now", "next", "later"]


def test_index_and_demo_api():
    assert "Roadmap Underwriter" in client.get("/").text
    assert client.get("/api/books").json()[-1] == {"id": "demo", "project": client.get("/api/books/demo").json()["project"], "demo": True}
    book = client.get("/api/books/demo").json()
    assert book["bets"] and book["signals"]


def test_unknown_and_unsafe_book_ids_404():
    assert client.get("/api/books/nope").status_code == 404
    assert client.get("/api/books/..%2Fsecrets").status_code == 404


def test_underwrite_refuses_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    st = client.get("/api/status").json()
    assert (st["live"], st["web"], st["backend"]) == (False, False, None)
    res = client.post("/api/underwrite", data={"project": "x"}, files={"files": ("a.md", b"# A\ntext")})
    assert res.status_code == 400


def _live(monkeypatch, tmp_path, captured):
    import roadmap_underwriter.llm as llm_module
    import roadmap_underwriter.web.app as web_app

    class Fake:
        def complete_json(self, system, prompt, schema):
            captured.append(prompt)
            return {"bets": [{"title": "Pay by bank", "horizon": "now", "case": "", "assumptions": []}]}

    monkeypatch.setattr(web_app, "live_enabled", lambda: True)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    monkeypatch.setattr(llm_module, "AnthropicLLM", Fake)


def test_underwrite_from_written_roadmap(monkeypatch, tmp_path):
    captured = []
    _live(monkeypatch, tmp_path, captured)
    md = "# Acme roadmap\n\nInvoicing for SMBs.\n\n## Now\n\n### Pay by bank\n\nCustomers hate card fees.\n"
    res = client.post("/api/underwrite", data={"project": "Acme", "roadmap": md})
    assert res.status_code == 200, res.text
    assert 'id="doc:roadmap-entered.md#2"' in captured[0] and "card fees" in captured[0]
    book = client.get(f"/api/books/{res.json()['id']}").json()
    assert book["project"] == "Acme" and book["bets"][0]["title"] == "Pay by bank"
    assert client.get("/api/books").json()[0]["project"] == "Acme", "your roadmaps come before the demo"


def test_underwrite_needs_some_input(monkeypatch, tmp_path):
    _live(monkeypatch, tmp_path, [])
    res = client.post("/api/underwrite", data={"project": "Acme", "roadmap": "  "})
    assert res.status_code == 400 and "roadmap item" in res.json()["detail"]


def test_model_errors_are_explained(monkeypatch, tmp_path):
    import roadmap_underwriter.llm as llm_module

    _live(monkeypatch, tmp_path, [])

    class AuthenticationError(Exception):
        pass

    class Broken:
        def complete_json(self, *a):
            raise AuthenticationError("401")

    monkeypatch.setattr(llm_module, "AnthropicLLM", Broken)
    res = client.post("/api/underwrite", data={"project": "Acme", "roadmap": "# A\n\nB"})
    assert res.status_code == 502 and "API key" in res.json()["detail"]


def test_check_needs_a_search_source(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setenv("ROADMAP_UNDERWRITER_HACKER_NEWS", "off")
    res = client.post("/api/books/demo/check")
    assert res.status_code == 400 and "search source" in res.json()["detail"]


def test_checking_the_demo_saves_a_copy(monkeypatch, tmp_path):
    import roadmap_underwriter.connectors.tavily as tavily
    import roadmap_underwriter.web.app as web_app

    _live(monkeypatch, tmp_path, [])
    monkeypatch.setattr(web_app, "web_enabled", lambda: True)

    class NoResults:
        def search(self, query, max_results=4):
            return []

    monkeypatch.setattr(tavily, "TavilyConnector", NoResults)
    res = client.post("/api/books/demo/check")
    assert res.status_code == 200, res.text
    assert res.json()["id"] != "demo" and res.json()["flags"] == 0
    assert (tmp_path / f"{res.json()['id']}.json").exists()


def test_books_saved_on_windows_before_the_utf8_fix_still_open(monkeypatch, tmp_path):
    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    book = build_demo_book(with_web_check=False)
    book.project = "Café — roadmap"
    (tmp_path / "old-book.json").write_bytes(book.model_dump_json().encode("cp1252"))
    assert client.get("/api/books/old-book").json()["project"] == "Café — roadmap"


def test_mapping_competitors_saves_a_copy(monkeypatch, tmp_path):
    import roadmap_underwriter.connectors.tavily as tavily
    import roadmap_underwriter.web.app as web_app

    _live(monkeypatch, tmp_path, [])
    monkeypatch.setattr(web_app, "web_enabled", lambda: True)

    class NoResults:
        def search(self, query, max_results=4):
            return []

    monkeypatch.setattr(tavily, "TavilyConnector", NoResults)
    res = client.post("/api/books/demo/competitors")
    assert res.status_code == 200, res.text
    saved = client.get(f"/api/books/{res.json()['id']}").json()
    assert saved["competitors"] == [] and saved["competitors_mapped"]


def test_older_books_are_rescored_when_opened(monkeypatch, tmp_path):
    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    book = build_demo_book(with_web_check=False)
    for a in book.bets[2].assumptions:
        a.links = [l for l in a.links if l.stance.value == "neutral"]
    book.bets[2].risk_rating = "E"  # as saved before the NR rule existed
    (tmp_path / "old.json").write_text(book.model_dump_json(), encoding="utf-8")
    assert client.get("/api/books/old").json()["bets"][2]["risk_rating"] == "NR"


def test_a_second_job_on_the_same_book_is_refused(monkeypatch, tmp_path):
    import roadmap_underwriter.web.app as web_app

    _live(monkeypatch, tmp_path, [])
    monkeypatch.setattr(web_app, "web_enabled", lambda: True)
    web_app._running.add("demo")
    try:
        for path in ("/api/books/demo/check", "/api/books/demo/competitors", "/api/books/demo/summary"):
            res = client.post(path)
            assert res.status_code == 409 and "already running" in res.json()["detail"]
    finally:
        web_app._running.discard("demo")
    assert "demo" not in web_app._running


def test_samples_are_listed_and_readable():
    samples = client.get("/api/samples").json()
    assert {x["id"] for x in samples} == {"fieldnote", "pebble", "routewise"}
    for x in samples:
        text = client.get(f"/api/samples/{x['id']}").json()["text"]
        assert text.startswith("# ") and "## Now" in text and "## Later" in text
    assert client.get("/api/samples/nope").status_code == 404


def test_assessing_a_sample_uses_the_normal_path(monkeypatch, tmp_path):
    captured = []
    _live(monkeypatch, tmp_path, captured)
    text = client.get("/api/samples/routewise").json()["text"]
    res = client.post("/api/underwrite", data={"project": "Routewise (sample)", "roadmap": text})
    assert res.status_code == 200 and "Live re-routing" in captured[0]


def test_delete_moves_a_roadmap_aside(tmp_path, monkeypatch):
    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    copy = client.patch("/api/books/demo/stage", json={"stage": "exploring"}).json()["id"]
    assert client.delete("/api/books/demo").status_code == 400
    res = client.delete(f"/api/books/{copy}")
    assert res.status_code == 200, res.text
    assert client.get(f"/api/books/{copy}").status_code == 404
    assert [p.name.startswith(copy) for p in (tmp_path / "deleted").iterdir()] == [True], "kept for recovery"
    assert [b["id"] for b in client.get("/api/books").json()] == ["demo"]
    assert client.delete("/api/books/no-such-book").status_code == 404
