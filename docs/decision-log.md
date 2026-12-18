# Decision log

Lightweight records of significant product and technical decisions. Newest first.

---

## 004 — The tool advises; it never edits the roadmap

**Date:** 2026-12-18
**Decision:** Flags and confidence changes are recommendations. The PM accepts, dismisses or overrides, and that response is recorded.
**Why:** Roadmaps are negotiated artefacts. An agent that silently reorders them won't be trusted or adopted. Recording overrides also creates labelled data for improving the underwriter.

## 003 — Connectors are MCP servers

**Date:** 2026-12-18
**Decision:** All data sources are accessed through the Model Context Protocol rather than bespoke integrations.
**Why:** Jira, GitHub and others already publish MCP servers, so v1 spends effort on underwriting logic, not API plumbing. Anyone can add a source by pointing at an MCP server.
**Trade-off:** Dependent on third-party server quality; we wrap each in a thin adapter that normalises output into `Signal` records.

## 002 — Explicit assumptions are the core data model

**Date:** 2026-12-18
**Decision:** A bet's case is decomposed into typed, testable assumptions (demand, competitive, effort, strategic). Monitoring tests assumptions, not the bet as a whole.
**Why:** "Confidence went down" is useless without a reason. Assumptions give every change an explanation and make the system evaluable.

## 001 — Position as roadmap underwriting, not another roadmap tool

**Date:** 2026-12-18
**Decision:** Don't build a general product-management platform. Focus on underwriting and continuously monitoring roadmap bets.
**Why:** Evidence-linked roadmaps are well served (ProductPlan, ProdPad, Atlassian Product Collection, Eververse open source). None continuously re-test the assumptions behind a bet after it's on the roadmap. That's the gap, and it maps directly onto credit underwriting and portfolio monitoring.
