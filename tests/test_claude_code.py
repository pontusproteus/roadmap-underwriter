"""Claude Code on this computer as the thing that does the reading."""

import json
from types import SimpleNamespace

import pytest

from roadmap_underwriter import llm

SCHEMA = {"type": "object", "properties": {"bets": {"type": "array"}}, "required": ["bets"]}


def fake_run(stdout, record=None, rc=0):
    def run(cmd, **kw):
        if record is not None:
            record.append((cmd, kw))
        return SimpleNamespace(stdout=stdout, stderr="", returncode=rc)
    return run


def test_runs_claude_with_no_tools_on_the_users_own_sign_in(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-app-key")
    calls = []
    out = json.dumps({"type": "result", "is_error": False, "structured_output": {"bets": [1]}})
    got = llm.ClaudeCodeLLM(path="claude", model="m", run=fake_run(out, calls)).complete_json("sys", "the roadmap", SCHEMA)
    assert got == {"bets": [1]}
    cmd, kw = calls[0]
    assert cmd[:2] == ["claude", "-p"] and cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd and "--no-session-persistence" in cmd and cmd[cmd.index("--model") + 1] == "m"
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["additionalProperties"] is False
    assert kw["input"] == "the roadmap"
    assert "ANTHROPIC_API_KEY" not in kw["env"]  # never billed to the app's key


def test_answer_in_the_text_is_accepted():
    out = json.dumps({"is_error": False, "result": '```json\n{"bets": []}\n```'})
    assert llm.ClaudeCodeLLM(path="claude", run=fake_run(out)).complete_json("s", "p", SCHEMA) == {"bets": []}


@pytest.mark.parametrize("result, says", [
    ("Authentication error · not signed in", "isn't signed in"),
    ("You've hit your usage limit", "usage limit"),
    ("Something else broke", "reported an error"),
])
def test_errors_read_plainly(result, says):
    out = json.dumps({"is_error": True, "result": result})
    with pytest.raises(RuntimeError, match=says):
        llm.ClaudeCodeLLM(path="claude", run=fake_run(out)).complete_json("s", "p", SCHEMA)


def test_garbled_output_and_missing_answer():
    with pytest.raises(RuntimeError, match="didn't answer as expected"):
        llm.ClaudeCodeLLM(path="claude", run=fake_run("not json")).complete_json("s", "p", SCHEMA)
    with pytest.raises(RuntimeError, match="without the structured answer"):
        llm.ClaudeCodeLLM(path="claude", run=fake_run(json.dumps({"is_error": False, "result": "hello"}))).complete_json("s", "p", SCHEMA)


def test_status_reads_claude_auth_status(monkeypatch):
    monkeypatch.setattr(llm, "claude_code_path", lambda: "claude")
    signed = fake_run(json.dumps({"loggedIn": True, "authMethod": "claude.ai"}))
    assert llm.claude_code_status(run=signed) == {"found": True, "signed_in": True, "how": "claude.ai"}
    out = fake_run(json.dumps({"loggedIn": False, "authMethod": "none"}), rc=1)
    assert llm.claude_code_status(run=out)["signed_in"] is False
    monkeypatch.setattr(llm, "claude_code_path", lambda: None)
    assert llm.claude_code_status() == {"found": False, "signed_in": False, "how": None}


def test_backend_choice(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ROADMAP_UNDERWRITER_BACKEND", raising=False)
    assert llm.backend() is None
    monkeypatch.setattr(llm, "claude_code_path", lambda: "claude")
    assert llm.backend() == "claude-code"           # automatic: no key, Claude Code found
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    assert llm.backend() == "api"                   # automatic prefers a key
    monkeypatch.setenv("ROADMAP_UNDERWRITER_BACKEND", "claude-code")
    assert llm.backend() == "claude-code" and isinstance(llm.make_llm(), llm.ClaudeCodeLLM)
    monkeypatch.setenv("ROADMAP_UNDERWRITER_BACKEND", "api")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert llm.backend() is None
    with pytest.raises(RuntimeError, match="Nothing is set up"):
        llm.make_llm()


def test_app_assesses_with_claude_code_and_no_key(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import roadmap_underwriter.web.app as web_app
    from roadmap_underwriter.demo import RecordedLLM

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ROADMAP_UNDERWRITER_BACKEND", "claude-code")
    monkeypatch.setattr(llm, "claude_code_path", lambda: "claude")
    used = []

    def fake(*a, **k):
        used.append(True)
        return RecordedLLM({"summary": "x", "sections": []})

    monkeypatch.setattr(llm, "ClaudeCodeLLM", fake)
    monkeypatch.setattr(web_app, "DATA", tmp_path)
    client = TestClient(web_app.app, base_url="http://127.0.0.1:8000", headers={"X-Roadmap-Underwriter": "1"})
    st = client.get("/api/status").json()
    assert st["live"] and st["backend"] == "claude-code"
    client.post("/api/books/demo/summary")
    assert used


def test_finds_claude_where_the_installer_puts_it(monkeypatch, tmp_path):
    import os
    import shutil

    from conftest import REAL_CLAUDE_CODE_PATH as find

    monkeypatch.delenv("ROADMAP_UNDERWRITER_CLAUDE_PATH", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path))
    assert find() is None
    exe = tmp_path / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert find() == str(exe)
