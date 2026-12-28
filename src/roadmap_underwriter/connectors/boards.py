"""Importing a roadmap from a board: Jira, a GitHub project, or a repository's issues.

Every source is turned into the same list of BoardItems, so adding a source
(Linear, Trello) means writing one function that returns BoardItems. The user
checks which horizon each item goes in before anything is assessed; the
guess here is only a starting point.

Imported items become a Markdown document with one section per item, so the
assessment cites them exactly as it cites a written roadmap. Imports are read-only:
nothing is ever written back to Jira or GitHub.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

MAX_ITEMS = 100
MAX_COMMENTS = 5
MAX_TEXT = 2500  # per item, so one long ticket can't crowd out the rest


class BoardItem(BaseModel):
    key: str                  # e.g. "PAY-12", "#34"
    title: str
    column: str = ""          # status, board column, milestone or label it was found under
    description: str = ""
    comments: list[str] = []
    labels: list[str] = []
    url: str = ""
    horizon: str = "later"    # now, next, later, or skip; guessed, then set by the user


_RULES = [
    ("skip", r"\b(done|closed|complete[d]?|shipped|released|won'?t do|cancel+ed|duplicate)\b"),
    ("now", r"\b(now|in progress|doing|in review|review|in development|building|current|this (sprint|quarter|month)|active)\b"),
    ("next", r"\b(next|up next|to ?do|ready|selected|planned|committed|todo)\b"),
    ("later", r"\b(later|backlog|icebox|future|someday|ideas?|parking|exploring|discovery|triage|new)\b"),
]


def guess_horizon(column: str, labels: list[str] | None = None) -> str:
    """A label naming a horizon wins; otherwise go by the column. Unknown columns go to later."""
    for label in labels or []:
        name = label.strip().lower()
        if name in ("now", "next", "later"):
            return name
    text = column.lower()
    for horizon, pattern in _RULES:
        if re.search(pattern, text):
            return horizon
    return "later"


def clean(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S)       # template comments in GitHub issues
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)             # headings would split the item's section
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


HEADINGS = {"now": "Now", "next": "Next", "later": "Later"}


def items_to_markdown(project: str, source: str, items: list[BoardItem]) -> str:
    """One section per item, grouped by horizon, in the format the assessment already reads."""
    lines = [f"# {project} roadmap", "", f"Imported from {source}. Each item below is one roadmap item.", ""]
    for horizon, heading in HEADINGS.items():
        group = [i for i in items if i.horizon == horizon]
        if not group:
            continue
        lines += [f"## {heading}", ""]
        for item in group:
            lines.append(f"### {item.key}: {item.title.strip()}")
            lines.append("")
            meta = [f"Status: {item.column}" if item.column else "", f"Labels: {', '.join(item.labels)}" if item.labels else "",
                    f"Link: {item.url}" if item.url else ""]
            lines += [m for m in meta if m]
            body = clean(item.description)
            comments = [clean(c) for c in item.comments if clean(c)][-MAX_COMMENTS:]
            text = body or "No description."
            if comments:
                text += "\n\nComments:\n" + "\n".join(f"- {_clip(c.replace(chr(10), ' '), 500)}" for c in comments)
            lines += ["", _clip(text, MAX_TEXT), ""]
    return "\n".join(lines).rstrip() + "\n"


class BoardError(RuntimeError):
    """A problem the user can fix, in plain words."""


def http_error(service: str, status: int, settings_hint: str) -> BoardError:
    if status == 401:
        return BoardError(f"{service} didn't accept your credentials. {settings_hint}")
    if status == 403:
        return BoardError(f"Your {service} token doesn't have permission to read this. {settings_hint}")
    if status == 404:
        return BoardError(f"{service} couldn't find that. Check the name, or that your token can see it.")
    if status == 429:
        return BoardError(f"{service} is limiting requests. Wait a minute and try again.")
    return BoardError(f"{service} returned an error ({status}). Try again in a moment.")
