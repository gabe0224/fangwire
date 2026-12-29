#!/usr/bin/env python3
"""Backtest rigor utilities for FANGWIRE (2.0 part A, 2026-12-29).

Stdlib only. Companion doc: BACKTEST_RIGOR.md. Nothing here touches
core scoring/logging; shadows stay zero weight; accuracy-only (no
fees/asks -- a rigorous accuracy CI still says nothing about edge
after spread/fees, which is a separate, harder test).

Why this exists, in FANGWIRE terms:
- Pooled coin-windows are NOT independent: 8-9 coins share a
  timestamp and move together (~75% same-direction at 15m). Naive
  binomial CIs on pooled n are ~2x too narrow. -> cluster bootstrap
  by window timestamp (or by day for slower clustering).
- Features look back (past-5, trailing-96) and labels look forward
  (next candle / same-window settlement). A train/test split that
  ignores this leaks. -> purged walk-forward splits with embargo.
- Dozens of signals x horizons x coins x regimes get screened; the
  best cell is a selection effect until corrected. -> Bonferroni /
  Holm / Benjamini-Hochberg, with an explicit test count.
- "52%" means nothing without the bar. -> baselines: coin flip,
  majority direction, momentum sign, fade sign, market-implied
  (Kalshi mid) where logged.
"""
import math
import random
from collections import defaultdict

Z95 = 1.959963984540054


# ----------------------------------------------------------------------
# Purged walk-forward splits with embargo
# ----------------------------------------------------------------------
def purged_walk_forward_splits(times, n_folds=5, embargo=0,
                               label_horizon=0, min_train_frac=0.2):
    """Expanding walk-forward folds over time-sorted samples.

    times: sample decision times (any monotone numeric unit, e.g. ms).
    The span is cut into n_folds+1 contiguous segments; fold k tests
    on segment k+1 and trains on everything before it, EXCEPT:
      - purge: training samples whose label window
        [t, t + label_horizon] reaches into the test segment are
        dropped (their outcome overlaps the test period);
      - embargo: training samples with t > test_start - embargo are
        dropped (extra gap for feature/label autocorrelation; use
        embargo >= longest feature lookback when features are
        computed on overlapping windows, or >= 1 window at minimum
        for same-window-graded voices).
    Returns list of dicts {fold, train_idx, test_idx, test_lo_time,
    test_hi_time, n_purged}. Indices refer to input order; input need
    not be sorted, but times must be the decision times.
    """
    times = list(times)
    n = len(times)
    if n_folds < 1 or n < n_folds + 1:
        raise ValueError("need n > n_folds")
    order = sorted(range(n), key=lambda i: times[i])
    seg = n // (n_folds + 1)
    folds = []
    for k in range(1, n_folds + 1):
        test_pos = order[k * seg:(k + 1) * seg if k < n_folds else n]
        if not test_pos:
            continue
        test_lo = min(times[i] for i in test_pos)
        test_hi = max(times[i] for i in test_pos)
        cutoff = test_lo - max(embargo, 0)
        train_idx, purged = [], 0
        for i in order[:k * seg]:
            if times[i] > cutoff or times[i] + label_horizon >= test_lo:
                purged += 1
            else:
                train_idx.append(i)
        if len(train_idx) < min_train_frac * n and k == 1:
            # still return the fold; caller decides. Flag it.
            pass
        folds.append(dict(fold=k, train_idx=train_idx,
                          test_idx=sorted(test_pos),
                          test_lo_time=test_lo, test_hi_time=test_hi,
                          n_purged=purged))
    return folds


def check_no_leakage(folds, times, label_horizon=0, embargo=0):
    """Assert-style verifier: no train label window touches its test
    segment and the embargo gap holds. Returns list of violations
    (empty = clean)."""
    bad = []
    for f in folds:
        for i in f["train_idx"]:
            if times[i] + label_horizon >= f["test_lo_time"]:
                bad.append((f["fold"], i, "label overlap"))
            if times[i] > f["test_lo_time"] - embargo:
                bad.append((f["fold"], i, "embargo"))
    return bad


# ----------------------------------------------------------------------
# Cluster bootstrap CIs
# ----------------------------------------------------------------------
def cluster_bootstrap_ci(values, clusters, stat="mean", n_boot=2000,
                         alpha=0.05, seed=12345):
    """Percentile bootstrap resampling whole clusters (e.g. all coins
    in one 15m window, or all windows in one day). values: per-sample
    numbers (0/1 correctness, Brier contribution, signed bps...).
    stat: 'mean' or a callable(list)->float.
    Returns dict(point, lo, hi, n, n_clusters, se_boot)."""
    values = list(values)
    clusters = list(clusters)
    if len(values) != len(clusters) or not values:
        raise ValueError("values/clusters mismatch or empty")
    by = defaultdict(list)
    for v, c in zip(values, clusters):
        by[c].append(v)
    keys = list(by)
    fn = (lambda xs: sum(xs) / len(xs)) if stat == "mean" else stat
    point = fn(values)
    boots = []
    if stat == "mean":
        # Fast path on cluster sums/counts (numpy if available,
        # chunked to bound memory; identical estimand).
        sums = [sum(by[k]) for k in keys]
        counts = [len(by[k]) for k in keys]
        try:
            import numpy as _np
            rng_np = _np.random.default_rng(seed)
            s_arr = _np.array(sums, dtype=float)
            c_arr = _np.array(counts, dtype=float)
            g = len(keys)
            done = 0
            while done < n_boot:
                b = min(100, n_boot - done)
                idx = rng_np.integers(0, g, size=(b, g))
                boots.extend((s_arr[idx].sum(axis=1)
                              / c_arr[idx].sum(axis=1)).tolist())
                done += b
        except ImportError:
            rng = random.Random(seed)
            g = len(keys)
            for _ in range(n_boot):
                ts = tc = 0.0
                for _ in range(g):
                    j = rng.randrange(g)
                    ts += sums[j]
                    tc += counts[j]
                boots.append(ts / tc)
    else:
        rng = random.Random(seed)
        for _ in range(n_boot):
            sample = []
            for _ in range(len(keys)):
                sample.extend(by[keys[rng.randrange(len(keys))]])
            boots.append(fn(sample))
    boots.sort()
    lo = boots[int((alpha / 2) * n_boot)]
    hi = boots[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    mean_b = sum(boots) / n_boot
    se = math.sqrt(sum((b - mean_b) ** 2 for b in boots) / n_boot)
    return dict(point=point, lo=lo, hi=hi, n=len(values),
                n_clusters=len(keys), se_boot=se, n_boot=n_boot)


def naive_binom_ci(wins, n, z=Z95):
    if n == 0:
        return (None, None)
    p = wins / n
    se = math.sqrt(p * (1 - p) / n)
    return (p - z * se, p + z * se)


def effective_n(values, clusters):
    """Rough design-effect effective sample size: n / DEFF where DEFF
    is estimated from the ratio of cluster-bootstrap variance to
    naive variance of the mean. Diagnostic only."""
    values = list(values)
    n = len(values)
    p = sum(values) / n
    var_naive = p * (1 - p) / n if 0 < p < 1 else None
    if not var_naive:
        return None
    boot = cluster_bootstrap_ci(values, clusters, n_boot=1000)
    deff = (boot["se_boot"] ** 2) / var_naive
    return dict(n=n, n_clusters=boot["n_clusters"], deff=deff,
                n_eff=n / deff if deff else None)


# ----------------------------------------------------------------------
# Multiple testing
# ----------------------------------------------------------------------
def bonferroni(pvals, alpha=0.05):
    """Returns (adjusted pvals, reject flags, per-test alpha).
    Use when ANY false claim is costly -- e.g. promoting a shadow."""
    m = len(pvals)
    adj = [min(1.0, p * m) for p in pvals]
    return adj, [p <= alpha / m for p in pvals], alpha / m if m else alpha


def holm(pvals, alpha=0.05):
    """Holm step-down: uniformly more powerful than Bonferroni, same
    family-wise guarantee. Returns (adjusted pvals in input order,
    reject flags)."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        val = min(1.0, (m - rank) * pvals[i])
        running = max(running, val)
        adj[i] = running
    return adj, [a <= alpha for a in adj]


def benjamini_hochberg(pvals, q=0.05):
    """BH FDR control: for screening many candidate signals where a
    known fraction of false leads is acceptable. Returns (adjusted
    pvals in input order, reject flags at FDR q)."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 1.0
    for rank in range(m - 1, -1, -1):
        i = order[rank]
        val = min(1.0, pvals[i] * m / (rank + 1))
        running = min(running, val)
        adj[i] = running
    return adj, [a <= q for a in adj]


def z_to_p_two_sided(z):
    return math.erfc(abs(z) / math.sqrt(2.0))


def accuracy_pvalue(wins, n, p0=0.5):
    """Two-sided normal-approx p for hit rate vs p0. Naive (ignores
    clustering) -- feed cluster-bootstrap CIs for decisions, use this
    only for screening counts."""
    if n == 0:
        return 1.0
    z = (wins / n - p0) / math.sqrt(p0 * (1 - p0) / n)
    return z_to_p_two_sided(z)


# ----------------------------------------------------------------------
# Baselines (accuracy-only)
# ----------------------------------------------------------------------
def baseline_random(n, seed=12345):
    """Expected accuracy of coin-flip calls: 50%, with the sampling
    sd a random caller would show at this n. Any voice inside
    50% +/- 1.96*sd is indistinguishable from random naively."""
    return dict(name="random", expected=0.5,
                sd=0.5 / math.sqrt(n) if n else None, n=n)


def baseline_majority(outcomes, train_outcomes=None):
    """Always call the train majority direction (honest version:
    majority chosen on train, applied to outcomes). Without train,
    uses outcomes themselves and flags in-sample."""
    outcomes = list(outcomes)
    src = list(train_outcomes) if train_outcomes is not None else outcomes
    up = sum(src) / len(src) >= 0.5
    acc = sum(1 for y in outcomes if (y == 1) == up) / len(outcomes)
    return dict(name="majority", direction="up" if up else "down",
                accuracy=acc, n=len(outcomes),
                in_sample=train_outcomes is None)


def baseline_sign(calls, outcomes, name="sign"):
    """Accuracy of sign calls in {-1,0,+1} vs outcomes {0,1};
    0 = no call (excluded, call rate reported). Momentum baseline =
    sign(prior return); fade baseline = -sign(prior return) or the
    %B/RSI fade sign. Same function, honest labels."""
    pairs = [(c, y) for c, y in zip(calls, outcomes) if c != 0]
    if not pairs:
        return dict(name=name, n=0, call_rate=0.0, accuracy=None)
    wins = sum(1 for c, y in pairs if (c > 0) == (y == 1))
    return dict(name=name, n=len(pairs), wins=wins,
                call_rate=len(pairs) / len(list(outcomes)),
                accuracy=wins / len(pairs))


def baseline_market_implied(mids, outcomes):
    """Market-implied baseline from logged Kalshi yes_mid: direction
    accuracy of sign(mid-0.5) (mid==0.5 excluded) and Brier of the
    mid itself. This is THE bar for a probability voice: beating 50%
    while losing to the mid is not information."""
    pairs = [(m, y) for m, y in zip(mids, outcomes)
             if m is not None and 0.0 < m < 1.0]
    if not pairs:
        return dict(name="market_implied", n=0)
    decided = [(m, y) for m, y in pairs if m != 0.5]
    wins = sum(1 for m, y in decided if (m > 0.5) == (y == 1))
    brier = sum((m - y) ** 2 for m, y in pairs) / len(pairs)
    return dict(name="market_implied", n=len(pairs),
                n_decided=len(decided),
                accuracy=wins / len(decided) if decided else None,
                brier=brier)


def beat_the_mid(probs, mids, outcomes):
    """Paired comparison vs market: mean Brier difference
    (voice - mid; negative = voice better) and directional
    disagreement record. No significance claim without a cluster
    bootstrap on the paired differences -- use
    cluster_bootstrap_ci on `brier_diff` with window clusters."""
    rows = [(p, m, y) for p, m, y in zip(probs, mids, outcomes)
            if p is not None and m is not None and 0.0 < m < 1.0]
    if not rows:
        return dict(n=0)
    diffs = [(p - y) ** 2 - (m - y) ** 2 for p, m, y in rows]
    disagree = [(p, m, y) for p, m, y in rows
                if (p >= 0.5) != (m >= 0.5) and m != 0.5]
    voice_right = sum(1 for p, m, y in disagree
                      if (p >= 0.5) == (y == 1))
    return dict(n=len(rows), mean_brier_diff=sum(diffs) / len(diffs),
                brier_diff=diffs,
                n_disagree=len(disagree),
                voice_right_when_disagree=voice_right,
                disagree_acc=(voice_right / len(disagree)
                              if disagree else None))


if __name__ == "__main__":
    # demo: clustered correctness (9 coins/window, correlated)
    rng = random.Random(3)
    vals, clus = [], []
    for w in range(300):
        window_up = rng.random() < 0.5
        for _coin in range(9):
            vals.append(1 if rng.random() < (0.62 if window_up else 0.42)
                        else 0)
            clus.append(w)
    wins, n = sum(vals), len(vals)
    print(f"acc {wins/n:.3f} n={n} naive CI {naive_binom_ci(wins, n)}")
    print("cluster CI", cluster_bootstrap_ci(vals, clus, n_boot=1000))
    print("effective n", effective_n(vals, clus))
    folds = purged_walk_forward_splits(list(range(1000)), n_folds=4,
                                       embargo=10, label_horizon=1)
    print("folds", [(f["fold"], len(f["train_idx"]),
                     len(f["test_idx"]), f["n_purged"]) for f in folds])
    print("leaks", check_no_leakage(folds, list(range(1000)), 1, 10))
