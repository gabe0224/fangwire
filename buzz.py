#!/usr/bin/env python3
"""
Unusual-buzz anomaly detection — "is this coin suddenly being talked
about way more than usual, and if so, which way is the talk leaning?"

the maintainer's direction (2026-12-26): mainly looking for UNUSUAL buzz on
the social side. This module sits between the buzz sources
(buzz_sources.py engine-direct + social_feed.json mentions from the
playbook) and the scoring in keywords.py / signal_engine.py. It does
not place trades and does not fetch anything; pure functions plus a
small JSON baseline state.

How it works
------------
Per coin, per source, we keep a rolling history of that source's
volume metric across scans (buzz_baseline.json, capped at 200 scans
per series). Sources are never mixed into one number before scoring
— Stocktwits msgs/hour, /biz/ threads, HN hits/6h and social-feed
mentions live on totally different scales, so each gets its own
baseline and its own z-score, then the coin-level buzz z is the
MAXIMUM source z (a spike on any one venue is the event we care
about; averaging would dilute a real single-venue spike, and the
absolute floors below guard against one venue's noise).

Robust z-score (median / MAD):
    z = 0.6745 * (x - median) / MAD
Median/MAD instead of mean/std because buzz history is heavy-tailed:
one past mania scan would inflate std and blind us to the next spike.
0.6745 makes MAD comparable to std for normal data. If MAD == 0
(flat history, common for sparse sources like HN), fall back to a
Poisson-flavoured scale sqrt(median + 1): counts of rare events
fluctuate on roughly that scale, so z stays meaningful instead of
exploding to infinity on 0 -> 2.

Thresholds (starting guesses, to be judged by the paper log only):
    watch : z >= 2   (~top 2-3% if roughly normal; "pay attention")
    spike : z >= 3   (rare; "something is happening")
Both ALSO require absolute floors, because z alone lies on tiny
counts: x >= median + 3 AND x >= 5. A coin going 0 -> 4 HN hits is
not a buzz spike no matter what z says.

Cold start (honest labeling):
    history < 3 scans  -> z = None, ratio = None, label "cold_start"
    3 <= history < 8   -> no z; velocity ratio x / median only,
                          label "cold_start_ratio"; can raise "watch"
                          if ratio >= 3 and floors pass, never "spike"
    history >= 8       -> full robust z
Eight scans at 15-min cadence = 2 hours of baseline — still thin.
Treat early z-scores as provisional until ~50+ scans (label carries
history length so reports can say so).

How a spike modifies the call (the important part):
  Directional split comes from keywords.py bull_w / bear_w (or raw
  bull/bear counts): split = |bull - bear| / (bull + bear), so
  split >= 0.34 means at least ~2:1 one way.
  * Spike WITH directional split >= 0.34: the crowd is loud AND
    leaning one way -> amplify the social score in its existing
    direction by 1 + min(0.30, 0.05 + 0.10 * (z - 2)), capped x1.30,
    sign-preserving, clamped to [-1, 1]. (Watch-level: cap x1.10.)
    Amplification never flips sign and never creates direction
    from nothing: social score 0 stays 0.
  * Spike WITHOUT directional split (or no directional data):
    loud but undecided = volatility warning, not a signal. The
    NO TRADE zone widens for that coin: call threshold rises from
    base (0.22) by min(0.13, 0.04 * (z - 2)), capped at 0.35.
    (Watch-level undecided: +0.03.) Rationale: attention spikes
    precede moves in BOTH directions; betting into an undecided
    crowd at normal conviction is how you get whipsawed.
  * No watch/spike: no modification. Quiet buzz changes nothing.

State handling:
    state = load_state()                      # buzz_baseline.json
    result = assess(coin, volumes, state, bull_w=..., bear_w=...,
                    social_score=..., base_threshold=0.22)
    state = update_state(state, coin, volumes, ts)   # AFTER assessing
    save_state(state)
Assess always scores against PRIOR history only; update appends the
current scan. Sample/test runs must not call save_state (same rule
as social_baseline.json — fabricated data never pollutes baselines).

Self-test: python3 buzz.py --self-test   (synthetic history, no I/O
beyond printing; does not touch buzz_baseline.json)
"""
import json
import math
import os
import statistics
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BASELINE_PATH = os.path.join(HERE, "buzz_baseline.json")

WATCH_Z = 2.0
SPIKE_Z = 3.0
MIN_HISTORY_FOR_Z = 8
MIN_HISTORY_FOR_RATIO = 3
MAX_HISTORY = 200
ABS_FLOOR_X = 5          # volume must be at least this
ABS_FLOOR_OVER_MEDIAN = 3  # and at least median + this
DIRECTIONAL_SPLIT_MIN = 0.34   # ~2:1 bull:bear or bear:bull
COLD_RATIO_WATCH = 3.0


# --------------------------------------------------------------------------
# Core statistics (pure)
# --------------------------------------------------------------------------
def robust_z(x, history):
    """Robust z of x vs history, or None if history too short.
    Returns (z, median, scale)."""
    if len(history) < MIN_HISTORY_FOR_Z:
        return None, (statistics.median(history) if history else None), None
    med = statistics.median(history)
    mad = statistics.median([abs(v - med) for v in history])
    scale = mad / 0.6745 if mad > 0 else math.sqrt(med + 1.0)
    return (x - med) / scale, med, scale


def _floors_pass(x, med):
    return x >= ABS_FLOOR_X and (med is None or x >= med + ABS_FLOOR_OVER_MEDIAN)


def assess_source(x, history):
    """One (coin, source) volume vs its history.
    -> {level: none|watch|spike, z, ratio, median, history_n, label}"""
    n = len(history)
    med = statistics.median(history) if history else None
    ratio = (x / med) if (med and med > 0) else None
    if n < MIN_HISTORY_FOR_RATIO:
        return {"level": "none", "z": None, "ratio": None, "median": med,
                "history_n": n, "label": "cold_start"}
    if n < MIN_HISTORY_FOR_Z:
        level = ("watch" if (ratio is not None and ratio >= COLD_RATIO_WATCH
                             and _floors_pass(x, med)) else "none")
        return {"level": level, "z": None,
                "ratio": round(ratio, 2) if ratio is not None else None,
                "median": med, "history_n": n, "label": "cold_start_ratio"}
    z, med, _scale = robust_z(x, history)
    level = "none"
    if _floors_pass(x, med):
        if z >= SPIKE_Z:
            level = "spike"
        elif z >= WATCH_Z:
            level = "watch"
    return {"level": level, "z": round(z, 2),
            "ratio": round(ratio, 2) if ratio is not None else None,
            "median": med, "history_n": n, "label": "robust_z"}


def directional_split(bull, bear):
    """|bull-bear|/(bull+bear) in [0,1], or None if no directional data."""
    if bull is None or bear is None or (bull + bear) <= 0:
        return None
    return abs(bull - bear) / (bull + bear)


# --------------------------------------------------------------------------
# Coin-level assessment + score/threshold modification (pure)
# --------------------------------------------------------------------------
def assess(coin, volumes, state, bull_w=None, bear_w=None,
           social_score=None, base_threshold=0.22):
    """
    volumes: {source: volume_number} for this coin this scan, e.g.
             {"stocktwits": 19, "biz": 30, "hn": 2, "social_mentions": 14}
    state:   baseline state dict (see load_state); read-only here.
    Returns {
      coin, level, z (max source z or None), top_source,
      per_source: {source: assess_source(...)},
      split, directional: bool,
      social_score_adj, social_amplify_factor,
      call_threshold_adj, volatility_warning: bool,
      label, reason (human-readable, for Step 5 reporting),
    }
    """
    coin_state = state.get(coin, {})
    per_source = {}
    for source, x in (volumes or {}).items():
        if x is None:
            continue
        history = coin_state.get(source, {}).get("history", [])
        per_source[source] = dict(assess_source(float(x), history), x=x)

    # Coin level = highest level any source reached; z = max source z.
    rank = {"none": 0, "watch": 1, "spike": 2}
    level, top_source, z = "none", None, None
    for source, r in per_source.items():
        if rank[r["level"]] > rank[level] or (
                r["level"] == level and r["z"] is not None
                and (z is None or r["z"] > z)):
            level, top_source = r["level"], source
        if r["z"] is not None and (z is None or r["z"] > z):
            z = r["z"]
    if top_source is None and per_source:
        top_source = max(per_source,
                         key=lambda s: (per_source[s]["z"] is not None,
                                        per_source[s]["z"] or 0))

    split = directional_split(bull_w, bear_w)
    directional = split is not None and split >= DIRECTIONAL_SPLIT_MIN

    # Effective z for sizing the modification: the TOP source's z
    # (audit fix: max-z across sources could come from a source that
    # failed the absolute floors / never reached watch, inflating the
    # amplification/threshold sizing). Cold-start watch has no z, so
    # size it as a bare watch (z=2).
    top_z = per_source[top_source]["z"] if top_source in per_source else None
    z_eff = top_z if top_z is not None else (WATCH_Z if level == "watch" else 0.0)

    amplify = 1.0
    threshold = base_threshold
    vol_warning = False
    if level in ("watch", "spike") and directional:
        cap = 0.30 if level == "spike" else 0.10
        amplify = 1.0 + min(cap, 0.05 + 0.10 * max(0.0, z_eff - 2.0))
    elif level in ("watch", "spike"):
        vol_warning = True
        if level == "spike":
            threshold = min(0.35, base_threshold
                            + min(0.13, 0.04 * max(0.0, z_eff - 2.0)))
        else:
            threshold = base_threshold + 0.03

    social_adj = None
    if social_score is not None:
        social_adj = round(max(-1.0, min(1.0, social_score * amplify)), 3)

    labels = {r["label"] for r in per_source.values()}
    label = ("robust_z" if "robust_z" in labels else
             "cold_start_ratio" if "cold_start_ratio" in labels
             else "cold_start")

    if level == "none":
        reason = (f"buzz normal ({label})" if per_source
                  else "no buzz data this scan")
    elif directional:
        lean = "bullish" if (bull_w or 0) >= (bear_w or 0) else "bearish"
        reason = (f"BUZZ {level.upper()} on {top_source}"
                  f"{f' z={z}' if z is not None else ' (cold-start ratio)'}"
                  f", crowd leaning {lean} (split {split:.2f})"
                  f" -> social x{amplify:.2f}")
    else:
        reason = (f"BUZZ {level.upper()} on {top_source}"
                  f"{f' z={z}' if z is not None else ' (cold-start ratio)'}"
                  f", no directional split"
                  f"{'' if split is None else f' (split {split:.2f})'}"
                  f" -> volatility warning, call threshold "
                  f"{base_threshold:.2f}->{threshold:.2f}")

    return {"coin": coin, "level": level, "z": z, "top_source": top_source,
            "per_source": per_source,
            "split": round(split, 3) if split is not None else None,
            "directional": directional,
            "social_score_adj": social_adj,
            "social_amplify_factor": round(amplify, 3),
            "call_threshold_adj": round(threshold, 3),
            "volatility_warning": vol_warning,
            "label": label, "reason": reason}


# --------------------------------------------------------------------------
# Baseline state (buzz_baseline.json)
# --------------------------------------------------------------------------
def load_state(path=BASELINE_PATH):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state, path=BASELINE_PATH):
    with open(path, "w") as f:
        json.dump(state, f, indent=1)


def update_state(state, coin, volumes, ts=None):
    """Append this scan's volumes to history (call AFTER assess).
    Returns the mutated state for convenience."""
    ts = int(ts or time.time())
    coin_state = state.setdefault(coin, {})
    for source, x in (volumes or {}).items():
        if x is None:
            continue
        entry = coin_state.setdefault(source, {"history": [], "updated": ts})
        entry["history"] = (entry["history"] + [float(x)])[-MAX_HISTORY:]
        entry["updated"] = ts
    return state


# --------------------------------------------------------------------------
# Self-test (synthetic history; touches no files, no network)
# --------------------------------------------------------------------------
def _self_test():
    ok = []

    def check(name, cond, detail=""):
        ok.append(cond)
        print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")

    # History: typical stocktwits volume ~10, some variation
    hist = [8, 10, 12, 9, 11, 10, 13, 9, 10, 12, 8, 11]
    state = {"BTC": {"stocktwits": {"history": hist, "updated": 0}}}

    r = assess("BTC", {"stocktwits": 11}, state, bull_w=5, bear_w=1,
               social_score=0.4)
    check("normal volume -> no flag", r["level"] == "none", r["reason"])

    r = assess("BTC", {"stocktwits": 40}, state, bull_w=9, bear_w=1,
               social_score=0.4)
    check("spike + directional -> amplify capped x1.30",
          r["level"] == "spike" and r["social_amplify_factor"] == 1.30
          and r["social_score_adj"] == 0.52, r["reason"])

    r = assess("BTC", {"stocktwits": 40}, state, bull_w=5, bear_w=5,
               social_score=0.4)
    check("spike + no split -> vol warning, threshold up, no amplify",
          r["level"] == "spike" and r["volatility_warning"]
          and r["call_threshold_adj"] > 0.22
          and r["social_amplify_factor"] == 1.0, r["reason"])

    r = assess("BTC", {"stocktwits": 40}, state, social_score=0.0)
    check("spike + no directional data -> vol warning; 0 stays 0",
          r["volatility_warning"] and r["social_score_adj"] == 0.0,
          r["reason"])

    # Bearish lean amplifies bearish score (sign preserved)
    r = assess("BTC", {"stocktwits": 40}, state, bull_w=1, bear_w=9,
               social_score=-0.4)
    check("bearish spike amplifies negative score",
          r["social_score_adj"] == -0.52, r["reason"])

    # Sparse source floors: HN history mostly 0-1, x=4 must not spike
    state_hn = {"ZEC": {"hn": {"history": [0, 1, 0, 2, 1, 0, 1, 0, 1, 2],
                               "updated": 0}}}
    r = assess("ZEC", {"hn": 4}, state_hn, bull_w=3, bear_w=0)
    check("tiny counts blocked by absolute floor", r["level"] == "none",
          f"z={r['z']} {r['reason']}")
    r = assess("ZEC", {"hn": 25}, state_hn, bull_w=3, bear_w=0)
    check("genuinely large sparse-source jump spikes",
          r["level"] == "spike", r["reason"])

    # Cold start
    r = assess("SOL", {"stocktwits": 50}, {}, bull_w=9, bear_w=1)
    check("no history -> cold_start, no flag",
          r["level"] == "none" and r["label"] == "cold_start", r["reason"])
    state_cold = {"SOL": {"stocktwits": {"history": [5, 6, 5],
                                         "updated": 0}}}
    r = assess("SOL", {"stocktwits": 30}, state_cold, bull_w=9, bear_w=1,
               social_score=0.3)
    check("3-scan history -> ratio watch only, never spike",
          r["level"] == "watch" and r["label"] == "cold_start_ratio"
          and r["z"] is None, r["reason"])

    # Multi-source: max z wins, top_source named
    state_multi = {"XRP": {"stocktwits": {"history": hist, "updated": 0},
                           "biz": {"history": [20, 22, 19, 21, 20, 23,
                                               20, 21, 19, 22],
                                   "updated": 0}}}
    r = assess("XRP", {"stocktwits": 12, "biz": 80}, state_multi,
               bull_w=2, bear_w=8, social_score=-0.2)
    check("multi-source spike attributed to biz",
          r["level"] == "spike" and r["top_source"] == "biz", r["reason"])

    # State update appends and caps
    st = {}
    for i in range(5):
        update_state(st, "ETH", {"hn": i}, ts=1000 + i)
    check("update_state appends history",
          st["ETH"]["hn"]["history"] == [0.0, 1.0, 2.0, 3.0, 4.0])

    print(f"\n{sum(ok)}/{len(ok)} self-tests passed")
    return all(ok)


if __name__ == "__main__":
    import sys
    if "--self-test" in sys.argv:
        sys.exit(0 if _self_test() else 1)
    print(__doc__)
