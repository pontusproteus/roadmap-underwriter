# Decision log

Lightweight records of significant product and technical decisions. Newest first.

---

## 006 — Citations are verbatim quotes, checked mechanically

**Date:** 2026-12-18
**Decision:** Every piece of evidence must quote its source section verbatim. Quotes are checked against the source text (ignoring whitespace and curly quotes). A quote that isn't found, or is attributed to the wrong section, is kept but marked unverified, and it can't hold up an assumption.
**Why:** A model that invents supporting evidence is the main way an AI underwriter goes wrong, and it's the failure that would destroy trust fastest. A substring check is cheap and certain, and the verified/total ratio becomes the first eval metric.
**Trade-off:** Paraphrased but faithful evidence gets rejected. We'd rather under-credit than over-credit.

## 005 — The model reads; rules score

**Date:** 2026-12-18
**Decision:** The model extracts bets, assumptions and evidence. Confidence and risk ratings come from deterministic rules:
- an assumption with no verified supporting evidence is capped at 35%
- verified contradicting evidence takes off 20 points
- an assumption is "holding" at 40% or above
- bet confidence = half the weakest assumption + half the average ("only as strong as its weakest assumption")
- ratings: A ≥ 80%, B ≥ 65%, C ≥ 50%, D ≥ 35%, otherwise E

**Why:** Same reasoning as credit decisioning: models are good at reading, but a score has to be explainable, repeatable and tunable. Every number in the book can be traced to a rule and a cited passage.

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
