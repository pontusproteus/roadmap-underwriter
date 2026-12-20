"""Ingest existing artefacts (roadmaps, PRDs, notes) into citable signals.

Each document is split into sections (by Markdown heading, then by paragraph
if a section is long). Every section becomes a `Signal` with a stable id such
as ``doc:roadmap.md#3`` that the underwriter must cite.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from roadmap_underwriter.models import Signal

SUPPORTED = {".md", ".markdown", ".txt", ".pdf"}
MAX_CHARS = 1500
_HEADING = re.compile(r"^#{1,6}\s+(.*)")


def read_text(path: Path) -> str:
    """Read UTF-8, falling back to Windows' default encoding for older files."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def load_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("PDF support needs: pip install 'roadmap-underwriter[pdf]'") from exc
        return "\n\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    return read_text(path)


def split_sections(text: str, max_chars: int = MAX_CHARS) -> list[tuple[str, str]]:
    """Return (heading, body) pairs, keeping each body under max_chars where possible."""
    sections: list[tuple[str, str]] = []
    heading, buf = "", []
    for line in text.splitlines():
        match = _HEADING.match(line)
        if match:
            if "".join(buf).strip():
                sections.append((heading, "\n".join(buf).strip()))
            heading, buf = match.group(1).strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((heading, "\n".join(buf).strip()))

    out: list[tuple[str, str]] = []
    for head, body in sections:
        if len(body) <= max_chars:
            out.append((head, body))
            continue
        chunk = ""
        for para in re.split(r"\n\s*\n", body):
            if chunk and len(chunk) + len(para) > max_chars:
                out.append((head, chunk.strip()))
                chunk = ""
            chunk += para + "\n\n"
        if chunk.strip():
            out.append((head, chunk.strip()))
    return out


def _files(paths: Iterable[str | Path]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob("*") if f.suffix.lower() in SUPPORTED)
        elif p.suffix.lower() in SUPPORTED:
            files.append(p)
        else:
            raise ValueError(f"Unsupported file type: {p}")
    return files


def ingest(paths: Iterable[str | Path]) -> list[Signal]:
    signals: list[Signal] = []
    seen: set[str] = set()
    for f in _files(paths):
        observed = datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc)
        for i, (head, body) in enumerate(split_sections(load_text(f)), start=1):
            sid = f"doc:{f.name}#{i}"
            n = 2
            while sid in seen:  # same file name in two folders
                sid = f"doc:{f.name}({n})#{i}"
                n += 1
            seen.add(sid)
            signals.append(
                Signal(
                    id=sid,
                    source="document",
                    title=f"{f.name} — {head}" if head else f.name,
                    url=str(f),
                    excerpt=body,
                    observed_at=observed,
                )
            )
    return signals
