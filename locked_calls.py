#!/usr/bin/env python3
"""Locked-call registry (competitor-borrowed mechanism, 2026-12-29).

Borrowed from StrikeLine/QuarterLine/DegenHedge record discipline:
- One LOCK per coin+window: first settle-shadow crossing >=65% freezes the
  call (direction, minute, p_up, market mid at lock). Never edited.
- LEANING / SIT OUT states from snapshots that never lock.
- FLIP tracking: after a lock, snapshots crossing back over 50% against
  the lock are recorded (StrikeLine flip warnings, as data).
- UNLOCK/REVERSE (the maintainer 2026-12-29): opposite side >=65% on two
  consecutive observations, or >=75% once, unlocks the original call
  and re-locks opposite ONCE (hysteresis; no flip-flopping). Original
  lock, unlock event, and final call are graded separately.
- Confidence calibration buckets 60/70/80/90%+ (StrikeLine stats).
- Same-minute comparison: accuracy grouped by lock minute, so an 80%
  record at minute 12 is never compared to 65% at minute 2.
Reads settle_log.jsonl (append-only), grades vs Kalshi official results
via settle_predictor cache/API when available. Accuracy-only, no fees.
Usage: python3 locked_calls.py [--log path]
"""
import json, os, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "settle_log.jsonl")
LOCK_CUTOFF = 0.65
UNLOCK_CUTOFF = 0.65
UNLOCK_FAST = 0.75
UNLOCK_STREAK = 2

def load_rows(path=LOG):
    rows = []
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    return rows

def build_registry(rows):
    """{ticker: {coin, lock|None, state, flips, snapshots}} append-only
    semantics: earliest crossing >=LOCK_CUTOFF is the lock, frozen."""
    reg = {}
    for r in sorted(rows, key=lambda x: x.get("ts", "")):
        t = r.get("ticker")
        if not t:
            continue
        e = reg.setdefault(t, {"ticker": t, "coin": r.get("coin"),
                               "lock": None, "final_lock": None,
                               "unlock": None, "opp_streak": 0,
                               "flips": 0, "snapshots": 0,
                               "last_p_up": None})
        p = r.get("p_up")
        if r.get("type") == "snapshot":
            e["snapshots"] += 1
        if p is None:
            continue
        if e["lock"] is None and r.get("type") == "crossing" \
                and r.get("cutoff", 0) >= LOCK_CUTOFF:
            e["lock"] = {"up": p >= 0.5, "p_up": p,
                         "confidence": round(max(p, 1 - p), 4),
                         "minute": r.get("minute"),
                         "kalshi_mid": r.get("kalshi_mid"),
                         "ts": r.get("ts")}
            e["final_lock"] = dict(e["lock"])
        elif e["lock"] is not None:
            if e["unlock"] is None:
                opp = (1 - p) if e["lock"]["up"] else p
                e["opp_streak"] = e["opp_streak"] + 1 \
                    if opp >= UNLOCK_CUTOFF else 0
                if opp >= UNLOCK_FAST or e["opp_streak"] >= UNLOCK_STREAK:
                    e["unlock"] = {
                        "from_up": e["lock"]["up"],
                        "to_up": not e["lock"]["up"],
                        "p_up": p, "confidence": round(opp, 4),
                        "minute": r.get("minute"),
                        "kalshi_mid": r.get("kalshi_mid"),
                        "ts": r.get("ts"),
                        "reason": ("opposite side reached 75%+"
                                   if opp >= UNLOCK_FAST else
                                   "opposite side held 65%+ on two "
                                   "straight checks")}
                    e["final_lock"] = {
                        "up": e["unlock"]["to_up"], "p_up": p,
                        "confidence": round(opp, 4),
                        "minute": r.get("minute"),
                        "kalshi_mid": r.get("kalshi_mid"),
                        "ts": r.get("ts"), "reversed": True}
            # flip: probability crossed to the other side of 50%
            was_up = e["last_p_up"] is not None and e["last_p_up"] >= 0.5
            now_up = p >= 0.5
            if e["last_p_up"] is not None and was_up != now_up:
                e["flips"] += 1
        e["last_p_up"] = p
    for e in reg.values():
        if e["unlock"]:
            e["state"] = "REVERSED"
        elif e["lock"]:
            e["state"] = "LOCKED"
        elif e["last_p_up"] is not None and max(e["last_p_up"],
                                               1 - e["last_p_up"]) >= 0.55:
            e["state"] = "LEANING"
        else:
            e["state"] = "SIT OUT"
    return reg

def grade(reg, results):
    """results: {ticker: 'yes'|'no'} official. Returns summary dict."""
    locks = [e for e in reg.values() if e["lock"]
             and results.get(e["ticker"]) in ("yes", "no")]
    def acc(group, key="lock"):
        if not group:
            return None
        hits = sum(e[key]["up"] == (results[e["ticker"]] == "yes")
                   for e in group)
        return {"n": len(group), "hits": hits,
                "accuracy": round(hits / len(group), 4)}
    by_minute, by_conf = defaultdict(list), defaultdict(list)
    for e in locks:
        m = e["lock"]["minute"]
        if m is not None:
            by_minute[int(m)].append(e)
        c = e["lock"]["confidence"]
        bucket = "90%+" if c >= 0.9 else "80%+" if c >= 0.8 else \
            "70%+" if c >= 0.7 else "60%+"
        by_conf[bucket].append(e)
    unlocked = [e for e in locks if e.get("unlock")]
    return {"locked_graded": acc(locks),
            "final_graded": acc(locks, "final_lock"),
            "unlocks_graded": len(unlocked),
            "unlock_original": acc(unlocked),
            "unlock_final": acc(unlocked, "final_lock"),
            "by_lock_minute": {m: acc(g) for m, g in sorted(by_minute.items())},
            "by_confidence": {b: acc(by_conf[b]) for b in
                              ("60%+", "70%+", "80%+", "90%+") if b in by_conf},
            "states": {s: sum(1 for e in reg.values() if e["state"] == s)
                       for s in ("LOCKED", "REVERSED", "LEANING",
                                 "SIT OUT")},
            "unlocks": sum(1 for e in reg.values() if e.get("unlock")),
            "flips_after_lock": sum(e["flips"] for e in reg.values())}

def fetch_results(tickers):
    try:
        import settle_predictor as sp
        cache = sp.fetch_results(set(tickers))
        return {t: v.get("result") for t, v in cache.items()
                if isinstance(v, dict)}
    except Exception:
        return {}

if __name__ == "__main__":
    path = sys.argv[sys.argv.index("--log") + 1] if "--log" in sys.argv else LOG
    reg = build_registry(load_rows(path))
    results = {t: r for t, r in fetch_results(reg).items() if r}
    print(json.dumps(grade(reg, results), indent=2))
    print(f"registry: {len(reg)} windows, "
          f"{sum(1 for e in reg.values() if e['lock'])} locked "
          f"(lock = first >={LOCK_CUTOFF:.0%} crossing, frozen, append-only)")
