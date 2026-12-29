"""Web search through the Brave Search API (https://brave.com/search/api), an index of its own."""

from __future__ import annotations

import html
import os
import re
from datetime import datetime, timezone

import httpx

from roadmap_underwriter.connectors.tavily import web_signal
from roadmap_underwriter.models import Signal

API = "https://api.search.brave.com/res/v1/web/search"
_TAG = re.compile(r"<[^>]+>")


def _text(value: str | None) -> str:
    return html.unescape(_TAG.sub("", value or "")).strip()


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def signals_from_results(results: list[dict], now: datetime | None = None) -> list[Signal]:
    """Brave web results become web signals: the description plus its extra excerpts."""
    now = now or datetime.now(timezone.utc)
    out = []
    for item in results:
        parts = [_text(item.get("description"))] + [_text(s) for s in item.get("extra_snippets") or []]
        content = "\n\n".join(p for p in parts if p)
        if item.get("url") and content:
            out.append(web_signal(item["url"], _text(item.get("title")) or item["url"], content, _when(item.get("page_age")) or now))
    return out


class BraveConnector:
    name = "web"

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None) -> None:
        self.api_key = api_key or os.environ.get("BRAVE_API_KEY")
        if not self.api_key:
            raise RuntimeError("Add a Brave Search key in Settings to search with Brave.")
        self.client = client or httpx.Client(timeout=30)

    def _get(self, query: str, count: int) -> httpx.Response:
        try:
            response = self.client.get(API, params={"q": query, "count": count},
                                       # Brave answers 422 ("Input should be 'no-cache'") without this header.
                                       headers={"X-Subscription-Token": self.api_key, "Accept": "application/json",
                                                "Cache-Control": "no-cache"})
        except httpx.HTTPError as exc:
            raise RuntimeError("Couldn't reach Brave Search. Check your internet connection and try again.") from exc
        if response.status_code in (401, 403):
            raise RuntimeError("Brave Search rejected the key. Check it in Settings.")
        if response.status_code == 422:
            raise RuntimeError("Brave Search refused the request (HTTP 422). Update the app; if it still happens, please report it.")
        if response.status_code == 429:
            raise RuntimeError("Brave Search's rate or usage limit was reached. Try again shortly, or check your plan.")
        if response.status_code >= 400:
            raise RuntimeError(f"Brave Search failed (HTTP {response.status_code}).")
        return response

    def search(self, query: str, max_results: int = 4) -> list[Signal]:
        data = self._get(query, max(1, min(max_results, 20))).json()
        return signals_from_results((data.get("web") or {}).get("results", []))[:max_results]

    def check(self) -> str:
        self._get("product roadmap", 1)
        return "Brave Search accepted the key."
