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
        return "Anthropic rejected the API key. Check it in Settings."
    if "RateLimit" in name:
        return "Anthropic's rate limit was reached. Wait a minute and try again."
    if "Connection" in name or "Timeout" in name:
        return "Couldn't reach Anthropic. Check your internet connection and try again."
    if "NotFound" in name:
        return "The model name wasn't recognised. Set a current Claude model in Settings, or reset it to the default."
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

    def __init__(self, model: str | None = None, max_tokens: int = 32000, client: Any = None) -> None:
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
        request = dict(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            # Sent as raw body so it works across SDK versions.
            extra_body={"output_config": {"format": {"type": "json_schema", "schema": strict_schema(schema)}}},
        )
        # Long answers (a big roadmap's assessment) must be streamed: the API refuses
        # large non-streaming requests. The final message is the same either way.
        stream = getattr(self.client.messages, "stream", None)
        if stream is not None:
            with stream(**request) as s:
                response = s.get_final_message()
        else:
            response = self.client.messages.create(**request)
        if response.stop_reason == "max_tokens":
            raise RuntimeError(
                "The model's answer was too long and was cut off, so nothing from this step was saved. "
                "Nothing else was lost. If it happens on a large roadmap, please report it; leaving out items "
                "you don't need assessed (Leave out, when importing) makes it less likely."
            )
        if response.stop_reason == "refusal":
            raise RuntimeError("The model declined to process these documents.")
        text = "".join(block.text for block in response.content if block.type == "text")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("The model's answer wasn't valid JSON. Try again.") from exc


# --- Claude Code on this computer --------------------------------------------------------------
# The other way to do the reading: the user's own Claude Code, installed and signed in by them
# through Anthropic's own sign-in. The app never sees or stores the login; it runs the unmodified
# `claude` command with no tools, and usage counts against the user's own Claude plan.

CLAUDE_CODE_TIMEOUT = 20 * 60  # a large roadmap's assessment can take several minutes


def claude_code_path() -> str | None:
    import shutil

    # On Windows, prefer the native claude.exe over an npm claude.cmd wrapper, which mangles quoted arguments.
    found = os.environ.get("ROADMAP_UNDERWRITER_CLAUDE_PATH") or (os.name == "nt" and shutil.which("claude.exe")) \
        or shutil.which("claude")
    if found:
        return found
    # The installer puts it here, but a terminal opened before installing won't have it on its PATH yet.
    home = os.path.expanduser("~")
    for p in (os.path.join(home, ".local", "bin", "claude.exe" if os.name == "nt" else "claude"),
              os.path.join(home, ".claude", "local", "claude.exe" if os.name == "nt" else "claude")):
        if os.path.isfile(p):
            return p
    return None


def _claude_env() -> dict[str, str]:
    """Run Claude Code on the user's own sign-in, never on the app's API key, and keep it from
    loading anything from the folder it runs in."""
    env = dict(os.environ)
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(key, None)
    return env


def claude_code_status(run=None) -> dict[str, Any]:
    """Whether Claude Code is installed and signed in. Asks it, using no model call."""
    import subprocess

    path = claude_code_path()
    if not path:
        return {"found": False, "signed_in": False, "how": None}
    run = run or subprocess.run
    try:
        done = run([path, "auth", "status"], capture_output=True, text=True, timeout=30, env=_claude_env())
    except (OSError, subprocess.TimeoutExpired):
        return {"found": True, "signed_in": False, "how": None}
    try:
        info = json.loads(done.stdout or "{}")
    except json.JSONDecodeError:
        info = {}
    how = info.get("authMethod")
    signed_in = bool(info.get("loggedIn", how not in (None, "none"))) and done.returncode == 0
    return {"found": True, "signed_in": signed_in, "how": how}


class ClaudeCodeLLM:
    """Claude through the user's own Claude Code (`claude -p`), with structured output and no tools."""

    def __init__(self, model: str | None = None, path: str | None = None, run=None) -> None:
        self.path = path or claude_code_path()
        if not self.path:
            raise RuntimeError("Claude Code isn't installed on this computer, or isn't on your PATH. "
                               "Install it from https://claude.com/claude-code and sign in, or use an API key.")
        self.model = model or os.environ.get("ROADMAP_UNDERWRITER_MODEL", DEFAULT_MODEL)
        self._run = run

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        import subprocess
        import tempfile

        run = self._run or subprocess.run
        with tempfile.TemporaryDirectory() as tmp:  # an empty folder: nothing for it to read or load
            sys_file = os.path.join(tmp, "instructions.txt")
            with open(sys_file, "w", encoding="utf-8") as f:
                f.write(system)
            cmd = [self.path, "-p", "--output-format", "json", "--json-schema", json.dumps(strict_schema(schema)),
                   "--system-prompt-file", sys_file, "--tools", "", "--strict-mcp-config",
                   "--no-session-persistence", "--model", self.model]
            try:
                done = run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                           cwd=tmp, timeout=CLAUDE_CODE_TIMEOUT, env=_claude_env())
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Claude Code took more than 20 minutes and was stopped. Nothing was saved.") from exc
            except OSError as exc:
                raise RuntimeError(f"Couldn't start Claude Code: {exc}") from exc
        try:
            out = json.loads(done.stdout)
        except json.JSONDecodeError:
            detail = (done.stderr or done.stdout or "").strip().splitlines()[-1:] or ["no output"]
            raise RuntimeError(f"Claude Code didn't answer as expected: {detail[0][:300]}") from None
        if out.get("is_error"):
            text = str(out.get("result") or "")
            low = text.lower()
            if "login" in low or "log in" in low or "authenticat" in low or "sign in" in low:
                raise RuntimeError("Claude Code isn't signed in. Open a terminal, run `claude`, sign in with your "
                                   "Claude account, then try again.")
            if "limit" in low:
                raise RuntimeError(f"Your Claude plan's usage limit was reached: {text[:200]}")
            raise RuntimeError(f"Claude Code reported an error: {text[:300]}")
        if isinstance(out.get("structured_output"), dict):
            return out["structured_output"]
        # Older versions put the answer in the text instead; take it if it's the JSON asked for.
        text = str(out.get("result") or "").strip()
        if text.startswith("```"):
            text = text.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0]
        try:
            answer = json.loads(text)
        except json.JSONDecodeError:
            answer = None
        if isinstance(answer, dict):
            return answer
        raise RuntimeError("Claude Code finished without the structured answer this step needs. Try again.")


def backend() -> str | None:
    """Who does the reading: "api", "claude-code", or None when neither is ready.
    "auto" (the default) prefers an API key, then Claude Code if it's installed."""
    choice = os.environ.get("ROADMAP_UNDERWRITER_BACKEND", "auto")
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if choice == "api":
        return "api" if has_key else None
    if choice == "claude-code":
        return "claude-code" if claude_code_path() else None
    return "api" if has_key else ("claude-code" if claude_code_path() else None)


def make_llm() -> LLM:
    which = backend()
    if which == "claude-code":
        return ClaudeCodeLLM()
    if which == "api":
        return AnthropicLLM()
    raise RuntimeError("Nothing is set up to do the reading. Add an Anthropic API key in Settings, or install "
                       "Claude Code and sign in with your Claude account.")
