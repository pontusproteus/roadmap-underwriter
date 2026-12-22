# Evaluation suite

How well does the assessment work on roadmaps where the right answers are known?

Each file in `cases/` is a roadmap with its bets and weak spots written down in advance. Three are the app's sample roadmaps, one is the demo product, and one is a roadmap with no evidence at all.

```bash
roadmap-underwriter eval          # needs an Anthropic key; one model call per case
```

It measures:

| Measure | What it checks | Target |
|---|---|---|
| Citation faithfulness | Share of quotes found word for word in their source | 95% or more |
| Bet recall | Share of the roadmap's items it found | |
| Assumption recall | Share of the planted weak spots it raised as assumptions | |
| Rating sanity | Bets that must not be rated well (no evidence, contradicted) aren't | |
| Unstated coverage | Share of bets with at least one unstated assumption | |

Each run's report is saved in `results/`, with a list of misses.

**Limits.** Matching is by keyword, so it's simple and transparent but under-counts paraphrases: read the misses before concluding anything. Five cases is a start, not a benchmark. The weak spots were planted by the person who wrote the cases, so recall measures whether it finds what they intended, not every valid concern. Results vary between runs; compare several before trusting a change.
