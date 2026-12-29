"""Search sources the web check and competitor map can use, and how they're combined."""

from __future__ import annotations

import os
from collections.abc import Callable

from roadmap_underwriter.models import Signal

Search = Callable[[str, int], list[Signal]]


def hacker_news_enabled() -> bool:
    return os.environ.get("ROADMAP_UNDERWRITER_HACKER_NEWS", "on").strip().lower() != "off"


def enabled_sources() -> list:
    """Connectors that are switched on: each web search service that has a key (Tavily,
    Brave, Exa), and Hacker News unless turned off."""
    sources = []
    if os.environ.get("TAVILY_API_KEY"):
        from roadmap_underwriter.connectors.tavily import TavilyConnector

        sources.append(TavilyConnector())
    if os.environ.get("BRAVE_API_KEY"):
        from roadmap_underwriter.connectors.brave import BraveConnector

        sources.append(BraveConnector())
    if os.environ.get("EXA_API_KEY"):
        from roadmap_underwriter.connectors.exa import ExaConnector

        sources.append(ExaConnector())
    if hacker_news_enabled():
        from roadmap_underwriter.connectors.hackernews import HackerNewsConnector

        sources.append(HackerNewsConnector())
    return sources


def combined_search(sources: list) -> Search:
    """One search function over several sources. A source that fails is skipped,
    unless every source fails, so one outage doesn't stop the job."""

    def search(query: str, max_results: int) -> list[Signal]:
        results, errors, seen = [], [], set()
        for source in sources:
            try:
                found = source.search(query, max_results)
            except RuntimeError as exc:
                errors.append(exc)
                continue
            for s in found:  # the same page from two services is one result
                if s.id not in seen:
                    seen.add(s.id)
                    results.append(s)
        if errors and len(errors) == len(sources):
            raise errors[0]
        return results

    return search
