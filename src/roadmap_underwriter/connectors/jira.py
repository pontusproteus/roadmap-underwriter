"""Read issues from Jira Cloud as roadmap items. Read-only.

Needs JIRA_SITE (https://your-team.atlassian.net), JIRA_EMAIL and JIRA_API_TOKEN
(https://id.atlassian.com/manage-profile/security/api-tokens).

Both kinds of Atlassian API token work. A classic token is accepted at the site's
own address. A token with scopes is only accepted through Atlassian's gateway,
https://api.atlassian.com/ex/jira/<cloudId>, so when the site refuses the token
the connector looks up the site's cloud id and tries the gateway instead.
"""

from __future__ import annotations

import os
import re

import httpx

from roadmap_underwriter.connectors.boards import MAX_ITEMS, BoardItem, BoardError, guess_horizon, http_error

HINT = "Check your Jira site, email and API token in Settings."
GATEWAY = "https://api.atlassian.com/ex/jira"
FIELDS = "summary,status,description,comment,labels,issuetype,parent"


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
        self.base = site()       # for links people open
        self.api = self.base     # where requests go; switches to the gateway for scoped tokens
        self.client = client or httpx.Client(timeout=30)
        self.auth = (os.environ["JIRA_EMAIL"], os.environ["JIRA_API_TOKEN"])

    def _request(self, path: str, params: dict | None) -> httpx.Response:
        try:
            return self.client.get(f"{self.api}{path}", params=params, auth=self.auth, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise BoardError(f"Couldn't reach {self.base}. Check the Jira site in Settings and your connection.") from exc

    def _cloud_id(self) -> str | None:
        try:
            r = self.client.get(f"{self.base}/_edge/tenant_info", headers={"Accept": "application/json"})
            return r.json().get("cloudId") if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None

    def _get(self, path: str, params: dict | None = None) -> dict:
        r = self._request(path, params)
        if r.status_code == 401 and self.api == self.base:  # maybe a token with scopes: try the gateway
            cloud_id = self._cloud_id()
            if cloud_id:
                self.api = f"{GATEWAY}/{cloud_id}"
                r = self._request(path, params)
                if r.status_code in (401, 403):
                    raise BoardError(
                        "Jira didn't accept this email and token. Check that the email is the one you sign in to Atlassian "
                        "with, and that the token was copied in full (it's long and starts with ATATT) while signed in to "
                        "that same account. Tokens expire, so a new one may be needed. If it's a token with scopes, it also "
                        "needs read:jira-work and read:jira-user."
                    )
        if r.status_code == 400:
            messages = (r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("errorMessages") or []
            raise BoardError("Jira couldn't run that search: " + ("; ".join(messages) or "check the project key or JQL."))
        if r.status_code >= 400:
            raise http_error("Jira", r.status_code, HINT)
        return r.json()

    def post_comment(self, key: str, text: str) -> str:
        """Add a comment to an issue. Returns the issue's address."""
        from roadmap_underwriter.jira_post import to_adf

        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,19}-\d+", key):
            raise BoardError("That doesn't look like a Jira issue key, such as KAN-12.")
        self._get("/rest/api/3/myself")  # settles which address the token works at (site or gateway)
        try:
            r = self.client.post(f"{self.api}/rest/api/3/issue/{key}/comment", json={"body": to_adf(text)},
                                 auth=self.auth, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise BoardError(f"Couldn't reach {self.base}. Check your connection.") from exc
        if r.status_code == 403:
            raise BoardError(f"Your Jira token can't comment on {key}. A token with scopes needs write:jira-work.")
        if r.status_code >= 400:
            raise http_error("Jira", r.status_code, HINT)
        return f"{self.base}/browse/{key}"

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
                parent = f.get("parent") or {}
                items.append(BoardItem(
                    kind=(f.get("issuetype") or {}).get("name", ""), parent=parent.get("key", ""),
                    parent_title=(parent.get("fields") or {}).get("summary", ""),
                    key=issue["key"], title=f.get("summary") or issue["key"], column=status,
                    description=adf_to_text(f.get("description")).strip(), comments=comments, labels=labels,
                    url=f"{self.base}/browse/{issue['key']}", horizon=guess_horizon(status, labels),
                ))
            token = page.get("nextPageToken")
            if not token or page.get("isLast", True):
                break
        return items
