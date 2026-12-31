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


def test_category_searches_come_first_and_duplicates_are_skipped():
    search.calls = []
    book = build_demo_book(with_web_check=False)
    plan = {"category": "roadmap software", "queries": ["Roadmap software alternatives", "evidence roadmap tool"]}
    map_competitors(book, RecordedLLM(plan, {"competitors": [], "positioning": []}), search, now=NOW)
    assert search.calls == ["best roadmap software", "roadmap software alternatives", "evidence roadmap tool"]


def test_websites_must_appear_in_results_and_vendor_pages_are_labelled():
    listicle = {"title": "Best tools, by Compttr", "url": "https://compttr.com/blog/best",
                "content": "Compttr finds feature gaps. Crayon tracks competitors across the web."}
    own = {"title": "Rock-n-Roll", "url": "https://www.rocknroll.dev/l/ai", "content": "Rock-n-Roll analyses your competitive landscape."}
    pages = [listicle, own]
    ids = {p["url"]: s.id for p, s in zip(pages, signals_from_results(pages))}

    def search_pages(q, n):
        return signals_from_results(pages, NOW)

    def comp(name, website, url, quote):
        return {"name": name, "website": website, "summary": "s", "signal_id": ids[url], "quote": quote, "overlaps": []}

    analysis = {"competitors": [
        comp("Compttr", "compttr.com", listicle["url"], "Compttr finds feature gaps."),
        comp("Crayon", "https://crayon.co", listicle["url"], "Crayon tracks competitors across the web."),
        comp("Rock-n-Roll", "", own["url"], "analyses your competitive landscape"),
    ], "positioning": []}
    analysis["competitors"][0].update(customer="product marketing teams", customer_match="adjacent", pricing="from $49/month",
                                      maturity="growing")
    analysis["competitors"][1].update(customer_match="nearby", maturity="huge")  # not allowed values are dropped
    book = build_demo_book(with_web_check=False)
    got = {c.name: c for c in map_competitors(book, RecordedLLM({"queries": ["q"]}, analysis), search_pages, now=NOW)}

    assert got["Compttr"].url == "https://compttr.com" and got["Compttr"].evidence_from == "own"
    assert got["Crayon"].url is None  # crayon.co never appeared in the results
    assert (got["Crayon"].evidence_from, got["Crayon"].evidence_publisher) == ("competitor", "Compttr")
    assert got["Rock-n-Roll"].evidence_from == "own"
    c = got["Compttr"]
    assert (c.customer, c.customer_match, c.pricing, c.maturity) == ("product marketing teams", "adjacent", "from $49/month", "growing")
    assert (got["Crayon"].customer_match, got["Crayon"].maturity) == ("", "")


def test_older_maps_are_relabelled_and_article_links_cleared():
    from roadmap_underwriter.landscape import attribute_sources
    from roadmap_underwriter.models import Competitor

    pages = [
        {"title": "Perspective blog", "url": "https://www.getperspective.ai/blog/best-tools", "content": "Sprig runs surveys. Perspective AI runs interviews."},
        {"title": "Review site", "url": "https://bestaiapp.co/crayon", "content": "Crayon tracks competitors."},
    ]
    sigs = signals_from_results(pages, NOW)
    book = build_demo_book(with_web_check=False)
    book.signals += sigs
    book.competitors = [
        Competitor(id="perspective-ai", name="Perspective AI", url=pages[0]["url"], summary="s", signal_id=sigs[0].id, quote="Perspective AI runs interviews."),
        Competitor(id="sprig", name="Sprig", url=None, summary="s", signal_id=sigs[0].id, quote="Sprig runs surveys."),
        Competitor(id="crayon", name="Crayon", url="https://crayon.co", summary="s", signal_id=sigs[1].id, quote="Crayon tracks competitors."),
    ]
    attribute_sources(book)
    got = {c.name: c for c in book.competitors}
    assert got["Perspective AI"].evidence_from == "own" and got["Perspective AI"].url is None
    assert (got["Sprig"].evidence_from, got["Sprig"].evidence_publisher) == ("competitor", "Perspective AI")
    assert got["Crayon"].evidence_from == "independent" and got["Crayon"].url == "https://crayon.co"
