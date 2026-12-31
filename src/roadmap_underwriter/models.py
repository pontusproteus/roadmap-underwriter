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
    trust: str | None = None     # for your own notes: "low", "medium" or "high"; None for documents and the web
    strength: str | None = None  # "direct" (about this market or product) or "indirect" (general advice, opinion, elsewhere)


class Assumption(BaseModel):
    id: str
    statement: str               # explicit and testable
    type: AssumptionType
    holding: bool = True
    # "holding", "weak" (supported, but not enough to hold), "contradicted"
    # (evidence goes against it and it doesn't hold) or "untested" (no evidence either way)
    status: str = "untested"
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    base_confidence: float | None = None  # the model's judgement, before scoring rules
    unstated: bool = False                # relied on by the documents but never said
    importance: str | None = None         # "high" (the bet fails without it), "medium" or "low"
    edited: bool = False                  # changed or added by you; re-assessment keeps your wording
    links: list[SignalLink] = []


class Economics(BaseModel):
    """Rough value and cost of a bet. Estimates to decide with, never inputs to the rating."""

    value_per_year: float | None = None   # in the book's currency, if it works
    cost_weeks: float | None = None       # team-weeks to deliver
    delay_per_month: float | None = None  # value lost for each month it ships later
    time_budget_hours: float | None = None  # side projects: hours worth putting in before you'd want a sign it's working
    basis: str = ""                        # how the numbers were reached, with references
    set_by: str = "model"                  # "you" or "model"; your numbers are never overwritten
    updated_at: datetime | None = None


class Bet(BaseModel):
    """A roadmap item: a bet that rests on assumptions, each with its evidence."""

    id: str
    title: str
    horizon: Horizon
    case: str = ""               # the argument for the bet, with citations
    assumptions: list[Assumption] = []
    risk_rating: str | None = None   # "A".."E", or "NR" when nothing tests it yet
    inferred: bool = False           # proposed from a vision or goal, not listed on the roadmap
    edited: bool = False             # title or horizon changed by you; re-assessment keeps them
    added: bool = False              # added by you, not found by the model; re-assessment never drops it
    why: str = ""                    # why it's worth doing, in your words; kept and read at re-assessment
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_note: str = ""        # plain-English explanation of the score
    economics: Economics | None = None
    tickets: list[str] = []          # board items this bet covers, e.g. ["KAN-4", "KAN-7"]


class Flag(BaseModel):
    bet_id: str
    direction: str               # "weakened" | "strengthened"
    assumption_ids: list[str]
    explanation: str
    raised_at: datetime
    pm_response: str | None = None   # accepted / dismissed / overridden


class Overlap(BaseModel):
    """Where a competitor does what one of your bets plans to do."""

    bet_id: str
    degree: str                  # "direct" | "partial"
    signal_id: str
    quote: str
    rationale: str
    verified: bool = False


class Competitor(BaseModel):
    id: str
    name: str
    url: str | None = None       # its own website, only if seen in the search results
    summary: str                 # what it does, in the model's words
    signal_id: str               # the page that shows it
    quote: str                   # verbatim from that page
    overlaps: list[Overlap] = []
    # Who wrote the page it was found on: "own" (its own site), "competitor"
    # (another vendor in this map, see evidence_publisher) or "independent".
    evidence_from: str = "independent"
    evidence_publisher: str | None = None
    # How comparable it is, as the model reads the search results; empty on maps made before these.
    customer: str = ""           # who it's for, in a few words
    customer_match: str = ""     # "same", "adjacent" or "different" from who our product is for
    pricing: str = ""            # only as stated in the results, else empty
    maturity: str = ""           # "established", "growing", "early" or "unknown"


class Positioning(BaseModel):
    """For one bet: where it might stand out, and where it doesn't."""

    bet_id: str
    advantage: str
    exposure: str


class Question(BaseModel):
    """Something the model was unsure about when reading the roadmap, for the team to answer."""

    id: str
    bet_id: str | None = None    # None when it's about the product as a whole
    question: str
    why: str                     # what the model had to guess, and why the answer matters
    answer_id: str | None = None # the clarification signal holding the answer
    assumption_id: str | None = None  # the assumption the answer would change, if one
    would_change: str = ""       # what the answer could change, e.g. "untested to holding or contradicted"
    options: list[str] = []      # likely answers the team can pick, in the team's own voice
    unknown: bool = False        # the team said it doesn't know yet; closed, not re-asked


class ImportRecord(BaseModel):
    """A source imported into a roadmap, kept so it can be imported again to pick up changes."""

    kind: str                    # jira, github-project, github-repo or github-code
    query: str                   # what was asked for: a project key, JQL, board address or owner/name
    label: str                   # e.g. "Jira: KAN"
    document: str                # the document it became, e.g. "jira-kan.md"
    imported_at: datetime
    items: list[dict] = []       # board items as imported (key, title, horizon, ...), to compare next time
    files: list[str] = []        # repository paths included
    skipped: list[str] = []      # repository paths the user left out, left out again next time
    grouping: str = "epics"      # board items: "epics" (an epic and its tickets are one item) or "separate"


class Change(BaseModel):
    """How one assumption moved in the latest re-assessment."""

    bet_id: str
    assumption_id: str
    statement: str
    before: str | None = None  # holding, weak, contradicted or untested; None: new in this assessment
    after: str | None = None   # None: removed
    answers: list[str] = []                 # clar: ids newly cited for it


class SummarySection(BaseModel):
    title: str
    body: str


class Summary(BaseModel):
    """Executive summary, written by the model from the book alone."""

    headline: str
    verdict: str
    sections: list[SummarySection] = []
    next_steps: list[str] = []
    caveats: list[str] = []
    written_at: datetime


class Stage(str, Enum):
    EXPLORING = "exploring"    # working out whether there's a real problem and what might be useful
    VALIDATING = "validating"  # testing whether people want it and will use or pay for it
    SCALING = "scaling"        # an established product deciding where to invest next


class Idea(BaseModel):
    """A possible direction for the product: something to consider, not a finding."""

    angle: str          # one of directions.ANGLES
    title: str
    idea: str           # may contain [bet-n] and source references
    prompted_by: str    # what in the evidence suggested it, with references
    first_test: str     # the cheapest way to find out if it's worth pursuing
    cites: list[str] = []


class Directions(BaseModel):
    ideas: list[Idea] = []
    written_at: datetime
    stage: Stage = Stage.VALIDATING


class Book(BaseModel):
    """The whole roadmap viewed as a portfolio of bets."""

    project: str
    bets: list[Bet] = []
    signals: list[Signal] = []
    flags: list[Flag] = []
    last_checked: datetime | None = None  # last web check
    competitors: list[Competitor] = []
    positioning: list[Positioning] = []
    competitors_mapped: datetime | None = None
    summary: Summary | None = None
    questions: list[Question] = []
    assessed_at: datetime | None = None
    needs_reassessment: bool = False      # context or sources changed since the last assessment
    pending: list[str] = []               # what changed since: "answers", "context", "documents", "sources", "stage"
    stage: Stage = Stage.VALIDATING       # how mature the product is; shapes what the review asks
    stakes: str = ""                      # what's riding on it: "side" (own time, for its own sake), "team" or "company"; "" not said
    build: str = ""                       # how it's built: "solo-ai" (one person with AI coding help), "small" or "large" team; "" not said
    from_idea: bool = False               # started from an idea brief rather than a roadmap
    learning_goal: str = ""               # what the team is trying to find out right now
    directions: Directions | None = None
    imports: list[ImportRecord] = []      # Jira and GitHub sources, for updating later
    experiments: list[dict] = []          # tests: suggested, planned, running, done or dropped
    interview_guide: dict | None = None
    risks: list[dict] = []                # derived by learning.riskiest() whenever the book is loaded
    pending_evidence: list[dict] = []     # customer evidence the model found, waiting for a person to accept
    jira_posts: list[dict] = []           # assessments posted to Jira tickets: bet_id, key, url, posted_at
    currency: str = "£"                   # for value and cost of delay
    portfolio: list[dict] = []            # derived by economics.portfolio() whenever the book is loaded
    code_repo: str = ""                   # repository Check the code may read source files from; empty: off
    code_checked: datetime | None = None
    code_reads: list[dict] = []           # which files were read for which assumption, and why
    changes: list[Change] = []            # what the latest re-assessment moved
    changes_at: datetime | None = None


def save_book_file(path, book: "Book") -> None:
    """Write a roadmap so that stopping the app at any moment leaves the old file or the new
    one, never half of one: write beside it, then swap it in."""
    import os
    from pathlib import Path

    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(book.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, path)
