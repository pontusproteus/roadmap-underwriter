"""Settings: API keys and connector configuration, stored in the .env file.

The app reads .env at start-up (see cli._load_dotenv). Settings changed in the
app are written there too, and applied to the running app straight away.
Secret values never leave this module unmasked.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from roadmap_underwriter.llm import DEFAULT_MODEL

SETTINGS: dict[str, dict] = {
    "ANTHROPIC_API_KEY": {"label": "Anthropic API key", "secret": True, "prefix": "sk-ant-"},
    "TAVILY_API_KEY": {"label": "Tavily API key", "secret": True, "prefix": "tvly-"},
    "ROADMAP_UNDERWRITER_MODEL": {"label": "Model", "secret": False, "default": DEFAULT_MODEL},
    "ROADMAP_UNDERWRITER_HACKER_NEWS": {"label": "Hacker News search", "secret": False, "default": "on", "choices": ["on", "off"]},
}

CONNECTORS = [
    {
        "id": "anthropic",
        "name": "Anthropic",
        "purpose": "Reads your roadmap, assesses each bet and writes summaries.",
        "settings": ["ANTHROPIC_API_KEY", "ROADMAP_UNDERWRITER_MODEL"],
        "get_key": "https://console.anthropic.com/settings/keys",
    },
    {
        "id": "tavily",
        "name": "Tavily",
        "purpose": "Web search, for checking evidence and mapping competitors.",
        "settings": ["TAVILY_API_KEY"],
        "get_key": "https://app.tavily.com",
    },
    {
        "id": "hackernews",
        "name": "Hacker News",
        "purpose": "Searches stories and comments, used alongside Tavily. Free, no key needed.",
        "settings": ["ROADMAP_UNDERWRITER_HACKER_NEWS"],
    },
    {"id": "jira", "name": "Jira", "purpose": "Epics, estimates and status as evidence.", "planned": True},
    {"id": "github", "name": "GitHub", "purpose": "Issues and pull requests as evidence.", "planned": True},
]

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def env_path() -> Path:
    return Path(os.environ.get("ROADMAP_UNDERWRITER_ENV", ".env"))


def read_env(path: Path | None = None) -> dict[str, str]:
    path = path or env_path()
    if not path.exists():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _LINE.match(line)
        if match and not line.lstrip().startswith("#"):
            values[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    return values


def _write_line(key: str, value: str | None, path: Path) -> None:
    """Set (or with value None, remove) one key, keeping every other line as it is."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], False
    for line in lines:
        match = _LINE.match(line)
        if match and match.group(1) == key and not line.lstrip().startswith("#"):
            if value is not None and not done:
                out.append(f"{key}={value}")
            done = True
            continue
        out.append(line)
    if value is not None and not done:
        out.append(f"{key}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def validate(key: str, value: str) -> str:
    if key not in SETTINGS:
        raise ValueError("That setting doesn't exist.")
    value = value.strip()
    if not value:
        raise ValueError("Enter a value, or use Remove.")
    choices = SETTINGS[key].get("choices")
    if choices and value.lower() not in choices:
        raise ValueError(f"Choose one of: {', '.join(choices)}.")
    if choices:
        return value.lower()
    if len(value) > 500 or re.search(r"[\s\"'#]", value) or any(ord(ch) < 32 for ch in value):
        raise ValueError("That doesn't look right: it should be a single value with no spaces or quotes.")
    return value


def save(key: str, value: str) -> None:
    value = validate(key, value)
    _write_line(key, value, env_path())
    os.environ[key] = value


def remove(key: str) -> None:
    if key not in SETTINGS:
        raise ValueError("That setting doesn't exist.")
    if key not in read_env():
        if os.environ.get(key):
            raise PermissionError(
                "This is set in your system environment, not in .env, so the app can't remove it. "
                "Remove it from your system settings, then restart the app."
            )
        return
    _write_line(key, None, env_path())
    os.environ.pop(key, None)


def mask(value: str) -> str:
    return "••••" if len(value) <= 12 else f"{value[:6]}…{value[-4:]}"


def status() -> dict:
    in_file = read_env()
    settings = []
    for key, meta in SETTINGS.items():
        value = os.environ.get(key, "")
        source = ".env" if key in in_file else ("environment" if value else None)
        item = {"key": key, "label": meta["label"], "secret": meta["secret"], "set": bool(value), "source": source}
        if value:
            item["display"] = mask(value) if meta["secret"] else value
            prefix = meta.get("prefix")
            item["looks_right"] = not prefix or value.startswith(prefix)
        if "default" in meta:
            item["default"] = meta["default"]
        if "choices" in meta:
            item["choices"] = meta["choices"]
        settings.append(item)
    return {"env_file": str(env_path().resolve()), "settings": settings, "connectors": CONNECTORS}
