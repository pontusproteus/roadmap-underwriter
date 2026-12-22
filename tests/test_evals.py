import json
from pathlib import Path

from roadmap_underwriter import evals
from roadmap_underwriter.demo import RecordedLLM

CASES = Path(__file__).parents[1] / "evals" / "cases"


def test_cases_are_valid_and_point_at_real_roadmaps(tmp_path):
    cases = evals.load_cases(CASES)
    assert {c["id"] for c in cases} == {"fieldnote", "pebble", "routewise", "ledgerly", "thin"}
    for case in cases:
        assert evals.case_signals(case, tmp_path), case["id"]
        assert all(b["match"] for b in case["bets"])


def test_keyword_matching():
    assert evals.matches("Tagging early drives renewal", [["caus"], ["tag", "renew"]])
    assert not evals.matches("Tagging helps", [["tag", "renew"]])


def test_scoring_a_run(tmp_path):
    case = json.loads((CASES / "routewise.json").read_text())
    recorded = {
        "bets": [
            {"title": "Live re-routing during the day", "horizon": "now", "inferred": False, "case": "",
             "assumptions": [
                 {"statement": "The overnight routing engine can be extended without a rewrite", "type": "effort",
                  "confidence": 0.3, "unstated": True,
                  "evidence": [{"signal_id": "doc:routewise.md#2", "quote": "may need a rewrite", "stance": "contradicts",
                                "strength": "direct", "rationale": "r"},
                               {"signal_id": "doc:routewise.md#2", "quote": "invented words", "stance": "supports",
                                "strength": "direct", "rationale": "r"}]}]},
            {"title": "Expand to the Netherlands", "horizon": "later", "inferred": False, "case": "",
             "assumptions": [{"statement": "Dutch couriers buy like UK ones", "type": "demand", "confidence": 0.3,
                              "unstated": False, "evidence": []}]},
        ],
        "questions": [],
    }
    [result] = evals.run([case], RecordedLLM(recorded), tmp_path)
    assert (result.verified, result.quotes) == (1, 2)          # one invented quote caught
    assert (result.bets_found, result.bets_expected) == (2, 4)
    assert (result.assumptions_found, result.assumptions_expected) == (2, 4)
    assert (result.ratings_ok, result.ratings_checked) == (1, 1)  # Netherlands not rated well
    assert any("Proof of delivery" in m for m in result.misses)

    text = evals.report([result], "test-model")
    assert "| Citation faithfulness | 50% (1/2) |" in text and "is below the 95% target" in text
