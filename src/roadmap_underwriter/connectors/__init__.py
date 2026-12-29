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


MORE_SOURCES_FACTOR = 2  # all sources together return at most this many times max_results


def combined_search(sources: list) -> Search:
    """One search function over several sources, asked at the same time.

    Results are taken in turn from each source (first from each, then second from each),
    the same page from two services counts once, and the total is capped, so adding a source
    adds variety rather than volume: more results would mean more to judge and a slower check.
    A source that fails is skipped, unless every source fails, so one outage doesn't stop the job."""
    from concurrent.futures import ThreadPoolExecutor

    def ask(source, query, max_results):
        try:
            return source.search(query, max_results), None
        except RuntimeError as exc:
            return [], exc

    def search(query: str, max_results: int) -> list[Signal]:
        if not sources:
            return []
        with ThreadPoolExecutor(max_workers=len(sources)) as pool:
            answers = list(pool.map(lambda s: ask(s, query, max_results), sources))
        errors = [e for _, e in answers if e]
        if errors and len(errors) == len(sources):
            raise errors[0]
        results, seen = [], set()
        lists = [found for found, _ in answers]
        for i in range(max((len(x) for x in lists), default=0)):
            for found in lists:
                if i < len(found) and found[i].id not in seen:
                    seen.add(found[i].id)
                    results.append(found[i])
        return results[: max_results * MORE_SOURCES_FACTOR]

    return search
