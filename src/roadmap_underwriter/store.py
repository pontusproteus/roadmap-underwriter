"""Where roadmaps live on disk, shared by the web app and the Claude connector.

Both can run at once against the same folder. Each read comes fresh from disk, each save swaps the whole
file in, and a lock file stops one from saving over a job the other is running.
"""

from __future__ import annotations

import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

from roadmap_underwriter.ingest import read_text
from roadmap_underwriter.models import Book, save_book_file

ID = re.compile(r"^[a-z0-9-]{1,80}$")
STALE_LOCK_SECONDS = 2 * 60 * 60  # longer than any job; a lock this old was left by a stopped process


class Busy(RuntimeError):
    """Something else is changing this roadmap right now."""


def data_dir() -> Path:
    return Path(os.environ.get("ROADMAP_UNDERWRITER_DATA", "books"))


def path_for(data: Path, book_id: str) -> Path:
    if not ID.match(book_id or ""):
        raise KeyError(book_id)
    return data / f"{book_id}.json"


def refresh(book: Book) -> Book:
    """Scoring and labelling are fixed rules, so older roadmaps pick up rule changes when they're read."""
    from roadmap_underwriter import economics, learning
    from roadmap_underwriter.landscape import attribute_sources
    from roadmap_underwriter.underwriter import score_bet

    for bet in book.bets:
        score_bet(bet)
    attribute_sources(book)
    economics.refresh(book)
    learning.refresh(book)
    return book


def load(data: Path, book_id: str) -> Book:
    path = path_for(data, book_id)
    if not path.exists():
        raise KeyError(book_id)
    return refresh(Book.model_validate_json(read_text(path)))


def save(data: Path, book_id: str, book: Book) -> None:
    data.mkdir(parents=True, exist_ok=True)
    save_book_file(path_for(data, book_id), book)


def list_books(data: Path) -> list[tuple[str, Book]]:
    """Your roadmaps, most recently changed first."""
    out = []
    if data.exists():
        for f in sorted(data.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                out.append((f.stem, Book.model_validate_json(read_text(f))))
            except ValueError:
                continue
    return out


def changed_at(data: Path, book_id: str) -> float | None:
    try:
        return path_for(data, book_id).stat().st_mtime
    except (KeyError, OSError):
        return None


@contextmanager
def book_lock(data: Path, book_id: str):
    """Hold a roadmap while changing it, across processes. Raises Busy if another holder has it."""
    data.mkdir(parents=True, exist_ok=True)
    lock = data / f".{book_id}.lock"
    for attempt in (1, 2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except OSError:
                continue  # it was just released; try again
            if attempt == 1 and age > STALE_LOCK_SECONDS:
                lock.unlink(missing_ok=True)
                continue
            raise Busy("Something is already changing this roadmap, such as a job in the app. Try again when it finishes.")
    else:
        raise Busy("Something is already changing this roadmap. Try again in a moment.")
    try:
        os.write(fd, f"{os.getpid()}\n".encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)
