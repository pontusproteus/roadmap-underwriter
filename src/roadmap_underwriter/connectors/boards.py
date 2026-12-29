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
    kind: str = ""            # issue type, e.g. Epic, Story, Task, Bug, Sub-task ("" when the source has none)
    parent: str = ""          # key of the epic or parent it sits under, if any
    parent_title: str = ""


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


GROUPINGS = ("epics", "epics-only", "separate")
SMALL_KINDS = {"sub-task", "subtask", "bug"}
_RANK = {"now": 0, "next": 1, "later": 2}


def is_epic(item: BoardItem) -> bool:
    return item.kind.strip().lower() == "epic"


def apply_level(items: list[BoardItem], grouping: str, skip_small: bool = False) -> list[BoardItem]:
    """Which items to bring in at the level chosen: epics only, or everything (optionally
    leaving out bugs and sub-tasks). The user's horizon choices are kept."""
    if grouping == "epics-only":
        return [i for i in items if is_epic(i)]
    if skip_small:
        return [i for i in items if i.kind.strip().lower() not in SMALL_KINDS]
    return items


def _item_lines(item: BoardItem) -> list[str]:
    meta = [f"Type: {item.kind}" if item.kind else "", f"Status: {item.column}" if item.column else "",
            f"Labels: {', '.join(item.labels)}" if item.labels else "", f"Link: {item.url}" if item.url else ""]
    body = clean(item.description)
    comments = [clean(c) for c in item.comments if clean(c)][-MAX_COMMENTS:]
    text = body or "No description."
    if comments:
        text += "\n\nComments:\n" + "\n".join(f"- {_clip(c.replace(chr(10), ' '), 500)}" for c in comments)
    return [m for m in meta if m] + ["", _clip(text, MAX_TEXT), ""]


def items_to_markdown(project: str, source: str, items: list[BoardItem], grouping: str = "epics") -> str:
    """One section per roadmap item, grouped by horizon, in the format the assessment reads.

    With grouping "epics" (the default), an epic and the tickets under it are one section:
    a board holds many small tickets, and twenty tickets aren't twenty bets. Tickets whose
    epic wasn't imported are gathered under its key and title. "separate" gives every item
    its own section, as a written roadmap would."""
    grouped = grouping != "separate" and any(is_epic(i) or i.parent for i in items)
    if grouped:
        intro = ("Imported from {source}. Each section below is one roadmap item: an epic, with the "
                 "tickets inside it listed as its parts. Tickets without an epic have a section of "
                 "their own; where several small ones serve the same goal, treat them as one item.")
    else:
        intro = "Imported from {source}. Each item below is one roadmap item."
    lines = [f"# {project} roadmap", "", intro.format(source=source), ""]

    sections: list[tuple[str, list[str]]] = []  # (horizon, lines)
    if grouped:
        epics = {i.key: i for i in items if is_epic(i)}
        children: dict[str, list[BoardItem]] = {}
        loose: list[BoardItem] = []
        for i in items:
            if is_epic(i):
                continue
            if i.parent:
                children.setdefault(i.parent, []).append(i)
            else:
                loose.append(i)
        parents = list(epics) + [k for k in children if k not in epics]
        for key in parents:
            epic, kids = epics.get(key), children.get(key, [])
            title = epic.title.strip() if epic else (kids[0].parent_title.strip() or key)
            horizon = epic.horizon if epic else min((k.horizon for k in kids), key=lambda h: _RANK.get(h, 3))
            body = [f"### {key}: {title}", ""]
            body += _item_lines(epic) if epic else ["Type: Epic (not imported itself; its tickets were)", ""]
            if kids:
                body += [f"Tickets in this epic ({len(kids)}):", ""]
                body += [f"- {k.key}: {k.title.strip()}" + (f" ({k.column})" if k.column else "")
                         + (f". {_clip(clean(k.description).replace(chr(10), ' '), 240)}" if clean(k.description) else "")
                         for k in kids]
                body.append("")
            sections.append((horizon, body))
        sections += [(i.horizon, [f"### {i.key}: {i.title.strip()}", ""] + _item_lines(i)) for i in loose]
    else:
        sections = [(i.horizon, [f"### {i.key}: {i.title.strip()}", ""] + _item_lines(i)) for i in items]

    for horizon, heading in HEADINGS.items():
        group = [body for h, body in sections if h == horizon]
        if group:
            lines += [f"## {heading}", ""]
            for body in group:
                lines += body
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
