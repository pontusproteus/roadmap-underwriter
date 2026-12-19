"""Model client. Anything with `complete_json` works, so tests use a fake."""

from __future__ import annotations

import os
from typing import Any, Protocol

DEFAULT_MODEL = "claude-sonnet-5-5"


class LLM(Protocol):
    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Return a dict that conforms to `schema`."""


def describe_error(exc: Exception) -> str:
    """Turn a model-client error into something a user can act on."""
    name = type(exc).__name__
    if "Authentication" in name or "PermissionDenied" in name:
        return "Anthropic rejected the API key. Check ANTHROPIC_API_KEY in .env, then restart the app."
    if "RateLimit" in name:
        return "Anthropic's rate limit was reached. Wait a minute and try again."
    if "Connection" in name or "Timeout" in name:
        return "Couldn't reach Anthropic. Check your internet connection and try again."
    if "NotFound" in name:
        return "The model name wasn't recognised. Set ROADMAP_UNDERWRITER_MODEL in .env to a current Claude model."
    return f"The model call failed: {exc}"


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
