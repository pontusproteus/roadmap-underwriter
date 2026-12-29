"""Web search through Exa (https://exa.ai): meaning-based search, good at "products like this one"."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from roadmap_underwriter.connectors.tavily import web_signal
from roadmap_underwriter.models import Signal

API = "https://api.exa.ai/search"
MAX_TEXT = 1500  # characters of page text per result, enough to quote from


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def signals_from_results(results: list[dict], now: datetime | None = None) -> list[Signal]:
    now = now or datetime.now(timezone.utc)
    out = []
    for item in results:
        content = "\n\n".join(h.strip() for h in item.get("highlights") or [] if h and h.strip()) or (item.get("text") or "").strip()
        if item.get("url") and content:
            out.append(web_signal(item["url"], (item.get("title") or "").strip() or item["url"], content[:MAX_TEXT * 2],
                                  _when(item.get("publishedDate")) or now))
    return out


class ExaConnector:
    name = "web"

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None) -> None:
        self.api_key = api_key or os.environ.get("EXA_API_KEY")
        if not self.api_key:
            raise RuntimeError("Add an Exa key in Settings to search with Exa.")
        self.client = client or httpx.Client(timeout=30)

    def _post(self, query: str, n: int) -> httpx.Response:
        try:
            response = self.client.post(API, headers={"x-api-key": self.api_key}, json={
                "query": query, "numResults": n, "type": "auto",
                "contents": {"text": {"maxCharacters": MAX_TEXT}, "highlights": {"query": query}},
            })
        except httpx.HTTPError as exc:
            raise RuntimeError("Couldn't reach Exa. Check your internet connection and try again.") from exc
        if response.status_code in (401, 403):
            raise RuntimeError("Exa rejected the key. Check it in Settings.")
        if response.status_code == 402:
            raise RuntimeError("Exa says the account is out of credits. Check your plan at exa.ai.")
        if response.status_code == 429:
            raise RuntimeError("Exa's rate limit was reached. Try again shortly.")
        if response.status_code >= 400:
            raise RuntimeError(f"Exa search failed (HTTP {response.status_code}).")
        return response

    def search(self, query: str, max_results: int = 4) -> list[Signal]:
        return signals_from_results(self._post(query, max(1, min(max_results, 10))).json().get("results", []))[:max_results]

    def check(self) -> str:
        self._post("product roadmap tools", 1)
        return "Exa accepted the key."
