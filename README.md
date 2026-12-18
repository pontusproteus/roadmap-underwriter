# Roadmap Underwriter

**Underwrite your roadmap bets, then monitor them like a loan book.**

Every product tool now links roadmap items to evidence *at the moment they're created*. Then nobody checks again. Three months later the competitor has shipped it, the epic is 3× over estimate, and the demand signal has gone quiet — but the item is still sitting in "Next" with the same confidence it had in planning.

Roadmap Underwriter treats each roadmap item the way a lender treats a loan:

1. **Underwrite** — an agent builds the case for each bet: the evidence, the *assumptions it depends on*, a risk rating and a confidence score.
2. **Monitor** — agents keep watching your sources (Jira, GitHub, the web) and re-test those assumptions continuously.
3. **Flag** — when the case weakens, the item is flagged *with the reasons and the evidence*, before your next planning cycle rather than after it.

> Built by a product leader who shipped agentic AI credit underwriting into production — applying the same discipline to product bets.

---

## The problem

| What tools do today | What actually goes wrong |
|---|---|
| Attach feedback/evidence when an idea is created | Evidence goes stale; nobody re-checks it |
| Score items once (RICE, ICE, etc.) | Scores are frozen at planning time |
| Sync delivery status from Jira | Delivery *risk* to the original business case is invisible |
| Generate roadmaps with AI | Assumptions behind each item are implicit and never stated |

The hidden failure isn't a lack of evidence. It's **unstated assumptions that quietly stop being true.**

## Who it's for

- **Heads of Product / CPOs** who need to defend a roadmap to leadership and want to know which bets are weakening *before* the quarterly review.
- **PMs** inheriting a roadmap who need to see what it was actually betting on.
- **Small product teams** without a research ops function.

## How it works

```
 Existing artefacts            Connectors (MCP)
 (roadmap, PRDs, notes)        Jira · GitHub · Tavily (web) · ...
        │                              │
        ▼                              ▼
 ┌──────────────┐   assumptions   ┌──────────────┐
 │  Underwriter │ ──────────────► │   Monitor    │  re-tests assumptions
 │  agent       │                 │   agents     │  on a schedule
 └──────────────┘                 └──────────────┘
        │                                │
        ▼                                ▼
   The Book: every roadmap bet with its case, assumptions,
   risk rating, confidence, and a full evidence trail
        │
        ▼
   Flags: "case weakened / strengthened" + why + sources
```

### Core concepts

- **Bet** — a roadmap item, treated as an investment of team capacity.
- **Case** — the argument for the bet, built from cited evidence.
- **Assumption** — an explicit, testable statement the case depends on (e.g. *"No major competitor offers X"*, *"Effort ≈ 6 weeks"*, *"Demand from SMB segment is growing"*). Each has a type (demand, competitive, effort, strategic) and a monitor.
- **Signal** — a piece of evidence from a source, linked to the assumptions it supports or contradicts.
- **Confidence** — recalculated as signals arrive; changes are always explained.
- **The Book** — the whole roadmap viewed as a portfolio of bets, with exposure and risk.

## v1 scope

See [`docs/v1-scope.md`](docs/v1-scope.md). In short:

- ✅ Ingest an existing roadmap + PRDs (Markdown/PDF) and extract bets and their implicit assumptions
- ✅ Three connectors via MCP: **Jira**, **GitHub Issues**, **Tavily** (competitor/market signals)
- ✅ Underwriting report per bet, with citations
- ✅ Scheduled monitoring and "case weakened" flags
- ✅ Seeded demo product so anyone can try it without accounts
- ❌ Not in v1: feedback portals, voting, Gantt charts, database connectors, multi-tenant auth

## Quality: evals, not vibes

An underwriter that hallucinates evidence is worse than none. The repo includes an eval suite (`evals/`) that checks:

- **Citation faithfulness** — every claim in a case links to a real signal that supports it
- **Assumption extraction** — recall against hand-labelled PRDs
- **Flag precision** — on the seeded demo timeline, does it flag the bets that *should* weaken, and only those?

## Status

🚧 Early development — see the [decision log](docs/decision-log.md) and the project's own roadmap, which (eventually) is underwritten by the tool itself.

## Getting started

```bash
git clone https://github.com/pontusproteus/roadmap-underwriter
cd roadmap-underwriter
pip install -e ".[web,llm,pdf]"
roadmap-underwriter serve          # open http://127.0.0.1:8000
```

The demo book works straight away, with no API key. To underwrite your own roadmap and PRDs, copy `.env.example` to `.env`, add an Anthropic API key, and use **Underwrite documents**.

![A bet file: rating, case, assumptions and cited evidence](docs/img/bet-file.png)

In the demo, the *Now* bet rates **E**: the PRD's own risks section contradicts a demand assumption it depends on. The *Next* bet rates **B**. The evidence says they're in the wrong order.

Every citation can be opened in its source document, with the quoted passage highlighted. Quotes that can't be found in the source are marked and don't count as evidence.

![A cited passage highlighted in its source](docs/img/source.png)

Every number comes from a rule in [`underwriter.py`](src/roadmap_underwriter/underwriter.py). See the [decision log](docs/decision-log.md).

### Command line

```bash
roadmap-underwriter demo                                   # print the demo book
roadmap-underwriter underwrite ./my-docs --project "My product"
roadmap-underwriter show book.json
```

## Licence

MIT
