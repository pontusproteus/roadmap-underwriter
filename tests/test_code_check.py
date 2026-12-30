import httpx
import pytest

from roadmap_underwriter import code_check
from roadmap_underwriter.connectors import github as gh
from roadmap_underwriter.demo import RecordedLLM, build_demo_book


class FakeRepo:
    repo = "acme/ledgerly"

    def __init__(self):
        self.files = {
            "src/payments/open_banking.py": "def create_payment_link(invoice):\n    # TODO: pay by bank not wired to a provider yet\n    raise NotImplementedError\n",
            "src/payments/cards.py": "def charge_card(invoice):\n    return stripe.charge(invoice.total)\n",
            "src/chasers/draft.py": "def draft_chaser(invoice, tone):\n    return llm.write(invoice, tone)\n",
            "tests/test_chasers.py": "def test_draft():\n    assert draft_chaser(x, 'polite')\n",
            "README.md": "# Ledgerly\n",
        }
        self.read_paths = []

    def tree(self):
        return [{"path": p, "size": len(t)} for p, t in self.files.items()]

    def search(self, term, limit=3):
        return [p for p in self.files if term.lower() in self.files[p].lower()][:limit]

    def read(self, path):
        self.read_paths.append(path)
        return self.files[path]

    def url(self, path):
        return f"https://github.com/acme/ledgerly/blob/main/{path}"


def plan_and_assessment(book):
    trust = book.bets[0].assumptions[0].id
    chasers = book.bets[1].assumptions[0].id
    plan = {"checks": [
        {"assumption_id": trust, "why": "Shows whether pay by bank exists yet.",
         "paths": ["src/payments/open_banking.py", "src/made_up.py"], "search_terms": ["charge_card"]},
        {"assumption_id": chasers, "why": "Shows how far drafting is built.", "paths": ["src/chasers/draft.py"], "search_terms": []},
        {"assumption_id": "nope", "why": "x", "paths": ["README.md"], "search_terms": []},
    ]}
    assessment = {"links": [
        {"assumption_id": trust, "signal_id": "code:src/payments/open_banking.py",
         "quote": "# TODO: pay by bank not wired to a provider yet", "stance": "contradicts", "strength": "direct",
         "rationale": "Pay by bank isn't built yet."},
        {"assumption_id": trust, "signal_id": "code:src/chasers/draft.py",  # not read for this assumption
         "quote": "def draft_chaser(invoice, tone):", "stance": "supports", "strength": "direct", "rationale": "x"},
        {"assumption_id": chasers, "signal_id": "code:src/chasers/draft.py",
         "quote": "return llm.write(invoice, tone)", "stance": "supports", "strength": "direct",
         "rationale": "Drafting already calls the model."},
        {"assumption_id": chasers, "signal_id": "code:src/chasers/draft.py",
         "quote": "words that are not in the file", "stance": "supports", "strength": "direct", "rationale": "x"},
    ]}
    return trust, chasers, plan, assessment


def test_check_code_reads_only_chosen_files_and_quotes_them():
    book = build_demo_book(with_web_check=False)
    trust, chasers, plan, assessment = plan_and_assessment(book)
    repo = FakeRepo()
    llm = RecordedLLM(plan, assessment)
    code_check.check_code(book, llm, repo)

    assert "src/made_up.py" not in repo.read_paths, "only files that exist"
    assert set(repo.read_paths) == {"src/payments/open_banking.py", "src/payments/cards.py", "src/chasers/draft.py"}
    assert "README.md" not in repo.read_paths, "nothing for unknown assumptions"
    assert "Files in the repository acme/ledgerly" in llm.prompts[0] and "can't show that" not in llm.prompts[0]
    reads = {r["assumption_id"]: r for r in book.code_reads}
    assert reads[trust]["paths"] == ["src/payments/open_banking.py", "src/payments/cards.py"]

    trust_a = book.bets[0].assumptions[0]
    code_links = [l for l in trust_a.links if l.signal_id.startswith("code:")]
    assert [(l.signal_id, l.verified, l.stance.value) for l in code_links] == [
        ("code:src/payments/open_banking.py", True, "contradicts")], "a file not read for it is ignored"
    chaser_links = [l for l in book.bets[1].assumptions[0].links if l.signal_id.startswith("code:")]
    assert [l.verified for l in chaser_links] == [True, False]
    cited = {s.id for s in book.signals if s.source == "code"}
    assert cited == {"code:src/payments/open_banking.py", "code:src/chasers/draft.py"}, "uncited files aren't kept"
    assert book.code_checked is not None


def test_checking_again_replaces_earlier_code_evidence():
    book = build_demo_book(with_web_check=False)
    trust, chasers, plan, assessment = plan_and_assessment(book)
    code_check.check_code(book, RecordedLLM(plan, assessment), FakeRepo())
    later = {"links": [{"assumption_id": trust, "signal_id": "code:src/payments/open_banking.py",
                        "quote": "raise NotImplementedError", "stance": "contradicts", "strength": "direct", "rationale": "r"}]}
    code_check.check_code(book, RecordedLLM(plan, later), FakeRepo())
    quotes = [l.quote for l in book.bets[0].assumptions[0].links if l.signal_id.startswith("code:")]
    assert quotes == ["raise NotImplementedError"]
    assert not [l for l in book.bets[1].assumptions[0].links if l.signal_id.startswith("code:")], "re-judged, nothing kept"


def test_file_limits(monkeypatch):
    book = build_demo_book(with_web_check=False)
    repo = FakeRepo()
    repo.files = {f"src/f{i}.py": f"x = {i}\n" for i in range(40)}
    ids = [a.id for b in book.bets for a in b.assumptions]
    plan = {"checks": [{"assumption_id": a, "why": "w", "paths": [f"src/f{i}.py" for i in range(k * 6, k * 6 + 6)], "search_terms": []}
                       for k, a in enumerate(ids)]}
    code_check.check_code(book, RecordedLLM(plan, {"links": []}), repo)
    assert all(len(r["paths"]) <= code_check.MAX_PER_ASSUMPTION for r in book.code_reads)
    assert len(set(repo.read_paths)) <= code_check.MAX_FILES


def test_repo_code_falls_back_to_paths_without_a_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def handler(req):
        if req.url.path == "/repos/acme/app":
            return httpx.Response(200, json={"default_branch": "main"})
        if req.url.path.endswith("/git/trees/main"):
            return httpx.Response(200, json={"tree": [
                {"type": "blob", "path": "src/routing/engine.py"}, {"type": "blob", "path": "src/billing.py"},
                {"type": "blob", "path": "package-lock.json"}, {"type": "blob", "path": "assets/logo.png"},
                {"type": "blob", "path": ".env"}, {"type": "blob", "path": "config/.env.production"},
                {"type": "blob", "path": "deploy/server.pem"}, {"type": "blob", "path": "config/secrets.yml"}]})
        if "/contents/" in req.url.path:
            return httpx.Response(200, text="y" * 20_000)
        raise AssertionError(req.url)

    code = gh.RepoCode("acme/app", gh.GitHubConnector(httpx.Client(transport=httpx.MockTransport(handler))))
    assert [b["path"] for b in code.tree()] == ["src/routing/engine.py", "src/billing.py"]
    assert code.search("routing engine") == ["src/routing/engine.py"]
    assert len(code.read("src/billing.py")) < gh.CODE_FILE_MAX + 50


def test_code_api(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app

    monkeypatch.setattr(web_app, "DATA", tmp_path)
    monkeypatch.setattr(web_app, "live_enabled", lambda: True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    assert client.post("/api/books/demo/code").status_code == 400, "off until turned on"
    res = client.patch("/api/books/demo/code-repo", json={"repo": "https://github.com/acme/ledgerly"})
    assert res.status_code == 200, res.text
    copy = res.json()["id"]
    assert client.get(f"/api/books/{copy}").json()["code_repo"] == "acme/ledgerly"
    assert client.patch(f"/api/books/{copy}/code-repo", json={"repo": "not a repo"}).status_code == 400
    off = client.patch(f"/api/books/{copy}/code-repo", json={"repo": ""}).json()["id"]
    assert client.get(f"/api/books/{off}").json()["code_repo"] == ""
