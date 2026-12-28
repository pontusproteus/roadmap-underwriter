"""Read issues from Jira Cloud as roadmap items. Read-only.

Needs JIRA_SITE (https://your-team.atlassian.net), JIRA_EMAIL and JIRA_API_TOKEN
(https://id.atlassian.com/manage-profile/security/api-tokens).
"""

from __future__ import annotations

import os
import re

import httpx

from roadmap_underwriter.connectors.boards import MAX_ITEMS, BoardItem, BoardError, guess_horizon, http_error

HINT = "Check your Jira site, email and API token in Settings."
FIELDS = "summary,status,description,comment,labels,issuetype"


def adf_to_text(node) -> str:
    """Jira Cloud returns descriptions and comments as Atlassian Document Format; keep the words."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(adf_to_text(n) for n in node)
    kind = node.get("type")
    if kind == "text":
        return node.get("text", "")
    if kind == "hardBreak":
        return "\n"
    if kind in ("mention", "emoji"):
        return node.get("attrs", {}).get("text", "")
    if kind == "inlineCard":
        return node.get("attrs", {}).get("url", "")
    inner = adf_to_text(node.get("content", []))
    if kind == "listItem":
        return "- " + inner.strip() + "\n"
    if kind in ("paragraph", "heading", "blockquote", "codeBlock", "bulletList", "orderedList", "table", "tableRow", "panel"):
        return inner.rstrip() + "\n\n" if kind not in ("bulletList", "orderedList") else inner + "\n"
    return inner


def site() -> str:
    value = os.environ.get("JIRA_SITE", "").strip().rstrip("/")
    if value and not value.startswith("https://"):
        value = "https://" + value.removeprefix("http://")
    return value


def configured() -> bool:
    return bool(site() and os.environ.get("JIRA_EMAIL") and os.environ.get("JIRA_API_TOKEN"))


def jql_for(query: str) -> str:
    """A bare project key means its open issues in board order; anything else is taken as JQL."""
    query = query.strip()
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,19}", query):
        return f"project = {query.upper()} AND statusCategory != Done ORDER BY Rank ASC"
    return query


class JiraConnector:
    def __init__(self, client: httpx.Client | None = None) -> None:
        if not configured():
            raise BoardError("Add your Jira site, email and API token in Settings to import from Jira.")
        self.base = site()
        self.client = client or httpx.Client(timeout=30)
        self.auth = (os.environ["JIRA_EMAIL"], os.environ["JIRA_API_TOKEN"])

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            r = self.client.get(f"{self.base}{path}", params=params, auth=self.auth, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise BoardError(f"Couldn't reach {self.base}. Check the Jira site in Settings and your connection.") from exc
        if r.status_code == 400:
            messages = (r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("errorMessages") or []
            raise BoardError("Jira couldn't run that search: " + ("; ".join(messages) or "check the project key or JQL."))
        if r.status_code >= 400:
            raise http_error("Jira", r.status_code, HINT)
        return r.json()

    def whoami(self) -> str:
        me = self._get("/rest/api/3/myself")
        return me.get("displayName") or me.get("emailAddress") or "you"

    def items(self, query: str) -> list[BoardItem]:
        if not query.strip():
            raise BoardError("Enter a Jira project key, such as PAY, or a JQL search.")
        items: list[BoardItem] = []
        token = None
        while len(items) < MAX_ITEMS:
            params = {"jql": jql_for(query), "fields": FIELDS, "maxResults": min(50, MAX_ITEMS - len(items))}
            if token:
                params["nextPageToken"] = token
            page = self._get("/rest/api/3/search/jql", params)
            for issue in page.get("issues", []):
                f = issue.get("fields", {})
                status = (f.get("status") or {}).get("name", "")
                labels = f.get("labels") or []
                comments = [adf_to_text(c.get("body")).strip() for c in (f.get("comment") or {}).get("comments", [])]
                items.append(BoardItem(
                    key=issue["key"], title=f.get("summary") or issue["key"], column=status,
                    description=adf_to_text(f.get("description")).strip(), comments=comments, labels=labels,
                    url=f"{self.base}/browse/{issue['key']}", horizon=guess_horizon(status, labels),
                ))
            token = page.get("nextPageToken")
            if not token or page.get("isLast", True):
                break
        return items
