import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from roadmap_underwriter import settings  # noqa: E402
from roadmap_underwriter.web.app import app  # noqa: E402

HEADERS = {"X-Roadmap-Underwriter": "1"}
client = TestClient(app, base_url="http://127.0.0.1:8000", headers=HEADERS)


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("# my notes\nANTHROPIC_API_KEY=sk-ant-old-key-1234567890\nOTHER=keep\n", encoding="utf-8")
    monkeypatch.setenv("ROADMAP_UNDERWRITER_ENV", str(path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-old-key-1234567890")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("ROADMAP_UNDERWRITER_MODEL", raising=False)
    monkeypatch.delenv("ROADMAP_UNDERWRITER_HACKER_NEWS", raising=False)
    return path


def by_key(body):
    return {s["key"]: s for s in body["settings"]}


def test_status_masks_secrets_and_never_returns_them(env):
    body = client.get("/api/settings").json()
    anthropic = by_key(body)["ANTHROPIC_API_KEY"]
    assert anthropic["display"] == "sk-ant…7890" and anthropic["source"] == ".env" and anthropic["looks_right"]
    assert "sk-ant-old-key-1234567890" not in str(body)
    assert by_key(body)["TAVILY_API_KEY"]["set"] is False
    assert [c["id"] for c in body["connectors"]][:2] == ["anthropic", "tavily"]


def test_save_and_remove_keep_other_lines(env):
    res = client.put("/api/settings/TAVILY_API_KEY", json={"value": "  tvly-new-key-abcdefghij  "})
    assert res.status_code == 200 and by_key(res.json())["TAVILY_API_KEY"]["set"]
    client.put("/api/settings/ANTHROPIC_API_KEY", json={"value": "sk-ant-replaced-0987654321"})
    text = env.read_text(encoding="utf-8")
    assert "# my notes" in text and "OTHER=keep" in text and text.count("ANTHROPIC_API_KEY=") == 1
    assert "TAVILY_API_KEY=tvly-new-key-abcdefghij" in text
    assert settings.read_env()["ANTHROPIC_API_KEY"] == "sk-ant-replaced-0987654321"

    assert client.delete("/api/settings/TAVILY_API_KEY").status_code == 200
    assert "TAVILY_API_KEY" not in env.read_text(encoding="utf-8")
    assert client.get("/api/status").json()["web"] is True  # Hacker News is still on, and needs no key
    client.put("/api/settings/ROADMAP_UNDERWRITER_HACKER_NEWS", json={"value": "Off"})
    assert client.get("/api/status").json()["web"] is False
    assert "ROADMAP_UNDERWRITER_HACKER_NEWS=off" in env.read_text(encoding="utf-8")
    assert client.put("/api/settings/ROADMAP_UNDERWRITER_HACKER_NEWS", json={"value": "maybe"}).status_code == 400


@pytest.mark.parametrize("value", ["", "two words", "a\nINJECTED=1", 'quote"d', "x" * 501])
def test_bad_values_are_refused(env, value):
    res = client.put("/api/settings/TAVILY_API_KEY", json={"value": value})
    assert res.status_code == 400
    assert "INJECTED" not in env.read_text(encoding="utf-8")


def test_unknown_settings_are_refused(env):
    assert client.put("/api/settings/PATH", json={"value": "x"}).status_code == 400
    assert client.delete("/api/settings/PATH").status_code == 400


def test_keys_from_the_system_environment_cant_be_removed_here(env, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-from-system-1234567")
    assert by_key(client.get("/api/settings").json())["TAVILY_API_KEY"]["source"] == "environment"
    res = client.delete("/api/settings/TAVILY_API_KEY")
    assert res.status_code == 409 and "system" in res.json()["detail"]


def test_requests_from_other_sites_are_blocked(env):
    other_host = TestClient(app, base_url="http://evil.example", headers=HEADERS)
    assert other_host.get("/api/settings").status_code == 403  # DNS rebinding
    no_header = TestClient(app, base_url="http://127.0.0.1:8000")
    assert no_header.put("/api/settings/TAVILY_API_KEY", json={"value": "tvly-x-1234567890"}).status_code == 403
    assert no_header.get("/api/settings").status_code == 200  # reading needs no header
    cross = client.put("/api/settings/TAVILY_API_KEY", json={"value": "tvly-x-1234567890"},
                       headers={"Origin": "https://evil.example"})
    assert cross.status_code == 403
    assert "TAVILY" not in env.read_text(encoding="utf-8")
