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


def _explain(response: httpx.Response) -> str:
    """Brave says what went wrong in an error code, and uses 422 for a bad key as well as a bad
    request, so the code decides the message, not the status."""
    try:
        error = response.json().get("error") or {}
    except ValueError:
        error = {}
    code, detail = str(error.get("code") or ""), str(error.get("detail") or "").strip()
    if code == "SUBSCRIPTION_TOKEN_INVALID" or response.status_code in (401, 403):
        return ("Brave Search rejected the key. Check you copied the whole key, and that it belongs to a "
                "Search plan (Brave gives each plan its own key) at api-dashboard.search.brave.com.")
    if code in ("RATE_LIMITED", "QUOTA_LIMITED") or response.status_code == 429:
        return "Brave Search's rate or monthly usage limit was reached. Try again shortly, or check your plan."
    where = f" ({code}: {detail})" if code or detail else ""
    return f"Brave Search refused the request (HTTP {response.status_code}){where}."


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
        if response.status_code >= 400:
            raise RuntimeError(_explain(response))
        return response

    def search(self, query: str, max_results: int = 4) -> list[Signal]:
        data = self._get(query, max(1, min(max_results, 20))).json()
        return signals_from_results((data.get("web") or {}).get("results", []))[:max_results]

    def check(self) -> str:
        self._get("product roadmap", 1)
        return "Brave Search accepted the key."
