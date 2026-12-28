# v1 scope

## Goal

A PM can load an existing roadmap, see every item underwritten with explicit assumptions and cited evidence, and get told — with reasons — when a bet's case weakens.

## Success criteria

1. **Demo in under 2 minutes** with no accounts: seeded product, click through, see a flag fire.
2. **Real use:** 5–10 practising PMs run it on a real roadmap and at least half say a flag told them something they didn't know.
3. **Evals pass:** citation faithfulness ≥ 95% on the demo set; no uncited claims in underwriting reports.

## In scope

| Area | v1 |
|---|---|
| Ingest | Markdown and PDF roadmaps/PRDs; extract bets + implicit assumptions |
| Connectors | Jira Cloud, GitHub project boards and issues (import), Tavily web search, Hacker News. Built as plain HTTP clients; an MCP server is a later step |
| Underwriting | Per-bet case, assumptions, risk rating, confidence, citations |
| Monitoring | Scheduled re-test of each assumption; signal → assumption linking |
| Flags | Case weakened / strengthened, with diff of what changed and why |
| Competitors | ✅ Map who else does what each bet plans, with quoted evidence and positioning |
| UI | Projects → The Book (all bets) → Bet detail (case, assumptions, evidence trail) |
| Demo | Seeded fictional product with a scripted 12-week signal timeline |
| Evals | Citation faithfulness, assumption extraction, flag precision |

## Out of scope (and why)

| Not in v1 | Reason |
|---|---|
| Database connectors | Credential/security burden; low demo value |
| Feedback portals, voting | Crowded market; not the wedge |
| Gantt/timeline views | Commodity; Now/Next/Later is enough |
| Multi-user auth, teams | Single-user self-host first |
| Auto-editing the roadmap | The tool advises; the PM decides |

## Milestones

1. ✅ **Skeleton** — data model, connector interface, CLI, seeded demo data
2. ✅ **Ingest + underwrite** — extract bets and assumptions from documents; generate cited cases
3. **Connectors** — ✅ Tavily (web), ✅ Hacker News, ✅ Jira Cloud and GitHub (import into new or existing roadmaps, update; repository docs and activity), read-only. Next: Linear
4. **Monitor + flag** — ✅ on-demand web check with explained flags. Next: scheduled re-checks
5. ✅ **Web UI** — The Book and bet detail views (brought forward: a clickable demo matters more than connectors for early feedback)
6. **Evals + public demo** — ✅ eval suite (`roadmap-underwriter eval`), ✅ hosted demo. Next: first published eval results, walkthrough video
