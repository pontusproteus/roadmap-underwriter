"""Start from an idea: turn a short brief into a document the assessment reads and cites."""

from __future__ import annotations

FIELDS = [
    ("idea", "The idea"),
    ("who", "Who has the problem"),
    ("today", "How they cope today"),
    ("believe", "What we believe"),
    ("unsure", "What we're unsure about"),
]


def idea_markdown(project: str, answers: dict[str, str]) -> str:
    if not (answers.get("idea") or "").strip():
        raise ValueError("Describe the idea.")
    parts = [f"# {project}: idea brief", "", "A new product idea. There is no roadmap yet.", ""]
    for key, heading in FIELDS:
        text = (answers.get(key) or "").strip()[:4000]
        if text:
            parts += [f"## {heading}", "", text, ""]
    return "\n".join(parts).strip() + "\n"
