"""Command-line entry point."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path

from roadmap_underwriter.ingest import read_text
from roadmap_underwriter.models import Book, save_book_file

DEMO_DIR = Path(__file__).parent / "demo"
DEMO_DOCS = DEMO_DIR / "docs"


def _load_dotenv(path: Path | None = None) -> None:
    from roadmap_underwriter.settings import env_path

    path = path or env_path()
    if not path.exists():
        return
    for line in read_text(path).splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def print_book(book: Book) -> None:
    print(f"Project: {book.project}\n")
    for bet in book.bets:
        rating = f" · rating {bet.risk_rating}" if bet.risk_rating else ""
        print(f"[{bet.horizon.value.upper():5}] {bet.title}  (confidence {bet.confidence:.0%}{rating})")
        if bet.confidence_note:
            print(f"        {bet.confidence_note}")
        for a in bet.assumptions:
            mark = "✓" if a.holding else "✗"
            cites = sum(link.verified for link in a.links)
            print(f"    {mark} {a.type.value:11} {a.confidence:.0%}  {a.statement}  [{cites} cited]")
        print()


def main() -> None:
    _load_dotenv()
    parser = argparse.ArgumentParser(prog="roadmap-underwriter")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("demo", help="Print the demo book (no API key needed)")

    uw = sub.add_parser("underwrite", help="Underwrite roadmap/PRD documents")
    uw.add_argument("paths", nargs="*", help="Files or folders (.md, .txt, .pdf). Default: demo docs")
    uw.add_argument("--project", default=None)
    uw.add_argument("--out", type=Path, default=Path("book.json"))
    uw.add_argument("--stage", choices=["exploring", "validating", "scaling"], default="validating",
                    help="How mature the product is; shapes what the review asks")
    uw.add_argument("--goal", default="", help="What you're trying to find out right now")

    show = sub.add_parser("show", help="Print a saved book")
    show.add_argument("file", type=Path)

    chk = sub.add_parser("check", help="Check a saved book's assumptions against the web (Tavily)")
    chk.add_argument("file", type=Path)

    comp = sub.add_parser("competitors", help="Map a saved book's competitors from the web (Tavily)")
    comp.add_argument("file", type=Path)

    summ = sub.add_parser("summary", help="Write an executive summary of a saved book")
    summ.add_argument("file", type=Path)

    econ = sub.add_parser("economics", help="Estimate value and cost for each bet, and suggest what to back or stop")
    econ.add_argument("file", type=Path)

    dirs = sub.add_parser("directions", help="Suggest directions to take the product, from a saved book")
    dirs.add_argument("file", type=Path)

    ev = sub.add_parser("eval", help="Run the evaluation suite against the live model")
    ev.add_argument("--cases", type=Path, default=Path("evals/cases"))
    ev.add_argument("--out", type=Path, default=Path("evals/results"))

    mcp = sub.add_parser("mcp", help="Run the Claude connector (the Claude desktop app starts this for you)")
    mcp.add_argument("--data", type=Path, help="Your roadmaps folder, as a full path (the app's books folder)")
    mcp.add_argument("--app-url", default=None, help="Where the app runs, for links back to it (default http://127.0.0.1:8000)")
    mcp.add_argument("--print-config", action="store_true",
                     help="Print the entry to paste into the Claude desktop app's config, with this computer's paths")

    serve = sub.add_parser("serve", help="Open the web app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    args = parser.parse_args()

    if args.command == "mcp" and args.print_config:
        import json
        import sys

        data = (args.data or Path(os.environ.get("ROADMAP_UNDERWRITER_DATA", "books"))).resolve()
        entry = {"command": sys.executable, "args": ["-m", "roadmap_underwriter", "mcp", "--data", str(data)]}
        if args.app_url:
            entry["args"] += ["--app-url", args.app_url]
        print(json.dumps({"mcpServers": {"roadmap-underwriter": entry}}, indent=2))
        if not data.exists():
            print(f"\nNote: {data} doesn't exist yet. Run this from the folder you start the app in, or pass --data.",
                  file=sys.stderr)
        return

    if args.command == "mcp":
        try:
            from roadmap_underwriter.mcp_server import run
        except ImportError:
            raise SystemExit('The Claude connector needs one more package. Run: pip install -e ".[web,llm,pdf,mcp]"')
        run(args.data, args.app_url)
        return

    if args.command == "serve":
        try:
            import uvicorn
        except ImportError:
            raise SystemExit("error: install the web app with: pip install -e '.[web]'") from None
        print(f"Roadmap Underwriter running at http://{args.host}:{args.port}")
        uvicorn.run("roadmap_underwriter.web.app:app", host=args.host, port=args.port)
        return

    if args.command == "demo":
        from roadmap_underwriter.demo import build_demo_book

        print_book(build_demo_book())

    elif args.command == "check":
        from roadmap_underwriter.connectors import combined_search, enabled_sources
        from roadmap_underwriter.llm import AnthropicLLM, describe_error
        from roadmap_underwriter.monitor import check_web

        book = Book.model_validate_json(read_text(args.file))
        try:
            flags = check_web(book, AnthropicLLM(), combined_search(enabled_sources()))
        except RuntimeError as exc:
            raise SystemExit(f"error: {exc}") from None
        except Exception as exc:
            raise SystemExit(f"error: {describe_error(exc)}") from None
        save_book_file(args.file, book)
        print_book(book)
        if not flags:
            print("No bets changed.")
        for f in flags:
            title = next(b.title for b in book.bets if b.id == f.bet_id)
            print(f"{f.direction.upper()}: {title}\n  {f.explanation}")
        print(f"Saved to {args.file}")

    elif args.command == "competitors":
        from roadmap_underwriter.connectors import combined_search, enabled_sources
        from roadmap_underwriter.landscape import map_competitors
        from roadmap_underwriter.llm import AnthropicLLM, describe_error

        book = Book.model_validate_json(read_text(args.file))
        try:
            competitors = map_competitors(book, AnthropicLLM(), combined_search(enabled_sources()))
        except RuntimeError as exc:
            raise SystemExit(f"error: {exc}") from None
        except Exception as exc:
            raise SystemExit(f"error: {describe_error(exc)}") from None
        save_book_file(args.file, book)
        titles = {b.id: b.title for b in book.bets}
        print(f"{len(competitors)} competitors found.\n")
        for comp in competitors:
            print(f"{comp.name}  {comp.url or ''}\n  {comp.summary}")
            for o in comp.overlaps:
                print(f"  {o.degree} overlap with: {titles[o.bet_id]}")
        for p in book.positioning:
            print(f"\n{titles[p.bet_id]}\n  Might stand out: {p.advantage}\n  Exposed: {p.exposure}")
        print(f"\nSaved to {args.file}")

    elif args.command == "economics":
        from roadmap_underwriter.economics import estimate_economics, portfolio
        from roadmap_underwriter.llm import AnthropicLLM, describe_error

        book = Book.model_validate_json(read_text(args.file))
        try:
            estimate_economics(book, AnthropicLLM())
        except RuntimeError as exc:
            raise SystemExit(f"error: {exc}") from None
        except Exception as exc:
            raise SystemExit(f"error: {describe_error(exc)}") from None
        save_book_file(args.file, book)
        c = book.currency
        for r in portfolio(book):
            nums = "no numbers" if r.value_per_year is None else f"{c}{r.value_per_year:,.0f}/yr, {r.cost_weeks:g} wks"
            conf = "not rated" if r.confidence is None else f"{r.confidence:.0%}"
            print(f"{r.label:<20} {r.title} ({nums}, confidence {conf})")
        print("\nEstimates are rough. Suggestions come from fixed rules, and never change a rating.")

    elif args.command == "directions":
        from roadmap_underwriter.directions import ANGLES, write_directions
        from roadmap_underwriter.llm import AnthropicLLM, describe_error

        book = Book.model_validate_json(read_text(args.file))
        try:
            d = write_directions(book, AnthropicLLM())
        except RuntimeError as exc:
            raise SystemExit(f"error: {exc}") from None
        except Exception as exc:
            raise SystemExit(f"error: {describe_error(exc)}") from None
        save_book_file(args.file, book)
        for idea in d.ideas:
            print(f"{ANGLES[idea.angle][0]}: {idea.title}\n  {idea.idea}\n  Prompted by: {idea.prompted_by}\n  First test: {idea.first_test}\n")
        print("Ideas to consider, not findings.")

    elif args.command == "summary":
        from roadmap_underwriter.llm import AnthropicLLM, describe_error
        from roadmap_underwriter.summary import write_summary

        book = Book.model_validate_json(read_text(args.file))
        try:
            s = write_summary(book, AnthropicLLM())
        except RuntimeError as exc:
            raise SystemExit(f"error: {exc}") from None
        except Exception as exc:
            raise SystemExit(f"error: {describe_error(exc)}") from None
        save_book_file(args.file, book)
        print(f"{s.headline}\n\n{s.verdict}\n")
        for sec in s.sections:
            print(f"{sec.title}\n  {sec.body}\n")
        print("Next steps")
        for step in s.next_steps:
            print(f"  - {step}")
        if s.caveats:
            print("\nCaveats")
            for cav in s.caveats:
                print(f"  - {cav}")
        print(f"\nSaved to {args.file}")

    elif args.command == "eval":
        import tempfile

        from roadmap_underwriter import evals
        from roadmap_underwriter.llm import AnthropicLLM, describe_error

        cases = evals.load_cases(args.cases)
        if not cases:
            raise SystemExit(f"error: no cases found in {args.cases}")
        try:
            llm = AnthropicLLM()
        except RuntimeError as exc:
            raise SystemExit(f"error: {exc}") from None
        print(f"Running {len(cases)} cases with {llm.model}. Each is one model call.\n")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                results = evals.run(cases, llm, Path(tmp))
        except Exception as exc:
            raise SystemExit(f"error: {describe_error(exc)}") from None
        text = evals.report(results, llm.model)
        args.out.mkdir(parents=True, exist_ok=True)
        path = args.out / f"{datetime.now(timezone.utc):%Y-%m-%d-%H%M}.md"
        path.write_text(text, encoding="utf-8")
        print(text)
        print(f"Saved to {path}")

    elif args.command == "show":
        print_book(Book.model_validate_json(read_text(args.file)))

    elif args.command == "underwrite":
        from roadmap_underwriter.ingest import ingest
        from roadmap_underwriter.llm import AnthropicLLM
        from roadmap_underwriter.underwriter import citation_report, underwrite

        paths = args.paths or [DEMO_DOCS]
        project = args.project or ("Ledgerly (demo)" if not args.paths else Path(paths[0]).stem)
        try:
            llm = AnthropicLLM()
            signals = ingest(paths)
        except (RuntimeError, ValueError) as exc:
            raise SystemExit(f"error: {exc}") from None
        print(f"Ingested {len(signals)} sections. Underwriting…\n")
        try:
            from roadmap_underwriter.models import Stage

            book = underwrite(signals, llm, project=project, stage=Stage(args.stage), goal=args.goal)
        except Exception as exc:
            from roadmap_underwriter.llm import describe_error

            raise SystemExit(f"error: {describe_error(exc)}") from None
        save_book_file(args.out, book)
        print_book(book)
        ok, total = citation_report(book)
        print(f"Citations verified against source text: {ok}/{total}")
        print(f"Saved to {args.out}")


if __name__ == "__main__":
    main()
