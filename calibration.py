#!/usr/bin/env python3
"""Probability calibration for FANGWIRE voices (2.0 part A, 2026-12-29).

Stdlib only (no numpy/sklearn): Platt scaling and isotonic regression
(PAVA) implemented directly, plus Brier / log-loss / ECE / reliability
buckets with Wilson intervals, grouped reports (coin / regime / any
label), and a walk-forward calibrator that fits ONLY on the past.

Accuracy-only context: this module says nothing about fees, asks or
edge. A calibrated probability is not a tradable edge; it only means
"when the voice says 55%, it happens ~55% of the time". Shadows stay
zero weight; nothing here touches core scoring or logging.

Conventions
-----------
- Inputs are parallel sequences: probs p in [0, 1] (P(up)) and binary
  outcomes y in {0, 1}. Probabilities are clipped to [eps, 1-eps]
  inside log-loss / logit transforms only; Brier uses raw p.
- Platt: p_cal = sigmoid(a * logit(p) + b), fit by Newton iterations
  with a small L2 prior on (a-1, b) so tiny samples shrink toward the
  identity instead of exploding. `fit_platt_scores` does the same on
  raw scores (p_cal = sigmoid(a * score + b), prior toward a=1, b=0).
- Isotonic: pool-adjacent-violators on (p, y) sorted by p, with
  optional Laplace smoothing of block rates toward the global base
  rate (helps tiny samples); prediction is a step function with
  linear interpolation between block centres optional (default step,
  clamped outside the fitted range).
- Walk-forward: expanding window. For each test block (by index or by
  time bucket), the calibrator is fit on all samples strictly before
  the block (minus an optional embargo count) and applied to the
  block. Samples before `min_train` are reported as uncalibrated
  (identity) and flagged, never silently fit on themselves.

Uncertainty: every bucket carries n and a Wilson 95% interval for the
observed rate. Bucket rates with n < 30 should be read as anecdotes;
the report marks them.
"""
import bisect
import math
from collections import defaultdict

EPS = 1e-6
Z95 = 1.959963984540054


# ----------------------------------------------------------------------
# basics
# ----------------------------------------------------------------------
def clip(p, eps=EPS):
    return min(1.0 - eps, max(eps, float(p)))


def sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z)) if z < 500 else 1.0
    e = math.exp(z)
    return e / (1.0 + e)


def logit(p):
    p = clip(p)
    return math.log(p / (1.0 - p))


def _check(probs, outcomes):
    probs = [float(p) for p in probs]
    outcomes = [int(y) for y in outcomes]
    if len(probs) != len(outcomes):
        raise ValueError("probs/outcomes length mismatch")
    if not probs:
        raise ValueError("empty sample")
    if any(y not in (0, 1) for y in outcomes):
        raise ValueError("outcomes must be 0/1")
    if any(not (0.0 <= p <= 1.0) for p in probs):
        raise ValueError("probs must be in [0, 1]")
    return probs, outcomes


# ----------------------------------------------------------------------
# metrics
# ----------------------------------------------------------------------
def brier(probs, outcomes):
    probs, outcomes = _check(probs, outcomes)
    return sum((p - y) ** 2 for p, y in zip(probs, outcomes)) / len(probs)


def logloss(probs, outcomes, eps=1e-15):
    probs, outcomes = _check(probs, outcomes)
    s = 0.0
    for p, y in zip(probs, outcomes):
        pc = min(1.0 - eps, max(eps, p))
        s += -(y * math.log(pc) + (1 - y) * math.log(1.0 - pc))
    return s / len(probs)


def accuracy(probs, outcomes):
    """Directional accuracy of sign(p - 0.5); p == 0.5 counts as up
    (matches grader tie=YES convention; report n_tie separately if it
    matters)."""
    probs, outcomes = _check(probs, outcomes)
    return sum(1 for p, y in zip(probs, outcomes)
               if (p >= 0.5) == (y == 1)) / len(probs)


def wilson_ci(wins, n, z=Z95):
    """Wilson score interval for a binomial rate."""
    if n == 0:
        return (None, None)
    phat = wins / n
    den = 1.0 + z * z / n
    centre = (phat + z * z / (2 * n)) / den
    half = z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def reliability_buckets(probs, outcomes, n_buckets=10, strategy="width"):
    """Reliability table. strategy='width': equal-width bins on [0,1];
    'quantile': equal-count bins (better when probs cluster near 0.5,
    which is exactly the FANGWIRE case). Empty bins are kept with n=0
    for width, dropped for quantile."""
    probs, outcomes = _check(probs, outcomes)
    pairs = sorted(zip(probs, outcomes))
    bins = []
    if strategy == "width":
        edges = [i / n_buckets for i in range(n_buckets + 1)]
        groups = [[] for _ in range(n_buckets)]
        for p, y in pairs:
            idx = min(n_buckets - 1, int(p * n_buckets))
            groups[idx].append((p, y))
        spans = [(edges[i], edges[i + 1]) for i in range(n_buckets)]
    elif strategy == "quantile":
        n = len(pairs)
        groups, spans = [], []
        for i in range(n_buckets):
            lo, hi = i * n // n_buckets, (i + 1) * n // n_buckets
            g = pairs[lo:hi]
            if g:
                groups.append(g)
                spans.append((g[0][0], g[-1][0]))
    else:
        raise ValueError(f"unknown strategy {strategy!r}")
    for (lo, hi), g in zip(spans, groups):
        n = len(g)
        if n == 0:
            bins.append(dict(lo=lo, hi=hi, n=0, mean_p=None, obs_rate=None,
                             ci_lo=None, ci_hi=None, small=True))
            continue
        wins = sum(y for _, y in g)
        ci_lo, ci_hi = wilson_ci(wins, n)
        bins.append(dict(
            lo=lo, hi=hi, n=n,
            mean_p=sum(p for p, _ in g) / n,
            obs_rate=wins / n, ci_lo=ci_lo, ci_hi=ci_hi,
            small=n < 30))
    return bins


def ece(probs, outcomes, n_buckets=10, strategy="width"):
    """Expected calibration error: n-weighted |mean_p - obs_rate|."""
    bins = reliability_buckets(probs, outcomes, n_buckets, strategy)
    total = sum(b["n"] for b in bins)
    return sum(b["n"] * abs(b["mean_p"] - b["obs_rate"])
               for b in bins if b["n"]) / total


def mce(probs, outcomes, n_buckets=10, strategy="width"):
    bins = reliability_buckets(probs, outcomes, n_buckets, strategy)
    vals = [abs(b["mean_p"] - b["obs_rate"]) for b in bins if b["n"]]
    return max(vals) if vals else None


def calibration_summary(probs, outcomes, n_buckets=10):
    """One-dict summary: n, base rate, mean p, Brier (+ skill vs base
    rate and vs 0.5), logloss, ECE/MCE (width and quantile), accuracy,
    and the width reliability table."""
    probs, outcomes = _check(probs, outcomes)
    n = len(probs)
    base = sum(outcomes) / n
    b = brier(probs, outcomes)
    b_base = brier([base] * n, outcomes)
    return dict(
        n=n, base_rate=base, mean_p=sum(probs) / n,
        brier=b, brier_base_rate=b_base, brier_naive50=0.25,
        brier_skill_vs_base=(1.0 - b / b_base) if b_base else None,
        logloss=logloss(probs, outcomes),
        ece_width=ece(probs, outcomes, n_buckets, "width"),
        ece_quantile=ece(probs, outcomes, n_buckets, "quantile"),
        mce_width=mce(probs, outcomes, n_buckets, "width"),
        accuracy=accuracy(probs, outcomes),
        buckets=reliability_buckets(probs, outcomes, n_buckets, "width"),
        buckets_quantile=reliability_buckets(probs, outcomes,
                                             n_buckets, "quantile"),
    )


def grouped_summary(probs, outcomes, groups, min_n=30):
    """calibration_summary per group label (coin, regime, ...).
    Groups under min_n are still returned but flagged small; do not
    rank voices on them."""
    probs, outcomes = _check(probs, outcomes)
    groups = list(groups)
    if len(groups) != len(probs):
        raise ValueError("groups length mismatch")
    by = defaultdict(lambda: ([], []))
    for p, y, g in zip(probs, outcomes, groups):
        by[g][0].append(p)
        by[g][1].append(y)
    out = {}
    for g in sorted(by, key=str):
        ps, ys = by[g]
        s = calibration_summary(ps, ys, n_buckets=5)
        s["small"] = len(ps) < min_n
        out[g] = s
    return out


# ----------------------------------------------------------------------
# Platt scaling
# ----------------------------------------------------------------------
class PlattCalibrator:
    """p_cal = sigmoid(a * logit(p) + b). a<1 shrinks toward 0.5
    (overconfident voice), a>1 sharpens, b shifts the base rate."""

    def __init__(self, a=1.0, b=0.0, n_train=0):
        self.a, self.b, self.n_train = a, b, n_train

    def predict_one(self, p):
        return sigmoid(self.a * logit(p) + self.b)

    def predict(self, probs):
        return [self.predict_one(p) for p in probs]

    def __repr__(self):
        return f"PlattCalibrator(a={self.a:.4f}, b={self.b:.4f}, n={self.n_train})"


def _fit_logistic_1d(xs, outcomes, prior_centre, prior_strength):
    """Newton fit of sigmoid(a*x+b) with Gaussian prior
    prior_strength * ((a-ca)^2 + (b-cb)^2) / 2. prior_strength is in
    pseudo-observation units; 2.0 is a gentle shrink."""
    a, b = prior_centre
    ca, cb = prior_centre
    lam = float(prior_strength)
    for _ in range(100):
        ga = gb = haa = hab = hbb = 0.0
        for x, y in zip(xs, outcomes):
            p = sigmoid(a * x + b)
            r = p - y
            w = max(p * (1.0 - p), 1e-12)
            ga += r * x
            gb += r
            haa += w * x * x
            hab += w * x
            hbb += w
        ga += lam * (a - ca)
        gb += lam * (b - cb)
        haa += lam
        hbb += lam
        det = haa * hbb - hab * hab
        if abs(det) < 1e-18:
            break
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        a -= da
        b -= db
        if abs(da) < 1e-12 and abs(db) < 1e-12:
            break
    return a, b


def fit_platt(probs, outcomes, prior_strength=2.0):
    probs, outcomes = _check(probs, outcomes)
    xs = [logit(p) for p in probs]
    a, b = _fit_logistic_1d(xs, outcomes, (1.0, 0.0), prior_strength)
    return PlattCalibrator(a, b, len(probs))


class PlattScoreCalibrator:
    """p_cal = sigmoid(a * score + b) for raw scores (e.g. composite
    in [-1, 1]). The live model_prob_up map is this with a=0.95-ish
    slope fixed a priori; fitting (a, b) on paper data is the honest
    replacement, walk-forward only."""

    def __init__(self, a=1.0, b=0.0, n_train=0):
        self.a, self.b, self.n_train = a, b, n_train

    def predict_one(self, score):
        return sigmoid(self.a * float(score) + self.b)

    def predict(self, scores):
        return [self.predict_one(s) for s in scores]

    def __repr__(self):
        return (f"PlattScoreCalibrator(a={self.a:.4f}, b={self.b:.4f}, "
                f"n={self.n_train})")


def fit_platt_scores(scores, outcomes, prior_strength=2.0):
    scores = [float(s) for s in scores]
    outcomes = [int(y) for y in outcomes]
    if len(scores) != len(outcomes) or not scores:
        raise ValueError("scores/outcomes mismatch or empty")
    a, b = _fit_logistic_1d(scores, outcomes, (1.0, 0.0), prior_strength)
    return PlattScoreCalibrator(a, b, len(scores))


# ----------------------------------------------------------------------
# Isotonic regression (PAVA)
# ----------------------------------------------------------------------
class IsotonicCalibrator:
    """Monotone step calibrator. blocks: list of (p_lo, p_hi, rate, n).
    Prediction: rate of the block containing p; outside the fitted
    range, the nearest block's rate (clamped, never extrapolated)."""

    def __init__(self, blocks, n_train=0, base_rate=0.5):
        self.blocks = blocks
        self._his = [b[1] for b in blocks]
        self.n_train = n_train
        self.base_rate = base_rate

    def predict_one(self, p):
        if not self.blocks:
            return self.base_rate
        idx = bisect.bisect_left(self._his, p)
        if idx >= len(self.blocks):
            idx = len(self.blocks) - 1
        return self.blocks[idx][2]

    def predict(self, probs):
        return [self.predict_one(p) for p in probs]

    def __repr__(self):
        return (f"IsotonicCalibrator(blocks={len(self.blocks)}, "
                f"n={self.n_train})")


def fit_isotonic(probs, outcomes, smoothing=1.0):
    """PAVA with Laplace-style smoothing: each block rate is
    (wins + smoothing*base) / (n + smoothing). smoothing=0 is pure
    isotonic (can output exact 0/1 on tiny samples -- dangerous for
    log-loss; default 1.0)."""
    probs, outcomes = _check(probs, outcomes)
    base = sum(outcomes) / len(outcomes)
    pairs = sorted(zip(probs, outcomes))
    # aggregate identical probs first
    agg = []
    for p, y in pairs:
        if agg and agg[-1][0] == p:
            agg[-1][1] += y
            agg[-1][2] += 1
        else:
            agg.append([p, y, 1])
    # PAVA stack: [p_lo, p_hi, wins, n]. Smoothing enters as prior
    # pseudo-counts per aggregated point (wins + s*base, n + s) so
    # pooled block rates stay monotone -- smoothing after PAVA would
    # break monotonicity for small blocks.
    stack = []
    for p, wins, n in agg:
        stack.append([p, p, float(wins) + smoothing * base, n + smoothing])
        while len(stack) >= 2:
            a_, b_ = stack[-2], stack[-1]
            if a_[2] / a_[3] <= b_[2] / b_[3]:
                break
            stack[-2:] = [[a_[0], b_[1], a_[2] + b_[2], a_[3] + b_[3]]]
    blocks = []
    for lo, hi, wins, n in stack:
        blocks.append((lo, hi, min(1.0, max(0.0, wins / n)), n))
    return IsotonicCalibrator(blocks, len(probs), base)


# ----------------------------------------------------------------------
# Walk-forward calibration (fit on past only)
# ----------------------------------------------------------------------
def walk_forward_calibrate(probs, outcomes, method="platt",
                           min_train=200, block=100, embargo=0,
                           prior_strength=2.0, smoothing=1.0):
    """Expanding-window calibration in sample order (caller sorts by
    time). Returns dict with calibrated probs aligned to input
    (identity + flagged where train < min_train), per-block fit info,
    and summaries for raw vs calibrated over the calibrated region
    only -- comparing on the same rows, never mixing regions.

    embargo: drop the most recent `embargo` training samples before
    each block (label-overlap guard; see backtest_rigor.py)."""
    probs, outcomes = _check(probs, outcomes)
    n = len(probs)
    cal = list(probs)
    fitted = [False] * n
    blocks_info = []
    start = min_train
    while start < n:
        end = min(n, start + block)
        train_end = start - embargo
        if train_end >= 20:
            tp, ty = probs[:train_end], outcomes[:train_end]
            if method == "platt":
                model = fit_platt(tp, ty, prior_strength)
            elif method == "isotonic":
                model = fit_isotonic(tp, ty, smoothing)
            else:
                raise ValueError(f"unknown method {method!r}")
            for i in range(start, end):
                cal[i] = model.predict_one(probs[i])
                fitted[i] = True
            blocks_info.append(dict(
                test_lo=start, test_hi=end, train_n=train_end,
                model=repr(model)))
        start = end
    idx = [i for i in range(n) if fitted[i]]
    out = dict(calibrated=cal, fitted=fitted, blocks=blocks_info,
               method=method, min_train=min_train, block=block,
               embargo=embargo)
    if idx:
        rp = [probs[i] for i in idx]
        cp = [cal[i] for i in idx]
        yy = [outcomes[i] for i in idx]
        out["eval_n"] = len(idx)
        out["raw"] = calibration_summary(rp, yy)
        out["cal"] = calibration_summary(cp, yy)
    else:
        out["eval_n"] = 0
        out["raw"] = out["cal"] = None
    return out


def format_summary(name, s):
    """Compact one-voice text block for reports."""
    if s is None:
        return f"{name}: no evaluated rows"
    lines = [
        f"{name}: n={s['n']} base={s['base_rate']:.3f} "
        f"mean_p={s['mean_p']:.3f} acc={s['accuracy'] * 100:.2f}% "
        f"Brier={s['brier']:.4f} (base {s['brier_base_rate']:.4f}, "
        f"skill {s['brier_skill_vs_base']:+.3f}) "
        f"logloss={s['logloss']:.4f} ECEw={s['ece_width']:.4f} "
        f"ECEq={s['ece_quantile']:.4f}",
    ]
    for b in s["buckets"]:
        if b["n"] == 0:
            continue
        flag = " (small n)" if b["small"] else ""
        lines.append(
            f"  [{b['lo']:.2f},{b['hi']:.2f}) n={b['n']:>6} "
            f"mean_p={b['mean_p']:.3f} obs={b['obs_rate']:.3f} "
            f"CI[{b['ci_lo']:.3f},{b['ci_hi']:.3f}]{flag}")
    return "\n".join(lines)


if __name__ == "__main__":
    # tiny self-demo on synthetic miscalibrated data
    import random
    rng = random.Random(7)
    ps, ys = [], []
    for _ in range(4000):
        true_p = 0.5 + rng.uniform(-0.08, 0.08)
        ps.append(min(0.99, max(0.01, 0.5 + (true_p - 0.5) * 3)))  # overconfident
        ys.append(1 if rng.random() < true_p else 0)
    print(format_summary("raw (overconfident x3)", calibration_summary(ps, ys)))
    wf = walk_forward_calibrate(ps, ys, "platt", min_train=1000, block=500)
    print(format_summary("walk-forward Platt", wf["cal"]))
    print("blocks:", wf["blocks"][-1])
