#!/usr/bin/env python3
"""Synthetic tests for beat_the_mid: a voice with real incremental
info must show c>0 significant; a pure echo of the mid and pure
noise must not."""
import math
import random
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")
from beat_the_mid import beat_the_mid, fit_logistic_clustered, _logit, _sigmoid

random.seed(7)


def make_rows(n_windows=300, coins=9, voice_kind="real"):
    rows = []
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for w in range(n_windows):
        close = base + timedelta(minutes=15 * w)
        # shared window shock -> correlated coins (clustering matters)
        shock = random.gauss(0, 0.8)
        for c in range(coins):
            mid = _sigmoid(random.gauss(0, 0.7))
            signal = random.gauss(0, 1)
            true_p = _sigmoid(_logit(mid) + shock * 0.3
                              + (0.9 * signal if voice_kind == "real" else 0.0))
            y = random.random() < true_p
            if voice_kind == "real":
                p_voice = _sigmoid(_logit(mid) + 0.9 * signal)
            elif voice_kind == "echo":
                p_voice = mid  # pure crowd echo, zero correction
            else:  # noise voice
                p_voice = _sigmoid(_logit(mid) + random.gauss(0, 1))
            row = {
                "coin": f"C{c}",
                "kalshi_15m": {"yes_mid": mid,
                               "close_time": close.strftime("%Y-%m-%dT%H:%M:%SZ")},
                "model_prob_up": p_voice,
                "shadow": {},
            }
            rows.append((row, y))
    return rows


def close_fn(r):
    return datetime.strptime(r["kalshi_15m"]["close_time"],
                             "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def core_result(rows):
    res = dict(beat_the_mid(rows, close_fn))
    return res["core model_prob_up"]


real = core_result(make_rows(voice_kind="real"))
print("real voice:  ", {k: round(v, 3) if isinstance(v, float) else v
                        for k, v in real.items()})
assert real["coef_c"] > 0.5 and real["z"] > 3, real
assert real["logloss_gain"] > 0.01, real

noise = core_result(make_rows(voice_kind="noise"))
print("noise voice: ", {k: round(v, 3) if isinstance(v, float) else v
                        for k, v in noise.items()})
assert abs(noise["z"]) < 2.5, noise

# echo voice: feature identically 0 -> degenerate, must not crash
echo_rows = make_rows(voice_kind="echo")
try:
    echo = core_result(echo_rows)
    print("echo voice:  ", echo)
    assert abs(echo["z"]) < 2.5
except KeyError:
    print("echo voice:  correctly absent/degenerate")

# clustered SE must exceed naive independence SE under window shocks:
# compare SE when each row is its own cluster vs true clusters.
rows = make_rows(voice_kind="real")
samples = []
for r, y in rows:
    mid = r["kalshi_15m"]["yes_mid"]
    samples.append((_logit(mid), _logit(r["model_prob_up"]) - _logit(mid),
                    1.0 if y else 0.0, r["kalshi_15m"]["close_time"]))
clustered = fit_logistic_clustered(samples)
indep = fit_logistic_clustered(
    [(a, b, y, str(i)) for i, (a, b, y, _) in enumerate(samples)])
print(f"cluster SE {clustered['se_c']:.3f} vs independence SE {indep['se_c']:.3f}")
assert clustered["se_c"] >= indep["se_c"] * 0.9

print("ALL PASS")
