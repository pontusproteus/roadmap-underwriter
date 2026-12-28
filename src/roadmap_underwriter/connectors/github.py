"""Read roadmap items from GitHub: a project board, or a repository's open issues. Read-only.

A project board (GitHub Projects) needs a token with read access to projects
(GITHUB_TOKEN). A public repository's issues can be read without one, though
GitHub limits unauthenticated requests to 60 an hour, so without a token issue
comments aren't read.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

import httpx
from pydantic import BaseModel

from roadmap_underwriter.connectors.boards import MAX_ITEMS, BoardItem, BoardError, guess_horizon, http_error

API = "https://api.github.com"
HINT = "Check your GitHub token in Settings."

_PROJECT_ITEMS = """
query($login: String!, $number: Int!, $after: String) {
  %s(login: $login) {
    projectV2(number: $number) {
      title
      items(first: 50, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          isArchived
          status: fieldValueByName(name: "Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
          content {
            __typename
            ... on DraftIssue { title body }
            ... on Issue { title body url number state repository { name }
              labels(first: 10) { nodes { name } }
              comments(last: 5) { nodes { body } } }
            ... on PullRequest { title body url number state repository { name }
              labels(first: 10) { nodes { name } } }
          }
        }
      }
    }
  }
}"""


def token() -> str:
    return os.environ.get("GITHUB_TOKEN", "").strip()


def parse_project(ref: str) -> tuple[str, int]:
    """Accepts a project URL, or owner/number."""
    ref = ref.strip()
    m = re.search(r"github\.com/(?:orgs|users)/([^/]+)/projects/(\d+)", ref) or re.fullmatch(r"([\w.-]+)\s*/\s*(\d+)", ref)
    if not m:
        raise BoardError("Paste the project's address, like https://github.com/orgs/acme/projects/3, or write acme/3.")
    return m.group(1), int(m.group(2))


def parse_repo(ref: str) -> str:
    ref = ref.strip().removesuffix(".git")
    m = re.search(r"github\.com/([\w.-]+/[\w.-]+)", ref) or re.fullmatch(r"([\w.-]+/[\w.-]+)", ref)
    if not m:
        raise BoardError("Enter the repository as owner/name, like acme/invoicing, or paste its address.")
    return m.group(1)


class GitHubConnector:  # repo_code is added below, from _RepoMixin
    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(timeout=30)
        self.headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token():
            self.headers["Authorization"] = f"Bearer {token()}"

    def _send(self, method: str, url: str, headers: dict | None = None, **kw) -> httpx.Response:
        try:
            r = self.client.request(method, url, headers={**self.headers, **(headers or {})}, **kw)
        except httpx.HTTPError as exc:
            raise BoardError("Couldn't reach GitHub. Check your connection and try again.") from exc
        if r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0":
            raise BoardError("GitHub's limit for requests without a token is used up. Add a GitHub token in Settings, or wait an hour.")
        if r.status_code >= 400:
            raise http_error("GitHub", r.status_code, HINT)
        return r

    def whoami(self) -> str:
        if not token():
            raise BoardError("Add a GitHub token first.")
        return self._send("GET", f"{API}/user").json().get("login", "you")

    # --- Repository issues ---------------------------------------------------------------

    def repo_items(self, ref: str) -> list[BoardItem]:
        repo = parse_repo(ref)
        items: list[BoardItem] = []
        url, params = f"{API}/repos/{repo}/issues", {"state": "open", "per_page": 50, "sort": "created", "direction": "asc"}
        while url and len(items) < MAX_ITEMS:
            r = self._send("GET", url, params=params)
            params = None  # the next link carries them
            for issue in r.json():
                if "pull_request" in issue:  # the issues API includes pull requests
                    continue
                labels = [lab["name"] for lab in issue.get("labels", [])]
                column = (issue.get("milestone") or {}).get("title") or ", ".join(labels)
                comments = []
                # Comments cost one request per issue; without a token GitHub allows only 60 an hour.
                if issue.get("comments") and token():
                    comments = [c.get("body", "") for c in self._send("GET", issue["comments_url"], params={"per_page": 5}).json()]
                items.append(BoardItem(
                    key=f"#{issue['number']}", title=issue["title"], column=column, description=issue.get("body") or "",
                    comments=comments, labels=labels, url=issue["html_url"], horizon=guess_horizon(column, labels),
                ))
                if len(items) >= MAX_ITEMS:
                    break
            url = r.links.get("next", {}).get("url")
        return items

    # --- Project boards ------------------------------------------------------------------

    def project_items(self, ref: str) -> list[BoardItem]:
        if not token():
            raise BoardError("Reading a GitHub project board needs a token. Add one in Settings.")
        login, number = parse_project(ref)
        project = None
        for owner_kind in ("organization", "user"):
            data = self._graphql(_PROJECT_ITEMS % owner_kind, {"login": login, "number": number, "after": None}, quiet=True)
            project = ((data or {}).get(owner_kind) or {}).get("projectV2")
            if project:
                break
        if not project:
            raise BoardError(f"Couldn't find project {number} for {login}. Check the address, and that your token can read projects.")

        items: list[BoardItem] = []
        while True:
            page = project["items"]
            for node in page["nodes"]:
                content = node.get("content") or {}
                if node.get("isArchived") or not content.get("title") or content.get("state") in ("CLOSED", "MERGED"):
                    continue
                status = (node.get("status") or {}).get("name", "")
                labels = [lab["name"] for lab in (content.get("labels") or {}).get("nodes", [])]
                number_ = content.get("number")
                key = f"{content['repository']['name']}#{number_}" if number_ else f"Draft {len(items) + 1}"
                items.append(BoardItem(
                    key=key, title=content["title"], column=status, description=content.get("body") or "",
                    comments=[c.get("body", "") for c in (content.get("comments") or {}).get("nodes", [])],
                    labels=labels, url=content.get("url") or "", horizon=guess_horizon(status, labels),
                ))
            if not page["pageInfo"]["hasNextPage"] or len(items) >= MAX_ITEMS:
                break
            data = self._graphql(_PROJECT_ITEMS % owner_kind, {"login": login, "number": number, "after": page["pageInfo"]["endCursor"]})
            project = data[owner_kind]["projectV2"]
        return items[:MAX_ITEMS]

    def _graphql(self, query: str, variables: dict, quiet: bool = False) -> dict | None:
        body = self._send("POST", f"{API}/graphql", json={"query": query, "variables": variables}).json()
        errors = body.get("errors") or []
        if errors:
            if quiet and all(e.get("type") == "NOT_FOUND" for e in errors):
                return None
            if any("scope" in (e.get("message") or "").lower() or e.get("type") == "INSUFFICIENT_SCOPES" for e in errors):
                raise BoardError("Your GitHub token can't read projects. Give it the read:project scope (or Projects read access) and try again.")
            raise BoardError("GitHub couldn't load that project: " + "; ".join(e.get("message", "") for e in errors)[:300])
        return body.get("data")


# --- A repository's docs, structure and recent activity --------------------------------------
#
# Not the source code: it's large, mostly irrelevant to roadmap bets, and some teams won't want
# it to leave their computer. The docs hold the reasoning; the structure and activity show what
# exists and how fast it's moving.

DOC_LIMIT = 25            # files
DOC_MAX_BYTES = 60_000    # per file; longer files are cut
DOC_BUDGET = 120_000      # characters ticked by default; files past it start unticked
_DOC_DIRS = ("docs/", "doc/", "adr/", "adrs/", "decisions/", "rfcs/", "design/")
_SKIP = re.compile(r"(^|/)(license|licence|code_of_conduct|security|contributing|funding)[\w.-]*$|(^|/)(node_modules|vendor|\.github)/", re.I)


class RepoFile(BaseModel):
    path: str
    size: int
    url: str = ""
    text: str = ""
    include: bool = True
    kind: str = "doc"         # doc, or summary for the structure-and-activity section


def is_doc(path: str) -> bool:
    if _SKIP.search(path) or not re.search(r"\.(md|markdown|rst|txt)$", path, re.I):
        return False
    if "/" not in path:  # top-level prose, not config such as requirements.txt
        return bool(re.search(r"\.(md|markdown|rst)$", path, re.I))
    return path.lower().startswith(_DOC_DIRS)


def _doc_rank(path: str) -> tuple:
    p = path.lower()
    return (not p.startswith("readme"), "decision" not in p and "adr" not in p, not p.startswith("changelog"), p.count("/"), p)


def summarise_tree(blobs: list[dict], languages: dict[str, int]) -> str:
    tops: dict[str, list[int]] = {}
    for b in blobs:
        top = b["path"].split("/", 1)[0] if "/" in b["path"] else "(top level)"
        tops.setdefault(top, []).append(b.get("size", 0))
    tests = sum(1 for b in blobs if re.search(r"(^|/)(tests?|spec|__tests__)/|(_test|\.test|\.spec)\.", b["path"]))
    lines = [f"{len(blobs)} files in total, of which {tests} look like tests."]
    for top, sizes in sorted(tops.items(), key=lambda kv: -sum(kv[1]))[:15]:
        lines.append(f"- {top}: {len(sizes)} files, {sum(sizes) // 1024} KB")
    if languages:
        total = sum(languages.values()) or 1
        lines.append("Languages: " + ", ".join(f"{k} {v * 100 // total}%" for k, v in sorted(languages.items(), key=lambda kv: -kv[1])[:6]) + ".")
    return "\n".join(lines)


class _RepoMixin:
    def repo_code(self, ref: str, now: datetime | None = None) -> tuple[str, list[RepoFile]]:
        """Return the repository's name and its readable parts, each of which the user can leave out."""
        repo = parse_repo(ref)
        now = now or datetime.now(timezone.utc)
        info = self._send("GET", f"{API}/repos/{repo}").json()
        branch = info.get("default_branch", "main")
        tree = self._send("GET", f"{API}/repos/{repo}/git/trees/{branch}", params={"recursive": "1"}).json()
        blobs = [b for b in tree.get("tree", []) if b.get("type") == "blob"]
        languages = self._send("GET", f"{API}/repos/{repo}/languages").json()

        files: list[RepoFile] = []
        for b in sorted((b for b in blobs if is_doc(b["path"])), key=lambda b: _doc_rank(b["path"]))[:DOC_LIMIT]:
            r = self._send("GET", f"{API}/repos/{repo}/contents/{b['path']}", params={"ref": branch},
                           headers={"Accept": "application/vnd.github.raw+json"})
            text = r.text
            if len(text.encode()) > DOC_MAX_BYTES:
                text = text.encode()[:DOC_MAX_BYTES].decode(errors="ignore").rsplit("\n", 1)[0] + "\n\n[Cut here: the file is longer.]"
            files.append(RepoFile(path=b["path"], size=b.get("size", 0), text=text,
                                  url=f"https://github.com/{repo}/blob/{branch}/{b['path']}"))

        since = now - timedelta(days=90)
        commits = self._send("GET", f"{API}/repos/{repo}/commits", params={"since": since.isoformat(), "per_page": 100}).json()
        pulls = self._send("GET", f"{API}/repos/{repo}/pulls", params={"state": "closed", "sort": "updated", "direction": "desc", "per_page": 30}).json()
        merged = [p for p in pulls if p.get("merged_at")]

        activity = [
            f"Read from github.com/{repo} on {now:%d %b %Y}.",
            f"Description: {info['description']}" if info.get("description") else "",
            f"Created {info.get('created_at', '')[:10]}; last pushed {info.get('pushed_at', '')[:10]}; {info.get('open_issues_count', 0)} open issues and pull requests.",
            "",
            "Structure:",
            summarise_tree(blobs, languages),
            "",
            f"Commits in the last 90 days: {len(commits)}{' or more' if len(commits) == 100 else ''}.",
            *[f"- {c['commit']['author']['date'][:10]}: {c['commit']['message'].splitlines()[0][:120]}" for c in commits[:25]],
        ]
        if merged:
            activity += ["", f"Recently merged pull requests ({len(merged)}):",
                         *[f"- {p['merged_at'][:10]}: {p['title'][:120]}" for p in merged[:15]]]
        budget = DOC_BUDGET
        for f in files:  # in order of usefulness, so the README and decision records come first
            f.include = len(f.text) <= budget
            budget -= len(f.text) if f.include else 0
        files.append(RepoFile(path="Structure and recent activity", size=0, kind="summary",
                              url=f"https://github.com/{repo}", text="\n".join(l for l in activity if l is not None)))
        return repo, files


GitHubConnector.repo_code = _RepoMixin.repo_code


# --- Reading selected source files, for Check the code --------------------------------------

CODE_FILE_MAX = 12_000    # characters read per file
_NOT_CODE = re.compile(
    r"(^|/)(node_modules|vendor|dist|build|\.git|__pycache__|\.venv|venv)/|"
    r"\.(png|jpe?g|gif|svg|ico|pdf|zip|gz|lock|min\.js|map|woff2?|ttf|mp4|mov|bin|exe|dll|so)$|"
    r"(^|/)(package-lock\.json|yarn\.lock|poetry\.lock|pnpm-lock\.yaml|Cargo\.lock)$|"
    # never offer anything that might hold a secret, even an example of one
    r"(^|/)\.env(\.[\w-]+)?$|(^|/)(id_rsa|id_ed25519)[^/]*$|\.(pem|key|p12|pfx|keystore)$|(^|/)[^/]*(secret|credential|password)[^/]*$",
    re.I)


class RepoCode:
    """Lists a repository's files and reads the few that Check the code asks for."""

    def __init__(self, ref: str, connector: GitHubConnector | None = None) -> None:
        self.repo = parse_repo(ref)
        self.gh = connector or GitHubConnector()
        self._tree: list[dict] | None = None
        self.branch = "main"

    def tree(self) -> list[dict]:
        if self._tree is None:
            info = self.gh._send("GET", f"{API}/repos/{self.repo}").json()
            self.branch = info.get("default_branch", "main")
            data = self.gh._send("GET", f"{API}/repos/{self.repo}/git/trees/{self.branch}", params={"recursive": "1"}).json()
            self._tree = [b for b in data.get("tree", []) if b.get("type") == "blob" and not _NOT_CODE.search(b["path"])]
        return self._tree

    def search(self, term: str, limit: int = 3) -> list[str]:
        """GitHub's code search needs a token; without one, match the term against file paths."""
        paths = {b["path"] for b in self.tree()}
        if token():
            try:
                r = self.gh._send("GET", f"{API}/search/code", params={"q": f"{term} repo:{self.repo}", "per_page": limit})
                return [i["path"] for i in r.json().get("items", []) if i.get("path") in paths][:limit]
            except BoardError:
                pass  # code search is rate-limited separately; fall back to paths
        words = [w for w in re.split(r"\W+", term.lower()) if len(w) > 2]
        scored = sorted(((sum(w in p.lower() for w in words), p) for p in paths), reverse=True)
        return [p for n, p in scored if n][:limit]

    def read(self, path: str) -> str:
        r = self.gh._send("GET", f"{API}/repos/{self.repo}/contents/{path}", params={"ref": self.branch},
                          headers={"Accept": "application/vnd.github.raw+json"})
        text = r.text
        return text if len(text) <= CODE_FILE_MAX else text[:CODE_FILE_MAX].rsplit("\n", 1)[0] + "\n[Cut here: the file is longer.]"

    def url(self, path: str) -> str:
        return f"https://github.com/{self.repo}/blob/{self.branch}/{path}"
