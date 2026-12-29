"""Tickets into bets: an epic and its tickets are one roadmap item, and bets list their tickets."""

from datetime import datetime, timezone

from roadmap_underwriter.connectors.boards import BoardItem, apply_level, items_to_markdown
from roadmap_underwriter.models import Signal
from roadmap_underwriter.underwriter import pick_tickets, ticket_keys

ITEMS = [
    BoardItem(key="KAN-1", title="Payment links", kind="Epic", horizon="now", description="Pay from the invoice."),
    BoardItem(key="KAN-2", title="Link generator", kind="Story", parent="KAN-1", parent_title="Payment links", horizon="later"),
    BoardItem(key="KAN-3", title="Fix rounding", kind="Bug", parent="KAN-1", parent_title="Payment links"),
    BoardItem(key="KAN-5", title="Chaser emails", kind="Story", parent="KAN-9", parent_title="AI chasers", horizon="next"),
    BoardItem(key="KAN-6", title="Settings page", kind="Task", horizon="later"),
]


def test_epic_and_its_tickets_are_one_section():
    md = items_to_markdown("Ledgerly", "Jira: KAN", ITEMS)
    assert md.count("### ") == 3, "epic KAN-1, the gathered KAN-9, and the loose KAN-6"
    now = md.split("\n## Now")[1].split("\n## ")[0]
    assert "### KAN-1: Payment links" in now and "- KAN-2: Link generator" in now, "a ticket goes where its epic goes"
    assert "### KAN-9: AI chasers" in md.split("## Next")[1], "an epic that wasn't imported is gathered from its tickets"
    assert "### KAN-6: Settings page" in md.split("## Later")[1]
    assert "tickets inside it listed as its parts" in md


def test_separate_and_levels():
    md = items_to_markdown("Ledgerly", "Jira: KAN", ITEMS, "separate")
    assert md.count("### ") == 5 and "Each item below is one roadmap item" in md
    assert [i.key for i in apply_level(ITEMS, "epics-only")] == ["KAN-1"]
    assert "KAN-3" not in [i.key for i in apply_level(ITEMS, "epics", skip_small=True)]
    # boards with no structure (GitHub issues) read as before
    plain = [BoardItem(key="#3", title="Export", horizon="now")]
    assert "Each item below is one roadmap item" in items_to_markdown("x", "GitHub", plain)


def test_bets_only_keep_ticket_keys_that_were_imported():
    md = items_to_markdown("Ledgerly", "Jira: KAN", ITEMS)
    sig = Signal(id="doc:jira-kan.md#2", source="document", title="KAN-1: Payment links", excerpt=md,
                 observed_at=datetime.now(timezone.utc))
    known = ticket_keys([sig])
    assert {"KAN-1", "KAN-2", "KAN-9", "KAN-6"} <= known
    assert pick_tickets({"tickets": ["KAN-1", "KAN-2", "KAN-1", "KAN-404", " KAN-6 "]}, known) == ["KAN-1", "KAN-2", "KAN-6"]
    assert pick_tickets({}, known) == []


def test_jira_reads_type_and_parent():
    import httpx

    from roadmap_underwriter.connectors import jira

    issue = {"key": "KAN-2", "fields": {"summary": "Link generator", "status": {"name": "To Do"},
                                         "issuetype": {"name": "Story"},
                                         "parent": {"key": "KAN-1", "fields": {"summary": "Payment links"}}}}

    def handler(request):
        assert "parent" in request.url.params["fields"]
        return httpx.Response(200, json={"issues": [issue], "isLast": True})

    client = jira.JiraConnector.__new__(jira.JiraConnector)
    client.base = "https://x.atlassian.net"
    client._get = lambda path, params=None: handler(httpx.Request("GET", "https://x/" + path, params=params)).json()
    [item] = client.items("KAN")
    assert (item.kind, item.parent, item.parent_title) == ("Story", "KAN-1", "Payment links")
