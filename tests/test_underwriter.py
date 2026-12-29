from pathlib import Path

from roadmap_underwriter.ingest import ingest, split_sections
from roadmap_underwriter.models import Assumption, AssumptionType, Bet, Horizon, SignalLink, Stance
import pytest

from roadmap_underwriter.underwriter import citation_report, score_assumption, score_bet, underwrite, verify_quote

DOCS = Path(__file__).parents[1] / "src" / "roadmap_underwriter" / "demo" / "docs"


class FakeLLM:
    """Returns a canned extraction, including one fabricated and one mis-attributed quote."""

    def __init__(self, result):
        self.result = result
        self.calls = []

    def complete_json(self, system, prompt, schema):
        self.calls.append(prompt)
        return self.result


CANNED = {
    "bets": [
        {
            "title": "Open-banking payment links on invoices",
            "horizon": "now",
            "case": "Card fees hurt margins [doc:prd-pay-by-bank.md#1] and customers prefer bank transfer [doc:roadmap.md#2].",
            "assumptions": [
                {
                    "statement": "SMB customers prefer to be paid by bank transfer",
                    "type": "demand",
                    "confidence": 0.75,
                    "evidence": [
                        {
                            "signal_id": "doc:roadmap.md#2",
                            "quote": "41% of respondents said they would prefer to be paid by bank transfer",
                            "stance": "supports",
                            "rationale": "Survey data",
                        }
                    ],
                },
                {
                    "statement": "Payers will trust and complete an open-banking payment flow",
                    "type": "demand",
                    "confidence": 0.5,
                    "evidence": [
                        {
                            "signal_id": "doc:prd-pay-by-bank.md#5",
                            "quote": "Payers may not trust an unfamiliar payment screen.",
                            "stance": "contradicts",
                            "rationale": "The PRD itself flags this risk",
                        }
                    ],
                },
                {
                    "statement": "Delivery takes about six weeks",
                    "type": "effort",
                    "confidence": 0.6,
                    "evidence": [
                        {
                            "signal_id": "doc:prd-pay-by-bank.md#3",
                            "quote": "Estimate: six weeks including provider onboarding and compliance review.",
                            "stance": "supports",
                            "rationale": "Team estimate",
                        }
                    ],
                },
                {
                    "statement": "No competitor offers pay-by-bank links",
                    "type": "competitive",
                    "confidence": 0.7,
                    "evidence": [
                        {  # fabricated: not in the source
                            "signal_id": "doc:roadmap.md#2",
                            "quote": "competitor research confirms we are first to market",
                            "stance": "supports",
                            "rationale": "Made up",
                        }
                    ],
                },
            ],
        },
        {
            "title": "Multi-currency invoicing",
            "horizon": "later",
            "case": "Customers have asked for it [doc:roadmap.md#4].",
            "assumptions": [
                {
                    "statement": "A growing share of customers invoice overseas clients",
                    "type": "strategic",
                    "confidence": 0.3,
                    "evidence": [
                        {  # real text, wrong section id
                            "signal_id": "doc:roadmap.md#2",
                            "quote": "Several customers have asked to invoice overseas clients",
                            "stance": "supports",
                            "rationale": "Customer requests",
                        }
                    ],
                }
            ],
        },
    ]
}


def test_split_sections_skips_empty_headings():
    sections = split_sections("# Title\nintro\n## Empty\n## Real\nbody")
    assert [h for h, _ in sections] == ["Title", "Real"]


def test_ingest_demo_docs_gives_stable_ids():
    ids = [s.id for s in ingest([DOCS])]
    assert "doc:roadmap.md#2" in ids and "doc:prd-pay-by-bank.md#5" in ids
    assert len(ids) == len(set(ids))


def test_verify_quote_ignores_whitespace_and_smart_quotes():
    signal = ingest([DOCS / "roadmap.md"])[1]
    assert verify_quote("41%  of respondents\nsaid", signal)
    assert not verify_quote("first to market", signal)
    assert not verify_quote("anything", None)
    assert not verify_quote("   ", signal)


def test_underwrite_verifies_citations_and_scores():
    signals = ingest([DOCS])
    llm = FakeLLM(CANNED)
    book = underwrite(signals, llm, project="Ledgerly")

    # every section was sent to the model with its id
    assert all(f'id="{s.id}"' in llm.calls[0] for s in signals)

    links = {a.statement: a.links[0] for b in book.bets for a in b.assumptions}
    assert links["SMB customers prefer to be paid by bank transfer"].verified
    assert not links["No competitor offers pay-by-bank links"].verified          # fabricated
    assert not links["A growing share of customers invoice overseas clients"].verified  # wrong id
    assert citation_report(book) == (3, 5)

    bet = book.bets[0]
    a = {x.statement: x for x in bet.assumptions}
    # supported and verified: keeps model confidence
    assert a["SMB customers prefer to be paid by bank transfer"].confidence == 0.75
    # only a fabricated citation: capped as unsupported, so no longer holding
    assert a["No competitor offers pay-by-bank links"].confidence == 0.35
    assert not a["No competitor offers pay-by-bank links"].holding
    # verified contradiction and no support: capped then penalised
    assert a["Payers will trust and complete an open-banking payment flow"].confidence == 0.15
    assert "Payers will trust" in bet.confidence_note
    assert bet.risk_rating in {"D", "E"}


def test_score_bet_without_assumptions():
    bet = Bet(id="b", title="t", horizon=Horizon.NOW)
    score_bet(bet)
    assert bet.risk_rating == "E" and bet.confidence == 0.0


def test_strong_bet_rates_well():
    link = SignalLink(signal_id="s", stance=Stance.SUPPORTS, rationale="r", quote="q", verified=True)
    bet = Bet(
        id="b",
        title="t",
        horizon=Horizon.NOW,
        assumptions=[
            Assumption(id="1", statement="x", type=AssumptionType.DEMAND, confidence=0.9, links=[link]),
            Assumption(id="2", statement="y", type=AssumptionType.EFFORT, confidence=0.85, links=[link]),
        ],
    )
    score_bet(bet)
    assert bet.risk_rating == "A" and all(a.holding for a in bet.assumptions)


def test_untested_bet_is_not_rated_and_labels_are_kept():
    neutral = {"signal_id": "doc:roadmap.md#2", "quote": "Add a \"Pay by bank\" button to every invoice", "stance": "neutral", "rationale": "restates the plan"}
    result = {"bets": [{
        "title": "Agents that re-check the roadmap", "horizon": "later", "inferred": True, "case": "",
        "assumptions": [
            {"statement": "Unstated: PMs act on alerts", "type": "demand", "confidence": 0.3, "unstated": False, "evidence": [neutral]},
            {"statement": "Agents stay accurate", "type": "effort", "confidence": 0.2, "unstated": True, "evidence": []},
        ],
    }]}
    bet = underwrite(ingest([DOCS]), FakeLLM(result)).bets[0]
    assert bet.risk_rating == "NR" and "Not rated" in bet.confidence_note
    assert bet.inferred
    assert [a.statement for a in bet.assumptions] == ["PMs act on alerts", "Agents stay accurate"]
    assert [a.unstated for a in bet.assumptions] == [True, True]


def test_weakest_assumption_says_why_it_is_weak():
    book = underwrite(ingest([DOCS]), FakeLLM(CANNED))
    assert "(15%, contradicted): Payers will trust" in book.bets[0].confidence_note


def _assumption(base, *stances):
    links = [SignalLink(signal_id="s", stance=Stance(st), rationale="r", quote="q", verified=True) for st in stances]
    a = Assumption(id="a", statement="x", type=AssumptionType.DEMAND, confidence=base, base_confidence=base, links=links)
    score_assumption(a)
    return a


@pytest.mark.parametrize("base, stances, status, holding", [
    (0.7, ["supports"], "holding", True),
    (0.35, ["supports"], "weak", False),            # real support, low confidence: not the same as contradicted
    (0.5, ["contradicts"], "contradicted", False),
    (0.9, ["supports", "contradicts"], "holding", True),
    (0.3, ["supports", "contradicts"], "contradicted", False),
    (0.6, [], "untested", False),
    (0.6, ["neutral"], "untested", False),
])
def test_four_assumption_states(base, stances, status, holding):
    a = _assumption(base, *stances)
    assert (a.status, a.holding) == (status, holding)


def test_bets_need_evidence_on_half_their_assumptions_to_be_rated():
    weak = SignalLink(signal_id="s", stance=Stance.SUPPORTS, rationale="r", quote="q", verified=True)
    def bet(n_tested, n):
        assumptions = [
            Assumption(id=str(i), statement="Unstated: x" if i == 0 else "y", type=AssumptionType.DEMAND,
                       confidence=0.3, base_confidence=0.3, links=[weak] if i < n_tested else [])
            for i in range(n)
        ]
        b = Bet(id="b", title="t", horizon=Horizon.NOW, assumptions=assumptions)
        score_bet(b)
        return b
    thin = bet(1, 5)
    assert thin.risk_rating == "NR" and "only 1 of its 5 assumptions has been tested" in thin.confidence_note
    assert thin.assumptions[0].unstated and thin.assumptions[0].statement == "X"
    assert bet(3, 5).risk_rating != "NR" and bet(2, 4).risk_rating != "NR"


@pytest.mark.parametrize("signal_id, strength, stance, confidence, status", [
    ("web:1", "direct", "supports", 0.7, "holding"),
    ("web:1", "indirect", "supports", 0.35, "weak"),        # general advice can't carry an assumption
    ("web:1", None, "contradicts", 0.15, "contradicted"),   # older evidence without a strength counts as direct
    ("web:1", "indirect", "contradicts", 0.30, "untested"),  # -0.05, but general advice can't overturn it alone either
    ("clar:1", None, "supports", 0.7, "holding"),           # your own answers count as medium
    ("clar:1", None, "contradicts", 0.25, "contradicted"),  # capped, then -0.10
])
def test_evidence_strength_and_your_context(signal_id, strength, stance, confidence, status):
    link = SignalLink(signal_id=signal_id, stance=Stance(stance), rationale="r", quote="q", verified=True, strength=strength)
    a = Assumption(id="a", statement="x", type=AssumptionType.DEMAND, confidence=0.7, base_confidence=0.7, links=[link])
    score_assumption(a)
    assert (a.confidence, a.status) == (confidence, status)
