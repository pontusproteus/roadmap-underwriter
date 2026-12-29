"""Add Jira and GitHub sources to a roadmap, and update them later.

Each import becomes one document in the roadmap (for example ``jira-kan.md`` or
``repo-acme-app.md``), cited like any other. Importing the same source again
replaces that document's text through ``edits.edit_document``, which points every
existing quote at whichever new section still contains it, so evidence survives
an update wherever the words survive.

Board tickets that are no longer open aren't dropped silently: they stay in the
document under "No longer open", so the assessment can see that an item left the
board. Repository files the user left out once are left out again next time.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from pydantic import BaseModel

from roadmap_underwriter.connectors.boards import HEADINGS, BoardItem, items_to_markdown
from roadmap_underwriter.connectors.github import RepoFile
from roadmap_underwriter.ingest import split_sections
from roadmap_underwriter.models import Book, ImportRecord, Signal

KINDS = {"jira", "github-project", "github-repo", "github-code"}


class SourceChange(BaseModel):
    document: str
    updated_existing: bool
    added: list[str] = []      # item keys or file paths new in this import
    changed: list[str] = []
    closed: list[str] = []     # board items no longer open, or files no longer included
    unchanged: int = 0
    quotes_lost: int = 0       # existing quotes no longer found in the new text


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "import"


def document_name(kind: str, label: str) -> str:
    """Repository sources start with "repo-", which the assessment treats as evidence about the product, not demand."""
    return f"repo-{slug(label.split(' ', 2)[-1])}.md" if kind == "github-code" else f"{slug(label)}.md"


def same_source(record: ImportRecord, kind: str, query: str) -> bool:
    norm = lambda q: re.sub(r"\s+", " ", q.strip().lower()).removesuffix(".git").rstrip("/")  # noqa: E731
    return record.kind == kind and norm(record.query) == norm(query)


# --- Board items --------------------------------------------------------------------------

def _fingerprint(item: dict) -> str:
    return "\n".join([item.get("title", ""), item.get("horizon", ""), item.get("column", ""), item.get("description", ""),
                      *item.get("comments", [])])


def board_markdown(project: str, label: str, items: list[BoardItem], closed: list[dict], grouping: str = "epics") -> str:
    text = items_to_markdown(project, label, items, grouping)
    if closed:
        text += "\n## No longer open\n\n"
        text += f"These items were on the board when it was last imported, but aren't open in {label} any more.\n\n"
        for item in closed:
            was = HEADINGS.get(item.get("horizon", ""), "")
            text += f"### {item['key']}: {item['title']}\n\nNo longer open. It was {('under ' + was) if was else 'on the board'} before.\n\n"
    return text


def compare_items(previous: list[dict], items: list[BoardItem]) -> tuple[list[str], list[str], list[dict], int]:
    before = {i["key"]: i for i in previous if i.get("horizon") in HEADINGS}
    now = {i.key: i.model_dump() for i in items}
    added = [k for k in now if k not in before]
    changed = [k for k in now if k in before and _fingerprint(now[k]) != _fingerprint(before[k])]
    closed = [before[k] for k in before if k not in now]
    unchanged = len(now) - len(added) - len(changed)
    return added, changed, closed, unchanged


# --- Repository files ---------------------------------------------------------------------

def repo_markdown(repo: str, files: list[RepoFile]) -> str:
    """One document; each file's headings are prefixed with its path, so a cited section says where it came from."""
    parts = [f"# {repo} repository", "",
             "Documents, structure and recent activity from the product's code repository. "
             "This is evidence about what has been built, how, and how fast.", ""]
    for f in files:
        if not f.include:
            continue
        if f.kind == "summary":
            parts += [f"## {f.path}", "", f.text.strip(), ""]
            continue
        body, seen_heading = [], False
        for line in f.text.splitlines():
            m = re.match(r"^(#{1,6})\s+(.*)", line)
            if m:
                seen_heading = True
                body.append(f"## {f.path}: {m.group(2).strip()}")
            else:
                body.append(line)
        if not seen_heading:
            body.insert(0, f"## {f.path}")
        parts += ["\n".join(body).strip(), ""]
    return "\n".join(parts).strip() + "\n"


# --- Applying an import -------------------------------------------------------------------

def _new_document(book: Book, name: str, text: str) -> None:
    now = datetime.now(timezone.utc)
    book.signals += [
        Signal(id=f"doc:{name}#{i}", source="document", title=f"{name} \u2014 {head}" if head else name,
               url=None, excerpt=body, observed_at=now)
        for i, (head, body) in enumerate(split_sections(text), start=1)
    ]


def apply_import(
    book: Book, kind: str, query: str, label: str,
    items: list[BoardItem] | None = None, files: list[RepoFile] | None = None, repo: str = "",
    grouping: str | None = None,
) -> SourceChange:
    """Add a source to the roadmap, or update it if it was imported before."""
    from roadmap_underwriter import edits

    if kind not in KINDS:
        raise ValueError("Choose Jira, a GitHub project, a repository's issues or a repository's docs and activity.")
    record = next((r for r in book.imports if same_source(r, kind, query)), None)
    name = record.document if record else document_name(kind, label)
    exists = any(s.id.startswith(f"doc:{name}#") for s in book.signals)

    if kind == "github-code":
        files = files or []
        included = [f for f in files if f.include]
        if not included:
            raise ValueError("Choose at least one file to include.")
        before = set(record.files) if record else set()
        paths = [f.path for f in included]
        change = SourceChange(document=name, updated_existing=exists,
                              added=[p for p in paths if p not in before] if record else paths,
                              closed=[p for p in before if p not in paths],
                              unchanged=len([p for p in paths if p in before]))
        text = repo_markdown(repo or query, files)
        new_record = ImportRecord(kind=kind, query=query, label=label, document=name, imported_at=datetime.now(timezone.utc),
                                  files=paths, skipped=[f.path for f in files if not f.include])
    else:
        chosen = [i for i in (items or []) if i.horizon in HEADINGS]
        if not chosen:
            raise ValueError("Choose at least one item to include.")
        added, changed, closed, unchanged = compare_items(record.items if record else [], chosen)
        change = SourceChange(document=name, updated_existing=exists, added=added, changed=changed,
                              closed=[c["key"] for c in closed], unchanged=unchanged)
        grouping = grouping if grouping in ("epics", "separate") else (record.grouping if record else "epics")
        text = board_markdown(book.project, label, chosen, closed, grouping)
        new_record = ImportRecord(kind=kind, query=query, label=label, document=name, imported_at=datetime.now(timezone.utc),
                                  items=[i.model_dump() for i in chosen], grouping=grouping)

    if exists:
        change.quotes_lost = edits.edit_document(book, name, text, max_chars=400_000)
    else:
        _new_document(book, name, text)
    book.imports = [r for r in book.imports if r is not record] + [new_record]
    if book.assessed_at:
        edits.mark_stale(book, "sources")
    return change


def record_for_new_book(kind: str, query: str, label: str, items: list[BoardItem], grouping: str = "epics") -> ImportRecord:
    return ImportRecord(kind=kind, query=query, label=label, document=document_name(kind, label),
                        imported_at=datetime.now(timezone.utc), items=[i.model_dump() for i in items], grouping=grouping)
