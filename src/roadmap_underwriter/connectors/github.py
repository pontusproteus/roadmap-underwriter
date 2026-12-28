"""Read roadmap items from GitHub: a project board, or a repository's open issues. Read-only.

A project board (GitHub Projects) needs a token with read access to projects
(GITHUB_TOKEN). A public repository's issues can be read without one, though
GitHub limits unauthenticated requests to 60 an hour, so without a token issue
comments aren't read.
"""

from __future__ import annotations

import os
import re

import httpx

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


class GitHubConnector:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(timeout=30)
        self.headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token():
            self.headers["Authorization"] = f"Bearer {token()}"

    def _send(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            r = self.client.request(method, url, headers=self.headers, **kw)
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
