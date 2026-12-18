from roadmap_underwriter.demo import build_demo_book


def test_demo_book_builds():
    book = build_demo_book()
    assert book.bets
    assert all(bet.assumptions and bet.risk_rating for bet in book.bets)
