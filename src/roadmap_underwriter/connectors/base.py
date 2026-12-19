"""Connector interface.

A connector turns an outside source into normalised `Signal`s the underwriter
can cite. Search-style connectors (the web today; Jira and GitHub next) answer
queries the underwriter writes for each assumption.
"""

from __future__ import annotations

from typing import Protocol

from roadmap_underwriter.models import Signal


class SearchConnector(Protocol):
    name: str

    def search(self, query: str, max_results: int = 4) -> list[Signal]:
        """Return signals matching the query. Raise RuntimeError with a user-readable message on failure."""
