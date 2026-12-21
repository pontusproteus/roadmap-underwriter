"""Hacker News search through Algolia's public API (https://hn.algolia.com/api).

Free and needs no key. Searches stories and comments: comments are often where
people describe a real problem in their own words, which makes them useful
evidence for demand assumptions.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone

import httpx

from roadmap_underwriter.models import Signal

API = "https://hn.algolia.com/api/v1/search"
ITEM = "https://news.ycombinator.com/item?id={}"
MIN_COMMENT_CHARS = 80     # skip one-liners
MIN_STORY_POINTS = 3       # skip stories nobody engaged with


def _text(value: str | None) -> str:
    """Comment and story text arrive as HTML: keep paragraphs, drop tags."""
    value = re.sub(r"<p>", "\n\n", value or "", flags=re.I)
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"[ \t]+", " ", html.unescape(value)).strip()


def _when(value: str | None) -> datetime:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


def signals_from_hits(hits: list[dict]) -> list[Signal]:
    signals = []
    for hit in hits:
        tags = hit.get("_tags") or []
        item_id = hit.get("objectID")
        if not item_id:
            continue
        if "comment" in tags:
            text = _text(hit.get("comment_text"))
            if len(text) < MIN_COMMENT_CHARS:
                continue
            title = f"Hacker News comment on \u201c{hit.get('story_title') or 'a story'}\u201d"
        else:
            if (hit.get("points") or 0) < MIN_STORY_POINTS:
                continue
            story = _text(hit.get("story_text"))
            text = (hit.get("title") or "") + (f"\n\n{story}" if story else "")
            if hit.get("url"):  # a Show HN's own link: lets the competitor map find its website
                text += f"\n\nLink: {hit['url']}"
            title = f"Hacker News: {hit.get('title') or 'story'}"
            if not text.strip():
                continue
        signals.append(
            Signal(
                id=f"hn:{item_id}",
                source="hackernews",
                title=title,
                url=ITEM.format(item_id),
                excerpt=text[:2000],
                observed_at=_when(hit.get("created_at")),
            )
        )
    return signals


class HackerNewsConnector:
    name = "hackernews"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(timeout=20)

    def search(self, query: str, max_results: int = 4) -> list[Signal]:
        """Up to max_results stories and comments, roughly half of each, most relevant first."""
        per_kind = max(1, (max_results + 1) // 2)
        found: list[Signal] = []
        for tags in ("story", "comment"):
            try:
                response = self.client.get(API, params={"query": query, "tags": tags, "hitsPerPage": per_kind * 3})
            except httpx.HTTPError as exc:
                raise RuntimeError("Couldn't reach Hacker News search. Check your internet connection and try again.") from exc
            if response.status_code >= 400:
                raise RuntimeError(f"Hacker News search failed (HTTP {response.status_code}).")
            found += signals_from_hits(response.json().get("hits", []))[:per_kind]
        return found[:max_results]
