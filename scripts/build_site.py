"""Build the read-only demo site for GitHub Pages.

Writes index.html (in static mode) and demo-book.json to the output folder.
Usage: python scripts/build_site.py [out_dir]
"""

import sys
from pathlib import Path

from roadmap_underwriter.demo import build_demo_book

STATIC_INDEX = Path(__file__).parents[1] / "src" / "roadmap_underwriter" / "web" / "static" / "index.html"
MARKER = "<script>\nconst $ ="


def build(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    html = STATIC_INDEX.read_text()
    if MARKER not in html:
        raise SystemExit("index.html changed: update MARKER in build_site.py")
    html = html.replace(MARKER, "<script>window.STATIC_DEMO = true;</script>\n" + MARKER, 1)
    (out / "index.html").write_text(html)
    (out / "demo-book.json").write_text(build_demo_book().model_dump_json())
    (out / ".nojekyll").write_text("")


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
    build(target)
    print(f"Built demo site in {target}/")
