"""Web search through Tavily (https://tavily.com)."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone

import httpx

from roadmap_underwriter.models import Signal

API = "https://api.tavily.com/search"


def _published(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def web_signal(url: str, title: str, excerpt: str, observed_at: datetime) -> Signal:
    """A web page as evidence. The id comes from the address alone, so a page that two search
    services both find is one source, not two."""
    return Signal(id="web:" + hashlib.sha1(url.encode()).hexdigest()[:10], source="web", title=title, url=url,
                  excerpt=excerpt, observed_at=observed_at)


def signals_from_results(results: list[dict], now: datetime | None = None) -> list[Signal]:
    """Convert Tavily result items into signals."""
    now = now or datetime.now(timezone.utc)
    signals = []
    for item in results:
        url, content = item.get("url"), (item.get("content") or "").strip()
        if not url or not content:
            continue
        signals.append(
            Signal(
                id="web:" + hashlib.sha1(url.encode()).hexdigest()[:10],
                source="web",
                title=item.get("title") or url,
                url=url,
                excerpt=content,
                observed_at=_published(item.get("published_date")) or now,
            )
        )
    return signals


class TavilyConnector:
    name = "web"

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None) -> None:
        self.api_key = api_key or os.environ.get("TAVILY_API_KEY")
        if not self.api_key:
            raise RuntimeError("Add a Tavily key in Settings to search the web.")
        self.client = client or httpx.Client(timeout=30)

    def check(self) -> str:
        self.search("product roadmap", 1)
        return "Tavily accepted the key."

    def search(self, query: str, max_results: int = 4) -> list[Signal]:
        try:
            response = self.client.post(
                API,
                json={"query": query, "max_results": max_results, "search_depth": "basic"},
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
        except httpx.HTTPError as exc:
            raise RuntimeError("Couldn't reach Tavily. Check your internet connection and try again.") from exc
        if response.status_code == 401:
            raise RuntimeError("Tavily rejected the API key. Check it in Settings.")
        if response.status_code in (429, 432, 433):
            raise RuntimeError("Tavily's usage limit was reached. Check your plan at tavily.com, or try again later.")
        if response.status_code >= 400:
            raise RuntimeError(f"Tavily search failed (HTTP {response.status_code}).")

        return signals_from_results(response.json().get("results", []))
