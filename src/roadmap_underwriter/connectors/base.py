"""Connector interface.

Every data source is reached through an MCP server. A connector is a thin
adapter that turns that server's tool results into normalised `Signal`s.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from roadmap_underwriter.models import Assumption, Signal


class Connector(ABC):
    name: str

    @abstractmethod
    async def fetch_signals(self, assumption: Assumption, since: datetime | None = None) -> list[Signal]:
        """Return signals relevant to testing this assumption."""


class DocumentConnector(Connector):
    """Signals from ingested artefacts (roadmaps, PRDs, notes)."""

    name = "document"

    async def fetch_signals(self, assumption: Assumption, since: datetime | None = None) -> list[Signal]:
        raise NotImplementedError  # milestone 2
