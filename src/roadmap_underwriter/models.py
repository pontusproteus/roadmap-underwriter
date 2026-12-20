"""Core data model: bets, assumptions, signals and the book."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class AssumptionType(str, Enum):
    DEMAND = "demand"            # customers want / will pay for this
    COMPETITIVE = "competitive"  # market position, competitor moves
    EFFORT = "effort"            # cost / time to deliver
    STRATEGIC = "strategic"      # fit with goals and company direction


class Horizon(str, Enum):
    NOW = "now"
    NEXT = "next"
    LATER = "later"


class Stance(str, Enum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    NEUTRAL = "neutral"


class Signal(BaseModel):
    """A piece of evidence from a source, normalised from a connector."""

    id: str
    source: str                  # e.g. "jira", "github", "tavily", "document"
    title: str
    url: str | None = None
    excerpt: str
    observed_at: datetime


class SignalLink(BaseModel):
    """How a signal bears on an assumption. Every link must be cited."""

    signal_id: str
    stance: Stance
    rationale: str
    quote: str = ""              # verbatim text from the signal backing this link
    verified: bool = False       # True only if the quote was found in the signal


class Assumption(BaseModel):
    id: str
    statement: str               # explicit and testable
    type: AssumptionType
    holding: bool = True
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    base_confidence: float | None = None  # the model's judgement, before scoring rules
    unstated: bool = False                # relied on by the documents but never said
    links: list[SignalLink] = []


class Bet(BaseModel):
    """A roadmap item, underwritten like a loan."""

    id: str
    title: str
    horizon: Horizon
    case: str = ""               # the argument for the bet, with citations
    assumptions: list[Assumption] = []
    risk_rating: str | None = None   # "A".."E", or "NR" when nothing tests it yet
    inferred: bool = False           # proposed from a vision or goal, not listed on the roadmap
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_note: str = ""        # plain-English explanation of the score


class Flag(BaseModel):
    bet_id: str
    direction: str               # "weakened" | "strengthened"
    assumption_ids: list[str]
    explanation: str
    raised_at: datetime
    pm_response: str | None = None   # accepted / dismissed / overridden


class Book(BaseModel):
    """The whole roadmap viewed as a portfolio of bets."""

    project: str
    bets: list[Bet] = []
    signals: list[Signal] = []
    flags: list[Flag] = []
    last_checked: datetime | None = None  # last web check
