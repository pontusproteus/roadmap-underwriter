"""Model client. Anything with `complete_json` works, so tests use a fake."""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

DEFAULT_MODEL = "claude-sonnet-5-5"


class LLM(Protocol):
    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Return a dict that conforms to `schema`."""


def describe_error(exc: Exception) -> str:
    """Turn a model-client error into something a user can act on."""
    if type(exc) is RuntimeError:  # already written for the user
        return str(exc)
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


def strict_schema(schema: Any) -> Any:
    """Prepare a JSON schema for structured outputs.

    Closes every object to extra keys and drops numeric bounds, which
    structured outputs may not accept. Bounds are enforced in code instead.
    """
    if isinstance(schema, dict):
        out = {k: strict_schema(v) for k, v in schema.items() if k not in ("minimum", "maximum")}
        if out.get("type") == "object":
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [strict_schema(v) for v in schema]
    return schema


class AnthropicLLM:
    """Claude via the Anthropic API, using structured outputs (output_config.format)."""

    def __init__(self, model: str | None = None, max_tokens: int = 16000, client: Any = None) -> None:
        if client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise RuntimeError("Install the model client: pip install 'roadmap-underwriter[llm]'") from exc
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise RuntimeError("Set ANTHROPIC_API_KEY (see .env.example)")
            client = anthropic.Anthropic()
        self.client = client
        self.model = model or os.environ.get("ROADMAP_UNDERWRITER_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            # Sent as raw body so it works across SDK versions.
            extra_body={"output_config": {"format": {"type": "json_schema", "schema": strict_schema(schema)}}},
        )
        if response.stop_reason == "max_tokens":
            raise RuntimeError("The model's answer was cut off because it ran too long. Try fewer or shorter documents.")
        if response.stop_reason == "refusal":
            raise RuntimeError("The model declined to process these documents.")
        text = "".join(block.text for block in response.content if block.type == "text")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("The model's answer wasn't valid JSON. Try again.") from exc
