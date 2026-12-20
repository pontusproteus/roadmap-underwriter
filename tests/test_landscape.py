from datetime import datetime, timezone

from roadmap_underwriter.connectors.tavily import signals_from_results
from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.landscape import map_competitors

NOW = datetime(2027, 1, 5, tzinfo=timezone.utc)
PAGES = [
    {"title": "Invoicr", "url": "https://invoicr.example", "content": "Invoicr adds Pay by bank to every invoice, free on all plans."},
    {"title": "Chaser", "url": "https://chaser.example", "content": "Chaser sends automatic payment reminders for overdue invoices."},
]
IDS = [s.id for s in signals_from_results(PAGES)]


def search(query, max_results):
    search.calls.append(query)
    return signals_from_results(PAGES, NOW)[:max_results]


def run(analysis, queries=("q1", "q2")):
    search.calls = []
    book = build_demo_book(with_web_check=False)
    competitors = map_competitors(book, RecordedLLM({"queries": list(queries)}, analysis), search, now=NOW)
    return book, competitors


def test_keeps_only_quoted_competitors_and_verified_overlaps():
    analysis = {
        "competitors": [
            {"name": "Invoicr", "url": "https://invoicr.example", "summary": "Invoicing app", "signal_id": IDS[0],
             "quote": "adds Pay by bank to every invoice", "overlaps": [
                 {"bet_id": "bet-1", "degree": "Direct", "signal_id": IDS[0], "quote": "adds Pay by bank to every invoice", "rationale": "same feature"},
                 {"bet_id": "bet-1", "degree": "partial", "signal_id": IDS[0], "quote": "not on the page", "rationale": "x"},
                 {"bet_id": "bet-99", "degree": "direct", "signal_id": IDS[0], "quote": "free on all plans", "rationale": "unknown bet"},
             ]},
            {"name": "Invoicr", "url": "", "summary": "duplicate", "signal_id": IDS[0], "quote": "free on all plans", "overlaps": []},
            {"name": "GhostCo", "url": "https://ghost.example", "summary": "made up", "signal_id": IDS[1], "quote": "GhostCo leads the market", "overlaps": []},
            {"name": "Chaser", "url": "https://chaser.example", "summary": "Reminders", "signal_id": IDS[1],
             "quote": "sends automatic payment reminders", "overlaps": []},
        ],
        "positioning": [
            {"bet_id": "bet-1", "advantage": "Unclear [web:none]", "exposure": f"Invoicr already ships it [{IDS[0]}]."},
            {"bet_id": "bet-99", "advantage": "x", "exposure": "y"},
        ],
    }
    book, competitors = run(analysis)

    assert [c.name for c in competitors] == ["Invoicr", "Chaser"]  # duplicate and unquotable dropped
    assert [(o.bet_id, o.degree) for o in competitors[0].overlaps] == [("bet-1", "direct")]
    assert [p.bet_id for p in book.positioning] == ["bet-1"]
    assert set(IDS) <= {s.id for s in book.signals}
    assert book.competitors_mapped == NOW
    assert search.calls == ["q1", "q2"]


def test_mapping_again_replaces_the_old_map():
    first = {"competitors": [{"name": "Chaser", "url": "", "summary": "s", "signal_id": IDS[1],
                              "quote": "sends automatic payment reminders", "overlaps": []}], "positioning": []}
    book, _ = run(first)
    map_competitors(book, RecordedLLM({"queries": ["q"]}, {"competitors": [], "positioning": []}), search, now=NOW)
    assert book.competitors == [] and book.positioning == []


def test_no_results_means_an_empty_map():
    search_nothing = lambda q, n: []  # noqa: E731
    book = build_demo_book(with_web_check=False)
    assert map_competitors(book, RecordedLLM({"queries": ["q"]}), search_nothing, now=NOW) == []
    assert book.competitors_mapped == NOW


def test_demo_has_a_competitor_map():
    book = build_demo_book()
    names = [c.name for c in book.competitors]
    assert "Invoicr" in names and len(names) >= 2
    assert all(c.url.startswith("https://example.") for c in book.competitors)
    assert {p.bet_id for p in book.positioning} == {b.id for b in book.bets}
