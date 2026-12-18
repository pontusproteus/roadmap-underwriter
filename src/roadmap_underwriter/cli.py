"""Command-line entry point."""

import argparse
import json
from pathlib import Path

from roadmap_underwriter.models import Book

DEMO = Path(__file__).parent / "demo" / "book.json"


def main() -> None:
    parser = argparse.ArgumentParser(prog="roadmap-underwriter")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="Load the seeded demo product and print the book")
    args = parser.parse_args()

    if args.command == "demo":
        book = Book.model_validate(json.loads(DEMO.read_text()))
        print(f"Project: {book.project}\n")
        for bet in book.bets:
            print(f"[{bet.horizon.value.upper():5}] {bet.title}  (confidence {bet.confidence:.0%})")
            for a in bet.assumptions:
                mark = "✓" if a.holding else "✗"
                print(f"    {mark} {a.type.value:11} {a.statement}")
        print()


if __name__ == "__main__":
    main()
