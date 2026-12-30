import pytest

from roadmap_underwriter import llm

REAL_CLAUDE_CODE_PATH = llm.claude_code_path  # for the one test that checks how it's found


@pytest.fixture(autouse=True)
def no_claude_code(monkeypatch):
    """Tests never find a real Claude Code on the machine running them; tests that need one fake it."""
    monkeypatch.setattr(llm, "claude_code_path", lambda: None)
