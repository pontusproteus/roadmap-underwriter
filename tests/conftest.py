import pytest


@pytest.fixture(autouse=True)
def no_claude_code(monkeypatch):
    """Tests never find a real Claude Code on the machine running them; tests that need one fake it."""
    from roadmap_underwriter import llm

    monkeypatch.setattr(llm, "claude_code_path", lambda: None)
