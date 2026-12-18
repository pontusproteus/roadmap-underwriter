"""Model client. Anything with `complete_json` works, so tests use a fake."""

from __future__ import annotations

import os
from typing import Any, Protocol

DEFAULT_MODEL = "claude-sonnet-5-5"


class LLM(Protocol):
    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Return a dict that conforms to `schema`."""


class AnthropicLLM:
    """Claude via the Anthropic API, using a forced tool call for structured output."""

    def __init__(self, model: str | None = None, max_tokens: int = 8000) -> None:
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError("Install the model client: pip install 'roadmap-underwriter[llm]'") from exc
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("Set ANTHROPIC_API_KEY (see .env.example)")
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("ROADMAP_UNDERWRITER_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            tools=[{"name": "submit", "description": "Submit the structured result.", "input_schema": schema}],
            tool_choice={"type": "tool", "name": "submit"},
            messages=[{"role": "user", "content": prompt}],
        )
        for block in response.content:
            if block.type == "tool_use":
                return block.input
        raise RuntimeError("Model returned no structured output")
