"""FANGWIRE 2.1 audit regression tests (2026-12-29).

1. Disagreement flag is |D|>=3pts either direction; model-ahead
   (legacy mispriced) unchanged.
4. Missing derivs/funding is None/unavailable, never silent 0.
Run: python3 test_audit21.py
"""
import signal_engine as se

def book(mid):
    return {"yes_bid": mid - 0.01, "yes_ask": mid + 0.01,
            "yes_mid": mid}

# model ~52% up (score 0.084), market 70% -> D=-18 market-ahead
e = se.edge_analysis(0.084, book(0.70), age_sec=300)
assert e["disagreement_pts"] < -17, e
assert e["disagree_flag"] is True and e["model_ahead"] is False
assert e["mispriced"] is False  # legacy semantics preserved

# model ~55% up, market 40% -> D=+15 model-ahead
e = se.edge_analysis(0.22, book(0.40), age_sec=300)
assert e["disagree_flag"] and e["model_ahead"] and e["mispriced"]

# model ~45% (DOWN lean), market 60% -> D=-15, favored NO ahead
e = se.edge_analysis(-0.22, book(0.60), age_sec=300)
assert e["disagreement_pts"] < -14 and e["disagree_flag"]
assert e["model_ahead"] and e["favored_side"] == "NO"

# small disagreement -> no flag either way
e = se.edge_analysis(0.084, book(0.53), age_sec=300)
assert e["disagree_flag"] is False and e["model_ahead"] is False

# expiring suppresses both flags
e = se.edge_analysis(0.22, book(0.40), age_sec=600)
assert e["disagree_flag"] is False and e["model_ahead"] is False

# missing derivs -> None, not 0
assert se.derivs_score(None)[0] is None
assert se.derivs_score({})[0] is None
assert se.derivs_score({"funding_1h": None,
                        "open_interest": None})[0] is None
v, note = se.derivs_score({"funding_1h": 0.0001,
                           "open_interest": None})
assert v is not None and "OI unavailable" in note

print("test_audit21: all pass")
