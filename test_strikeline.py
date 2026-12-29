#!/usr/bin/env python3
"""StrikeLine locks + 2-min end call synthetic tests."""
import locked_calls as lc

def row(t, typ, p, minute, cutoff=None):
    r = {"ticker": t, "coin": "BTC", "type": typ, "p_up": p,
         "minute": minute, "kalshi_mid": p, "ts": f"2026-12-29T09:{int(minute):02d}:00Z"}
    if cutoff: r["cutoff"] = cutoff
    return r

rows = [
    row("T1", "snapshot", 0.60, 8),                 # leaning
    row("T1", "crossing", 0.70, 9, 0.65),           # LOCK up min9
    row("T1", "crossing", 0.80, 10, 0.75),          # ignored, frozen
    row("T1", "snapshot", 0.45, 12),                # flip after lock
    row("T1", "late_call", 0.92, 13.5),             # late, flips back
    row("T2", "snapshot", 0.52, 13),                # sit out
    row("T3", "snapshot", 0.58, 13),                # leaning
]
reg = lc.build_registry(rows)
assert reg["T1"]["state"] == "LOCKED" and reg["T1"]["lock"]["minute"] == 9
assert reg["T1"]["lock"]["confidence"] == 0.70, reg["T1"]["lock"]
assert reg["T1"]["flips"] == 2, reg["T1"]["flips"]
assert reg["T2"]["state"] == "SIT OUT" and reg["T3"]["state"] == "LEANING"
g = lc.grade(reg, {"T1": "yes"})
assert g["locked_graded"] == {"n": 1, "hits": 1, "accuracy": 1.0}
assert g["by_lock_minute"][9]["accuracy"] == 1.0
assert g["by_confidence"]["70%+"]["n"] == 1
print("test_strikeline: PASS")

# Unlock/reverse: opposite 65% twice unlocks once; no flip back.
rows2 = [
    row("U1", "crossing", 0.70, 9, 0.65),    # lock UP
    row("U1", "snapshot", 0.34, 11),          # opp 66% streak 1
    row("U1", "snapshot", 0.40, 12),          # streak resets
    row("U1", "snapshot", 0.33, 13),          # streak 1
    row("U1", "snapshot", 0.30, 14),          # streak 2 -> unlock DOWN
    row("U1", "snapshot", 0.90, 14.5),        # cannot reverse back
    row("U2", "crossing", 0.30, 9, 0.65),    # lock DOWN
    row("U2", "snapshot", 0.76, 10),          # opp 76% fast unlock UP
    row("U3", "crossing", 0.70, 9, 0.65),    # lock UP, weak flip only
    row("U3", "snapshot", 0.45, 12),          # opp 55%: pressure, no unlock
]
reg2 = lc.build_registry(rows2)
assert reg2["U1"]["state"] == "REVERSED" and reg2["U1"]["unlock"]["to_up"] is False
assert reg2["U1"]["lock"]["up"] is True and reg2["U1"]["final_lock"]["up"] is False
assert reg2["U2"]["state"] == "REVERSED" and reg2["U2"]["final_lock"]["up"] is True
assert reg2["U3"]["state"] == "LOCKED" and reg2["U3"]["unlock"] is None
g2 = lc.grade(reg2, {"U1": "no", "U2": "yes", "U3": "yes"})
assert g2["unlocks"] == 2 and g2["unlocks_graded"] == 2, g2
assert g2["unlock_original"]["hits"] == 0 and g2["unlock_final"]["hits"] == 2, g2
assert g2["locked_graded"]["hits"] == 1 and g2["final_graded"]["hits"] == 3, g2
print("test_strikeline unlock: PASS")
