import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

PAGE = Path(__file__).parents[1] / "src" / "roadmap_underwriter" / "web" / "static" / "index.html"


def script() -> str:
    return re.search(r"<script>\n(.*)</script>", PAGE.read_text(encoding="utf-8"), re.S).group(1)


def test_no_name_is_declared_twice_at_the_top_level():
    # A repeated top-level const, let or function stops the whole page from loading.
    names = re.findall(r"^(?:const|let|var|async function|function)\s+([A-Za-z_$][\w$]*)", script(), re.M)
    dupes = [n for n, c in Counter(names).items() if c > 1]
    assert not dupes, f"declared more than once: {dupes}"


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_script_parses(tmp_path):
    path = tmp_path / "page.js"
    path.write_text(script(), encoding="utf-8")
    result = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
