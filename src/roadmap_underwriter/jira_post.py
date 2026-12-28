"""Post a bet's assessment as a comment on its Jira ticket.

This puts the conclusion where the team already works, without turning the tool
into a two-way sync. The comment is drafted from the assessment by fixed rules,
not by the model, so it says exactly what the app shows. The user picks the
ticket (the app suggests the ones the bet's evidence came from), sees and can
edit the text, and only then is anything sent.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from pydantic import BaseModel

from roadmap_underwriter.models import Book

STATE_WORDS = {"holding": "holding", "weak": "weakly supported", "contradicted": "not holding", "untested": "untested"}
_KEY = re.compile(r"\b([A-Z][A-Z0-9_]{0,19}-\d+)\b")


class JiraPost(BaseModel):
    bet_id: str
    key: str
    url: str
    posted_at: datetime


def jira_documents(book: Book) -> set[str]:
    return {r.document for r in book.imports if r.kind == "jira"}


def suggested_keys(book: Book, bet_id: str) -> list[str]:
    """Tickets this bet came from: Jira sections its evidence cites, then items whose title matches."""
    bet = next((b for b in book.bets if b.id == bet_id), None)
    if not bet:
        return []
    docs = jira_documents(book)
    titles = {s.id: s.title for s in book.signals}
    keys: list[str] = []
    cited = [l.signal_id for a in bet.assumptions for l in a.links] + re.findall(r"\[(doc:[^\]]+)\]", bet.case)
    for sid in cited:
        if any(sid.startswith(f"doc:{d}#") for d in docs):
            keys += _KEY.findall(titles.get(sid, ""))
    words = {w for w in re.findall(r"[a-z]{4,}", bet.title.lower())}
    for r in book.imports:
        if r.kind != "jira":
            continue
        for item in r.items:
            overlap = len(words & set(re.findall(r"[a-z]{4,}", item.get("title", "").lower())))
            if overlap >= max(1, len(words) // 2):
                keys.append(item["key"])
    return list(dict.fromkeys(keys))


def draft_comment(book: Book, bet_id: str, now: datetime | None = None) -> str:
    from roadmap_underwriter.economics import portfolio

    bet = next((b for b in book.bets if b.id == bet_id), None)
    if not bet:
        raise ValueError("That bet isn't on this roadmap.")
    now = now or datetime.now(timezone.utc)
    counts = {k: sum(a.status == k for a in bet.assumptions) for k in STATE_WORDS}
    lines = [f"Roadmap Underwriter assessment of \u201c{bet.title}\u201d, {now:%d %b %Y}."]
    if bet.risk_rating in (None, "NR"):
        lines.append("Not rated yet: fewer than half of its assumptions have evidence.")
    else:
        stage = " (the product is at an exploring stage, so treat the rating as early)" if book.stage.value == "exploring" else ""
        lines.append(f"Rating {bet.risk_rating}, confidence {bet.confidence:.0%}{stage}.")
    lines.append("Assumptions: " + ", ".join(f"{n} {STATE_WORDS[k]}" for k, n in counts.items() if n) + ".")
    weak = sorted(bet.assumptions, key=lambda a: a.confidence)
    if weak:
        a = weak[0]
        lines.append(f"Weakest: \u201c{a.statement}\u201d ({STATE_WORDS.get(a.status, a.status)}).")
    row = next((r for r in portfolio(book) if r.bet_id == bet_id), None)
    if row and row.suggestion != "numbers":
        c = book.currency
        lines.append(f"Value and cost: about {c}{row.value_per_year:,.0f} a year and {row.cost_weeks:g} team-weeks"
                     f"{' (estimated)' if row.set_by != 'you' else ''}. Suggestion: {row.label.lower()}.")
    flag = next((f for f in reversed(book.flags) if f.bet_id == bet_id), None)
    if flag:
        lines.append(f"Last change, {flag.raised_at:%d %b %Y}: {flag.explanation}")
    lines.append("Every claim is quoted from a source and checked; the evidence is in Roadmap Underwriter.")
    return "\n".join(lines)


def to_adf(text: str) -> dict:
    """Jira Cloud comments take Atlassian Document Format: one paragraph per line."""
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": line}]} for line in text.splitlines() if line.strip()
    ]}
