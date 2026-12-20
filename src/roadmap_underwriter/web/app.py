"""Web app: browse underwritten books, and underwrite new documents."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.ingest import SUPPORTED, ingest, read_text
from roadmap_underwriter.models import Book
from roadmap_underwriter.underwriter import score_bet, underwrite

STATIC = Path(__file__).parent / "static"
DATA = Path(os.environ.get("ROADMAP_UNDERWRITER_DATA", "books"))
_ID = re.compile(r"^[a-z0-9-]{1,80}$")

app = FastAPI(title="Roadmap Underwriter")
_demo: Book | None = None


def demo_book() -> Book:
    global _demo
    if _demo is None:
        _demo = build_demo_book()
    return _demo


def live_enabled() -> bool:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "book"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


def web_enabled() -> bool:
    return live_enabled() and bool(os.environ.get("TAVILY_API_KEY"))


@app.get("/api/status")
def status() -> dict:
    return {"live": live_enabled(), "web": web_enabled()}


@app.get("/api/books")
def list_books() -> list[dict]:
    books = [{"id": "demo", "project": demo_book().project}]
    if DATA.exists():
        for f in sorted(DATA.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                books.append({"id": f.stem, "project": Book.model_validate_json(read_text(f)).project})
            except ValueError:
                continue
    return books


@app.get("/api/books/{book_id}")
def get_book(book_id: str) -> Book:
    if book_id == "demo":
        return demo_book()
    path = DATA / f"{book_id}.json"
    if not _ID.match(book_id) or not path.exists():
        raise HTTPException(404, "No book with that id")
    book = Book.model_validate_json(read_text(path))
    for bet in book.bets:  # scoring is deterministic, so older books pick up rule changes
        score_bet(bet)
    return book


@app.post("/api/underwrite")
def underwrite_documents(
    project: str = Form(...),
    roadmap: str = Form(""),
    files: list[UploadFile] | None = File(None),
) -> dict:
    if not live_enabled():
        raise HTTPException(400, "Live underwriting needs ANTHROPIC_API_KEY in .env and the [llm] extra installed.")
    from roadmap_underwriter.llm import AnthropicLLM, describe_error

    with tempfile.TemporaryDirectory() as tmp:
        saved = []
        if roadmap.strip():
            dest = Path(tmp) / "roadmap-entered.md"
            dest.write_text(roadmap, encoding="utf-8")
            saved.append(dest)
        for upload in files or []:
            name = Path(upload.filename or "").name
            if not name:
                continue
            if Path(name).suffix.lower() not in SUPPORTED:
                raise HTTPException(400, f"{name or 'File'}: use Markdown, text or PDF.")
            dest = Path(tmp) / name
            dest.write_bytes(upload.file.read())
            saved.append(dest)
        if not saved:
            raise HTTPException(400, "Add at least one roadmap item or upload a file.")
        signals = ingest(saved)
        if not signals:
            raise HTTPException(400, "Those files contain no readable text.")
        try:
            book = underwrite(signals, AnthropicLLM(), project=project.strip() or "Untitled project")
        except Exception as exc:  # surface model failures in plain English
            raise HTTPException(502, describe_error(exc)) from exc

    for s in book.signals:  # don't leak temp paths
        s.url = None
    book_id = f"{_slug(book.project)}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}"
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / f"{book_id}.json").write_text(book.model_dump_json(indent=2), encoding="utf-8")
    return {"id": book_id}


def _run_web_job(book_id: str, job, needs_web: bool = True) -> tuple[str, Book, object]:
    """Run a model job (web check, competitor map, summary) on a book and save it."""
    if needs_web and not web_enabled():
        raise HTTPException(400, "This needs ANTHROPIC_API_KEY and TAVILY_API_KEY in .env.")
    if not live_enabled():
        raise HTTPException(400, "This needs ANTHROPIC_API_KEY in .env.")
    from roadmap_underwriter.llm import AnthropicLLM, describe_error

    book = get_book(book_id).model_copy(deep=True)
    try:
        if needs_web:
            from roadmap_underwriter.connectors.tavily import TavilyConnector

            result = job(book, AnthropicLLM(), TavilyConnector().search)
        else:
            result = job(book, AnthropicLLM())
    except RuntimeError as exc:  # connector and model errors are already user-readable
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, describe_error(exc)) from exc

    if book_id == "demo":  # never overwrite the demo: save a copy as a new book
        book_id = f"{_slug(book.project)}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}"
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / f"{book_id}.json").write_text(book.model_dump_json(indent=2), encoding="utf-8")
    return book_id, book, result


@app.post("/api/books/{book_id}/check")
def check_book(book_id: str) -> dict:
    from roadmap_underwriter.monitor import check_web

    new_id, _, flags = _run_web_job(book_id, check_web)
    return {"id": new_id, "flags": len(flags)}


@app.post("/api/books/{book_id}/competitors")
def map_book_competitors(book_id: str) -> dict:
    from roadmap_underwriter.landscape import map_competitors

    new_id, _, competitors = _run_web_job(book_id, map_competitors)
    return {"id": new_id, "competitors": len(competitors)}


@app.post("/api/books/{book_id}/summary")
def summarise_book(book_id: str) -> dict:
    from roadmap_underwriter.summary import write_summary

    new_id, _, _ = _run_web_job(book_id, write_summary, needs_web=False)
    return {"id": new_id}
