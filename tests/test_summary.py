from datetime import datetime, timedelta, timezone

from roadmap_underwriter.demo import RecordedLLM, build_demo_book
from roadmap_underwriter.summary import digest, is_stale, write_summary

NOW = datetime(2027, 1, 5, tzinfo=timezone.utc)


def test_digest_carries_states_competitors_and_publishers():
    text = digest(build_demo_book())
    assert "bet-1 [now] Open-banking payment links on invoices: rating E" in text
    assert "competitive, not holding (evidence goes against it), unstated: No competitor will launch" in text
    assert "Invoicr" in text and "example.com" in text
    assert "Flags from the latest web check" in text


def test_unknown_references_are_removed_and_lists_capped():
    book = build_demo_book(with_web_check=False)
    raw = {
        "headline": "Pay by bank [bet-1] is weak [bet-9] [web:nope].",
        "verdict": "Fine [doc:roadmap.md#2].",
        "sections": [{"title": "Exposed", "body": "See [bet-2]."}, {"title": "", "body": "dropped"}],
        "next_steps": [f"step {i}" for i in range(7)] + ["  "],
        "caveats": ["one"],
    }
    s = write_summary(book, RecordedLLM(raw), now=NOW)
    assert s.headline == "Pay by bank [bet-1] is weak."
    assert s.verdict == "Fine [doc:roadmap.md#2]."
    assert [x.title for x in s.sections] == ["Exposed"]
    assert len(s.next_steps) == 5 and book.summary is s


def test_summary_goes_stale_after_a_newer_web_job():
    book = build_demo_book()
    assert book.summary and not is_stale(book)
    book.last_checked = book.summary.written_at + timedelta(minutes=1)
    assert is_stale(book)
