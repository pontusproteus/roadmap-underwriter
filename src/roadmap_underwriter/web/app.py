"""Web app: browse assessed roadmaps, and assess new ones."""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response

from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.ingest import SUPPORTED, ingest, read_text
from roadmap_underwriter.landscape import attribute_sources
from roadmap_underwriter.models import Book, save_book_file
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
    """Whether something can do the reading: an API key (with the client installed) or Claude Code."""
    from roadmap_underwriter.llm import backend

    which = backend()
    if which == "api":
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
    return which is not None


NOT_LIVE = ("Nothing is set up to do the reading yet. Add an Anthropic API key, or choose Claude Code on this "
            "computer, in Settings.")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "book"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


def web_enabled() -> bool:
    """Web jobs need the model plus at least one search source (Tavily or Hacker News)."""
    from roadmap_underwriter.connectors import hacker_news_enabled

    return live_enabled() and (any(os.environ.get(k) for k in ("TAVILY_API_KEY", "BRAVE_API_KEY", "EXA_API_KEY")) or hacker_news_enabled())


@app.get("/api/status")
def status() -> dict:
    from roadmap_underwriter.llm import backend, claude_code_path

    return {"live": live_enabled(), "web": web_enabled(), "backend": backend(),
            "claude_code": bool(claude_code_path()),
            "choice": os.environ.get("ROADMAP_UNDERWRITER_BACKEND", "auto")}


@app.get("/api/books")
def list_books() -> list[dict]:
    """Your roadmaps, most recently changed first, then the demo."""
    books = []
    if DATA.exists():
        for f in sorted(DATA.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                books.append({"id": f.stem, "project": Book.model_validate_json(read_text(f)).project})
            except ValueError:
                continue
    return books + [{"id": "demo", "project": demo_book().project, "demo": True}]


@app.delete("/api/books/{book_id}")
def delete_book(book_id: str) -> dict:
    """Move a roadmap to the deleted folder inside the data folder, where it can be recovered by hand."""
    if book_id == "demo":
        raise HTTPException(400, "The demo can't be deleted.")
    path = DATA / f"{book_id}.json"
    if not _ID.match(book_id) or not path.exists():
        raise HTTPException(404, "No book with that id")
    with _one_job_per_book(book_id):
        bin_ = DATA / "deleted"
        bin_.mkdir(parents=True, exist_ok=True)
        dest = bin_ / f"{book_id}-deleted-{datetime.now(timezone.utc):%Y%m%d%H%M%S}.json"
        path.replace(dest)
    return {"deleted": book_id, "kept_at": f"deleted/{dest.name}"}


@app.get("/api/books/{book_id}")
def get_book(book_id: str) -> Book:
    if book_id == "demo":
        return demo_book()
    path = DATA / f"{book_id}.json"
    if not _ID.match(book_id) or not path.exists():
        raise HTTPException(404, "No book with that id")
    from roadmap_underwriter import store

    return store.refresh(Book.model_validate_json(read_text(path)))


@app.get("/api/books/{book_id}/changed")
def book_changed(book_id: str) -> dict:
    """When the roadmap's file last changed, so the page can notice edits made from Claude."""
    from roadmap_underwriter import store

    return {"at": store.changed_at(DATA, book_id) if book_id != "demo" else None}


@app.post("/api/underwrite")
def underwrite_documents(
    project: str = Form(...),
    roadmap: str = Form(""),
    stage: str = Form("validating"),
    goal: str = Form(""),
    stakes: str = Form(""),
    build: str = Form(""),
    idea: str = Form(""),
    imported: str = Form(""),
    grouping: str = Form("epics"),
    import_source: str = Form(""),
    import_kind: str = Form(""),
    import_query: str = Form(""),
    files: list[UploadFile] | None = File(None),
) -> dict:
    if not live_enabled():
        raise HTTPException(400, NOT_LIVE)
    from roadmap_underwriter.llm import describe_error, make_llm

    with tempfile.TemporaryDirectory() as tmp:
        saved = []
        if idea.strip():
            from roadmap_underwriter.idea import idea_markdown

            try:
                answers = json.loads(idea)
                text = idea_markdown(project.strip() or "Untitled project", answers if isinstance(answers, dict) else {})
            except ValueError as exc:
                raise HTTPException(400, str(exc) if "idea" in str(exc).lower() else "The idea couldn't be read.") from None
            dest = Path(tmp) / "idea-brief.md"
            dest.write_text(text, encoding="utf-8")
            saved.append(dest)
        if imported.strip():
            from roadmap_underwriter.connectors.boards import BoardItem, items_to_markdown

            try:
                items = [BoardItem.model_validate(i) for i in json.loads(imported)]
            except Exception:
                raise HTTPException(400, "The imported items couldn't be read. Load them again.") from None
            items = [i for i in items if i.horizon in ("now", "next", "later")]
            if not items:
                raise HTTPException(400, "Choose at least one item to include.")
            from roadmap_underwriter.sources import record_for_new_book

            label = import_source.strip()[:80] or "an import"
            grouping = grouping if grouping in ("epics", "separate") else "epics"
            record = record_for_new_book(import_kind or "jira", import_query or label, label, items, grouping)
            dest = Path(tmp) / record.document
            dest.write_text(items_to_markdown(project.strip() or "Untitled project", label, items, grouping), encoding="utf-8")
            saved.append(dest)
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
            book = underwrite(
                signals, make_llm(), project=project.strip() or "Untitled project",
                stage=_stage(stage), goal=goal[:500], idea=bool(idea.strip()),
                stakes=stakes if stakes in ("side", "team", "company") else "",
                build=build if build in ("solo-ai", "small", "large") else "",
            )
        except Exception as exc:  # surface model failures in plain English
            raise HTTPException(502, describe_error(exc)) from exc

    for s in book.signals:  # don't leak temp paths
        s.url = None
    if imported.strip():
        book.imports = [record]
    book_id = f"{_slug(book.project)}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}"
    DATA.mkdir(parents=True, exist_ok=True)
    save_book_file(DATA / f"{book_id}.json", book)
    return {"id": book_id}


def _stage(value: str):
    from roadmap_underwriter.models import Stage

    try:
        return Stage((value or "validating").lower())
    except ValueError:
        raise HTTPException(400, "Stage must be exploring, validating or scaling.") from None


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
        from roadmap_underwriter import store

        try:  # the Claude connector may be writing to the same folder
            held = store.book_lock(DATA, book_id)
            held.__enter__()
        except store.Busy as exc:
            raise HTTPException(409, "Claude is changing this roadmap right now. Try again in a moment.") from exc
        try:
            yield
        finally:
            held.__exit__(None, None, None)
    finally:
        with _running_lock:
            _running.discard(book_id)


def _run_web_job(book_id: str, job, needs_web: bool = True) -> tuple[str, Book, object]:
    with _one_job_per_book(book_id):
        return _run_web_job_unlocked(book_id, job, needs_web)


def _run_web_job_unlocked(book_id: str, job, needs_web: bool) -> tuple[str, Book, object]:
    """Run a model job (web check, competitor map, summary) on a book and save it."""
    if not live_enabled():
        raise HTTPException(400, NOT_LIVE)
    if needs_web and not web_enabled():
        raise HTTPException(400, "This needs a search source. Add a Tavily key or turn on Hacker News in Settings.")
    from roadmap_underwriter.llm import describe_error, make_llm

    book = get_book(book_id).model_copy(deep=True)
    try:
        if needs_web:
            from roadmap_underwriter.connectors import combined_search, enabled_sources

            result = job(book, make_llm(), combined_search(enabled_sources()))
        else:
            result = job(book, make_llm())
    except RuntimeError as exc:  # connector and model errors are already user-readable
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, describe_error(exc)) from exc

    return _save_book(book_id, book), book, result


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


@app.patch("/api/books/{book_id}/code-repo")
def set_code_repo(book_id: str, repo: str = Body("", embed=True)) -> dict:
    """Turn Check the code on for a repository, or off with an empty value."""
    from roadmap_underwriter.connectors.boards import BoardError
    from roadmap_underwriter.connectors.github import parse_repo

    def change(book):
        try:
            book.code_repo = parse_repo(repo) if repo.strip() else ""
        except BoardError as exc:
            raise ValueError(str(exc)) from None

    return _change_book(book_id, change)


@app.post("/api/books/{book_id}/code")
def check_the_code(book_id: str) -> dict:
    from roadmap_underwriter.code_check import check_code
    from roadmap_underwriter.connectors.github import RepoCode

    book = get_book(book_id)
    if not book.code_repo:
        raise HTTPException(400, "Turn on Check the code for a repository in Sources first.")

    def run(b, llm):  # connector errors (BoardError) are readable and come back as they are
        return check_code(b, llm, RepoCode(b.code_repo))

    new_id, _, flags = _run_web_job(book_id, run, needs_web=False)
    reloaded = get_book(new_id)
    return {"id": new_id, "flags": len(flags), "files": len({p for r in reloaded.code_reads for p in r["paths"]})}


@app.post("/api/books/{book_id}/economics")
def estimate_value_and_cost(book_id: str) -> dict:
    from roadmap_underwriter.economics import estimate_economics

    new_id, _, count = _run_web_job(book_id, estimate_economics, needs_web=False)
    return {"id": new_id, "estimated": count}


@app.patch("/api/books/{book_id}/bets/{bet_id}/economics")
def patch_economics(
    book_id: str, bet_id: str, value_per_year: float | str | None = Body(None), cost_weeks: float | str | None = Body(None),
    delay_per_month: float | str | None = Body(None), basis: str | None = Body(None),
) -> dict:
    from roadmap_underwriter.economics import set_economics

    return _change_book(book_id, lambda b: set_economics(b, bet_id, value_per_year, cost_weeks, delay_per_month, basis))


@app.post("/api/books/{book_id}/customer-evidence")
async def upload_customer_evidence(
    book_id: str, kind: str = Form(...), trust: str = Form(...), files: list[UploadFile] = File(...),
) -> dict:
    """Read customer files against the roadmap's assumptions; what's found waits for review."""
    from roadmap_underwriter.customer import MAX_FILES, add_customer_evidence, sections_from

    if len(files) > MAX_FILES:
        raise HTTPException(400, f"Choose up to {MAX_FILES} files.")
    parsed = []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            name = Path(f.filename or "file.txt").name
            if not name.lower().endswith((".txt", ".md", ".markdown", ".pdf", ".csv")):
                raise HTTPException(400, f"{name}: use text, Markdown, PDF or CSV files.")
            data = await f.read()
            path = Path(tmp) / name
            path.write_bytes(data)
            try:
                parsed.append((name, sections_from(name, data, None if name.lower().endswith(".csv") else path)))
            except Exception:
                raise HTTPException(400, f"{name} couldn't be read.") from None

    def run(book, llm):
        try:
            return add_customer_evidence(book, parsed, kind, trust, llm)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from None

    new_id, _, counts = _run_web_job(book_id, run, needs_web=False)
    return {"id": new_id, **counts}


@app.post("/api/books/{book_id}/customer-evidence/review")
def review_customer_evidence(book_id: str, accept: list[str] = Body([]), reject: list[str] = Body([])) -> dict:
    from roadmap_underwriter.customer import review

    holder = {}

    def change(book):
        holder.update(review(book, accept, reject))

    result = _change_book(book_id, change)
    return {**result, **holder}


@app.post("/api/books/{book_id}/tests")
def suggest_tests_job(book_id: str, assumption_ids: list[str] | None = Body(None, embed=True)) -> dict:
    from roadmap_underwriter.learning import suggest_tests

    only = [str(x) for x in assumption_ids][:10] if assumption_ids else None
    new_id, _, n = _run_web_job(book_id, lambda book, llm: suggest_tests(book, llm, only=only), needs_web=False)
    return {"id": new_id, "suggested": n}


@app.post("/api/books/{book_id}/interview-guide")
def interview_guide_job(book_id: str) -> dict:
    from roadmap_underwriter.learning import write_interview_guide

    def run(book, llm):
        try:
            return write_interview_guide(book, llm)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from None

    new_id, _, guide = _run_web_job(book_id, run, needs_web=False)
    return {"id": new_id, "questions": len(guide.questions)}


@app.post("/api/books/{book_id}/experiments")
def create_experiment(
    book_id: str, assumption_id: str = Body(...), title: str = Body(...), method: str = Body(""), plan: str = Body(""),
    success: str = Body(""), effort: str = Body(""), due: str = Body(""),
) -> dict:
    from roadmap_underwriter.learning import add_experiment

    return _change_book(book_id, lambda b: add_experiment(b, assumption_id, title, method, plan, success, effort, due) and None)


@app.patch("/api/books/{book_id}/experiments/{experiment_id}")
def patch_experiment(
    book_id: str, experiment_id: str, status: str | None = Body(None), title: str | None = Body(None),
    method: str | None = Body(None), plan: str | None = Body(None), success: str | None = Body(None),
    effort: str | None = Body(None), due: str | None = Body(None),
) -> dict:
    from roadmap_underwriter.learning import update_experiment

    return _change_book(book_id, lambda b: update_experiment(
        b, experiment_id, status=status, title=title, method=method, plan=plan, success=success, effort=effort, due=due) and None)


@app.post("/api/books/{book_id}/experiments/{experiment_id}/result")
def experiment_result(
    book_id: str, experiment_id: str, result: str = Body(...), outcome: str = Body(...), trust: str = Body("medium"),
) -> dict:
    from roadmap_underwriter.learning import record_result

    return _change_book(book_id, lambda b: record_result(b, experiment_id, result, outcome, trust) and None)


@app.delete("/api/books/{book_id}/experiments/{experiment_id}")
def delete_experiment(book_id: str, experiment_id: str) -> dict:
    from roadmap_underwriter.learning import remove_experiment

    return _change_book(book_id, lambda b: remove_experiment(b, experiment_id))


@app.get("/api/books/{book_id}/bets/{bet_id}/jira-comment")
def jira_comment_draft(book_id: str, bet_id: str) -> dict:
    from roadmap_underwriter.jira_post import draft_comment, suggested_keys

    book = get_book(book_id)
    try:
        return {"text": draft_comment(book, bet_id), "keys": suggested_keys(book, bet_id)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@app.post("/api/books/{book_id}/bets/{bet_id}/jira-comment")
def post_jira_comment(book_id: str, bet_id: str, key: str = Body(...), text: str = Body(...)) -> dict:
    """Send the comment the user has seen and approved, then record it on the roadmap."""
    from roadmap_underwriter.connectors.boards import BoardError
    from roadmap_underwriter.connectors.jira import JiraConnector

    text = text.strip()
    if not text or len(text) > 5000:
        raise HTTPException(400, "Write a comment of up to 5,000 characters.")
    if not any(b.id == bet_id for b in get_book(book_id).bets):
        raise HTTPException(400, "That bet isn't on this roadmap.")
    try:
        url = JiraConnector().post_comment(key.strip().upper(), text)
    except BoardError as exc:
        raise HTTPException(400, str(exc)) from None

    def record(book):
        book.jira_posts.append({"bet_id": bet_id, "key": key.strip().upper(), "url": url,
                                "posted_at": datetime.now(timezone.utc).isoformat()})

    result = _change_book(book_id, record)
    return {**result, "url": url}


@app.patch("/api/books/{book_id}/currency")
def patch_currency(book_id: str, currency: str = Body(..., embed=True)) -> dict:
    def change(b):
        value = currency.strip()
        if not value or len(value) > 4:
            raise ValueError("Use a currency symbol or code of up to four characters, such as £, $, € or USD.")
        b.currency = value

    return _change_book(book_id, change)


@app.post("/api/books/{book_id}/directions")
def suggest_directions(book_id: str) -> dict:
    from roadmap_underwriter.directions import write_directions

    new_id, _, directions = _run_web_job(book_id, write_directions, needs_web=False)
    return {"id": new_id, "ideas": len(directions.ideas)}


@app.patch("/api/books/{book_id}/stage")
def patch_stage(book_id: str, stage: str | None = Body(None), goal: str | None = Body(None),
                stakes: str | None = Body(None), build: str | None = Body(None)) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: edits.set_stage(b, stage, goal, stakes, build))


# --- Your own evidence: notes with a trust level ---------------------------------------


def _save_book(book_id: str, book: Book) -> str:
    if book_id == "demo":  # never overwrite the demo: save a copy, named so it's told apart
        book.project = book.project.replace("(demo)", "").strip() + " (your copy)"
        book_id = f"{_slug(book.project)}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}"
    DATA.mkdir(parents=True, exist_ok=True)
    save_book_file(DATA / f"{book_id}.json", book)
    return book_id


def _edit_notes(book_id: str, change) -> dict:
    from roadmap_underwriter import notes

    with _one_job_per_book(book_id):
        book = get_book(book_id).model_copy(deep=True)
        try:
            change(notes, book)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": _save_book(book_id, book)}


@app.post("/api/books/{book_id}/notes")
def add_book_note(
    book_id: str,
    assumption_id: str = Body(...),
    text: str = Body(...),
    source: str = Body(...),
    stance: str = Body(...),
    trust: str = Body(...),
    on: str | None = Body(None),
) -> dict:
    from datetime import date

    try:
        day = date.fromisoformat(on) if on else None
    except ValueError as exc:
        raise HTTPException(400, "Use a date like 2026-12-12.") from exc
    return _edit_notes(book_id, lambda n, book: n.add_note(book, assumption_id, text, source, stance, trust, day))


@app.put("/api/books/{book_id}/notes/{note_id}")
def set_note_trust(book_id: str, note_id: str, trust: str = Body(..., embed=True)) -> dict:
    return _edit_notes(book_id, lambda n, book: n.set_trust(book, note_id, trust))


@app.delete("/api/books/{book_id}/notes/{note_id}")
def delete_book_note(book_id: str, note_id: str) -> dict:
    return _edit_notes(book_id, lambda n, book: n.remove_note(book, note_id))


# --- Editing: bets, assumptions, context and documents --------------------------------


def _change_book(book_id: str, change) -> dict:
    """Apply a quick, model-free change under the same per-roadmap lock as jobs."""
    with _one_job_per_book(book_id):
        book = get_book(book_id).model_copy(deep=True)
        try:
            extra = change(book) or {}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": _save_book(book_id, book), **extra}


@app.post("/api/books/{book_id}/bets")
def post_bet(book_id: str, title: str = Body(...), horizon: str = Body(...), why: str = Body("")) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: {"bet_id": edits.add_bet(b, title, horizon, why).id})


@app.patch("/api/books/{book_id}/bets/{bet_id}")
def patch_bet(book_id: str, bet_id: str, title: str | None = Body(None), horizon: str | None = Body(None),
              why: str | None = Body(None), tickets: str | None = Body(None)) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: edits.edit_bet(b, bet_id, title, horizon, why, tickets))


@app.delete("/api/books/{book_id}/bets/{bet_id}")
def delete_bet(book_id: str, bet_id: str) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: edits.remove_bet(b, bet_id))


@app.post("/api/books/{book_id}/bets/{bet_id}/assumptions")
def post_assumption(book_id: str, bet_id: str, statement: str = Body(...), type: str = Body(...)) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: {"assumption_id": edits.add_assumption(b, bet_id, statement, type).id})


@app.patch("/api/books/{book_id}/assumptions/{assumption_id}")
def patch_assumption(book_id: str, assumption_id: str, statement: str | None = Body(None), type: str | None = Body(None)) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: edits.edit_assumption(b, assumption_id, statement, type))


@app.delete("/api/books/{book_id}/assumptions/{assumption_id}")
def delete_assumption(book_id: str, assumption_id: str) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: edits.remove_assumption(b, assumption_id))


@app.post("/api/books/{book_id}/context")
def post_context(book_id: str, text: str = Body(...), question_id: str | None = Body(None)) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: {"context_id": edits.add_context(b, text, question_id).id})


@app.patch("/api/books/{book_id}/questions/{question_id}")
def patch_question(book_id: str, question_id: str, unknown: bool = Body(..., embed=True)) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: edits.set_unknown(b, question_id, unknown))


@app.delete("/api/books/{book_id}/context/{context_id}")
def delete_context(book_id: str, context_id: str) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: edits.remove_context(b, context_id))


@app.get("/api/books/{book_id}/documents")
def get_documents(book_id: str) -> list[dict]:
    from roadmap_underwriter import edits

    return edits.documents(get_book(book_id))


@app.put("/api/books/{book_id}/documents/{name}")
def put_document(book_id: str, name: str, text: str = Body(..., embed=True)) -> dict:
    from roadmap_underwriter import edits

    return _change_book(book_id, lambda b: {"quotes_lost": edits.edit_document(b, name, text)})


@app.post("/api/books/{book_id}/reassess")
def reassess_book(book_id: str) -> dict:
    from roadmap_underwriter.reassess import reassess

    new_id, book, _ = _run_web_job(book_id, reassess, needs_web=False)
    return {"id": new_id, "questions": sum(1 for q in book.questions if not q.answer_id)}


# --- Sample roadmaps -------------------------------------------------------------------

SAMPLES = {
    "fieldnote": ("Fieldnote (sample)", "B2B research repository: an AI feature a competitor already shipped, and a small-team plan nobody has sized."),
    "pebble": ("Pebble (sample)", "Consumer habit app: a social feature to fix retention, built on a review-site complaint."),
    "routewise": ("Routewise (sample)", "Courier routing software: a big rewrite driven by one customer's renewal threat."),
}
SAMPLE_DIR = Path(__file__).parents[1] / "demo" / "samples"


@app.get("/api/samples")
def list_samples() -> list[dict]:
    return [{"id": k, "name": name, "summary": summary} for k, (name, summary) in SAMPLES.items()]


@app.get("/api/samples/{sample_id}")
def get_sample(sample_id: str) -> dict:
    if sample_id not in SAMPLES:
        raise HTTPException(404, "No sample with that name")
    return {"id": sample_id, "name": SAMPLES[sample_id][0], "text": (SAMPLE_DIR / f"{sample_id}.md").read_text(encoding="utf-8")}


# --- Export ---------------------------------------------------------------------------


@app.get("/api/books/{book_id}/export")
def export_book(book_id: str, scope: str = "roadmap", bet: str | None = None, include_sources: bool = False) -> Response:
    from roadmap_underwriter.export import export_page

    book = get_book(book_id)
    try:
        html = export_page(book, scope, bet, include_sources)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    name = _slug(book.project) + ("" if scope == "roadmap" else f"-{bet}") + ("-card" if scope == "card" else "")
    return Response(html, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.html"'})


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


@app.post("/api/import/items")
def import_items(source: str = Body(...), query: str = Body("")) -> dict:
    """Load items from Jira or GitHub so the user can check their horizons before assessing."""
    from roadmap_underwriter.connectors.boards import BoardError

    try:
        if source == "jira":
            from roadmap_underwriter.connectors.jira import JiraConnector, site

            items = JiraConnector().items(query)
            label = f"Jira: {query.strip()[:60]}"
        elif source == "github-project":
            from roadmap_underwriter.connectors.github import GitHubConnector, parse_project

            login, number = parse_project(query)
            items = GitHubConnector().project_items(query)
            label = f"GitHub project {login}/{number}"
        elif source == "github-code":
            from roadmap_underwriter.connectors.github import GitHubConnector

            repo, files = GitHubConnector().repo_code(query)
            return {"source": f"GitHub repository {repo}", "repo": repo, "files": [f.model_dump() for f in files]}
        elif source == "github-repo":
            from roadmap_underwriter.connectors.github import GitHubConnector, parse_repo

            items = GitHubConnector().repo_items(query)
            label = f"GitHub issues {parse_repo(query)}"
        else:
            raise HTTPException(400, "Choose Jira, a GitHub project or a GitHub repository.")
    except BoardError as exc:
        raise HTTPException(400, str(exc)) from None
    if not items:
        raise HTTPException(400, "Nothing open was found there.")
    return {"source": label, "items": [i.model_dump() for i in items]}


@app.post("/api/books/{book_id}/sources")
def add_source(
    book_id: str, source: str = Body(...), query: str = Body(...), label: str = Body(...),
    items: list[dict] | None = Body(None), files: list[dict] | None = Body(None), repo: str = Body(""),
    grouping: str | None = Body(None),
) -> dict:
    """Add a Jira or GitHub source to an existing roadmap, or update one imported before."""
    from roadmap_underwriter.connectors.boards import BoardItem
    from roadmap_underwriter.connectors.github import RepoFile
    from roadmap_underwriter.sources import apply_import

    try:
        board = [BoardItem.model_validate(i) for i in items or []]
        repo_files = [RepoFile.model_validate(f) for f in files or []]
    except Exception:
        raise HTTPException(400, "The imported items couldn't be read. Load them again.") from None

    def change(book):
        result = apply_import(book, source, query, label[:80], items=board, files=repo_files, repo=repo, grouping=grouping)
        return {"change": result.model_dump()}

    return _change_book(book_id, change)


@app.post("/api/settings/test/{service}")
def test_board_service(service: str) -> dict:
    from roadmap_underwriter.connectors.boards import BoardError

    if service == "anthropic":  # this route is matched first, so hand over
        return test_anthropic()
    if service == "claude-code":
        from roadmap_underwriter.llm import claude_code_status

        st = claude_code_status()
        if not st["found"]:
            raise HTTPException(502, "Claude Code isn't installed on this computer, or isn't on your PATH. "
                                     "Install it from claude.com/claude-code, then run `claude` once and sign in.")
        if not st["signed_in"]:
            raise HTTPException(502, "Claude Code is installed but not signed in. Open a terminal, run `claude`, "
                                     "and sign in with your Claude account.")
        how = {"claude.ai": "your Claude account", "oauth_token": "your Claude account"}.get(st["how"] or "", st["how"] or "")
        return {"ok": True, "message": f"Claude Code is ready, signed in with {how}. Nothing was used to check."}
    if service in ("tavily", "brave", "exa"):
        try:
            if service == "tavily":
                from roadmap_underwriter.connectors.tavily import TavilyConnector as C
            elif service == "brave":
                from roadmap_underwriter.connectors.brave import BraveConnector as C
            else:
                from roadmap_underwriter.connectors.exa import ExaConnector as C
            return {"ok": True, "message": C().check() + " That test used one search."}
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from None
    if service not in ("jira", "github"):
        raise HTTPException(404, "Unknown service")
    try:
        if service == "jira":
            from roadmap_underwriter.connectors.jira import JiraConnector

            return {"ok": True, "message": f"Jira accepted the token. Signed in as {JiraConnector().whoami()}."}
        from roadmap_underwriter.connectors.github import GitHubConnector

        return {"ok": True, "message": f"GitHub accepted the token. Signed in as {GitHubConnector().whoami()}."}
    except BoardError as exc:
        raise HTTPException(502, str(exc)) from None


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
