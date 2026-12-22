"""Build the read-only demo site for GitHub Pages.

Writes index.html (in static mode) and demo-book.json to the output folder.
Usage: python scripts/build_site.py [out_dir]
"""

import sys
from pathlib import Path

from roadmap_underwriter.demo import build_demo_book
from roadmap_underwriter.export import static_page


def build(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(static_page({"STATIC_DEMO": True}), encoding="utf-8")
    (out / "demo-book.json").write_text(build_demo_book().model_dump_json(), encoding="utf-8")
    (out / ".nojekyll").write_text("")


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
    build(target)
    print(f"Built demo site in {target}/")
