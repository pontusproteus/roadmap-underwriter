"""Web app: browse underwritten books, and underwrite new documents."""

from __future__ import annotations

import os
import re
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.ingest import SUPPORTED, ingest, read_text
from roadmap_underwriter.landscape import attribute_sources
from roadmap_underwriter.models import Book
from roadmap_underwriter.underwriter import score_bet, underwrite

STATIC = Path(__file__).parent / "static"
DATA = Path(os.environ.get("ROADMAP_UNDERWRITER_DATA", "books"))
_ID = re.compile(r"^[a-z0-9-]{1,80}$")

app = FastAPI(title="Roadmap Underwriter")
_demo: Book | None = None

LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
APP_HEADER = "x-roadmap-underwriter"


def _allowed_hosts() -> set[str]:
    extra = os.environ.get("ROADMAP_UNDERWRITER_ALLOWED_HOSTS", "")
    return LOCAL_HOSTS | {h.strip().lower() for h in extra.split(",") if h.strip()}


def _hostname(value: str) -> str:
    """Host name from a Host or Origin header, without scheme or port."""
    value = value.lower().split("://")[-1].split("/")[0]
    if value.startswith("["):  # IPv6, e.g. [::1]:8000
        return value.split("]")[0] + "]"
    return value.split(":")[0]


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Keep the app (and the keys it holds) reachable only from this computer's own pages.

    The Host check blocks DNS-rebinding; the Origin check and the custom header on
    every change block other websites from sending requests in the background.
    """
    allowed = _allowed_hosts()
    if _hostname(request.headers.get("host", "")) not in allowed:
        return JSONResponse({"detail": "Roadmap Underwriter only accepts requests to this computer."}, status_code=403)
    origin = request.headers.get("origin")
    if origin and _hostname(origin) not in allowed:
        return JSONResponse({"detail": "Requests from other websites are blocked."}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(APP_HEADER) != "1":
        return JSONResponse({"detail": "Requests from outside the app are blocked."}, status_code=403)
    return await call_next(request)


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
    for bet in book.bets:  # scoring and labelling are deterministic, so older books pick up rule changes
        score_bet(bet)
    attribute_sources(book)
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


# Books with a job in progress. Jobs read a book, call paid APIs, then save it, so two at
# once would pay twice and the second save would overwrite the first.
_running: set[str] = set()
_running_lock = threading.Lock()


@contextmanager
def _one_job_per_book(book_id: str):
    with _running_lock:
        if book_id in _running:
            raise HTTPException(409, "Something is already running on this book. Wait for it to finish.")
        _running.add(book_id)
    try:
        yield
    finally:
        with _running_lock:
            _running.discard(book_id)


def _run_web_job(book_id: str, job, needs_web: bool = True) -> tuple[str, Book, object]:
    with _one_job_per_book(book_id):
        return _run_web_job_unlocked(book_id, job, needs_web)


def _run_web_job_unlocked(book_id: str, job, needs_web: bool) -> tuple[str, Book, object]:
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


# --- Settings: API keys and connectors -------------------------------------------------


@app.get("/api/settings")
def get_settings() -> dict:
    from roadmap_underwriter import settings

    return settings.status()


@app.put("/api/settings/{key}")
def put_setting(key: str, value: str = Body(..., embed=True)) -> dict:
    from roadmap_underwriter import settings

    try:
        settings.save(key, value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return settings.status()


@app.delete("/api/settings/{key}")
def delete_setting(key: str) -> dict:
    from roadmap_underwriter import settings

    try:
        settings.remove(key)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    return settings.status()


@app.post("/api/settings/test/anthropic")
def test_anthropic() -> dict:
    """Check the key with a free call (listing models), not a paid one."""
    if not live_enabled():
        raise HTTPException(400, "Add an Anthropic API key first.")
    import anthropic

    from roadmap_underwriter.llm import describe_error

    try:
        anthropic.Anthropic().models.list(limit=1)
    except Exception as exc:
        name = type(exc).__name__
        if "Authentication" in name or "PermissionDenied" in name:
            raise HTTPException(502, "Anthropic rejected this key. Paste a new one above and save it.") from exc
        raise HTTPException(502, describe_error(exc)) from exc
    return {"ok": True, "message": "Anthropic accepted the key."}
