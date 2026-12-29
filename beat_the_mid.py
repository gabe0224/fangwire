#!/usr/bin/env python3
"""Beat-the-mid null test for FANGWIRE voices (2026-12-28).

Process lesson from successful prediction operations (market makers,
quant firms, AllAboutAI lockbox discipline): a voice only matters if
it adds information BEYOND the market price. Accuracy vs 50% is not
evidence -- the Kalshi mid already aggregates the crowd.

For each probabilistic voice we fit, on graded paper-log windows:

    logit(P(up)) = a + b*logit(kalshi_mid) + c*feature

where feature = logit(voice_p) - logit(kalshi_mid) for probability
voices (the voice's correction to the market), or the raw value for
directional shadows (fade, shift_watch). The null is c = 0: the
voice adds nothing once the market price is known.

Inference is cluster-robust by window close time: all 9 coins in the
same 15m window are highly correlated, so treating coin-windows as
independent would wildly overstate significance. We also report a
Bonferroni z threshold across the voices tested (trial counting --
with ~9 voices, one z>1.96 is expected by chance alone).

Shadow/measurement only. Nothing here changes live scoring; it is
the acceptance test a voice must pass (with the >=200 decided,
>=55% after fees bar) before promotion is even discussed.
"""
import math

EPS = 1e-4


def _logit(p):
    p = min(1 - EPS, max(EPS, p))
    return math.log(p / (1 - p))


def _sigmoid(x):
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def _solve3(A, b):
    """Solve 3x3 linear system by Gaussian elimination w/ pivoting."""
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        for r in range(3):
            if r != col:
                f = M[r][col] / M[col][col]
                for cc in range(col, 4):
                    M[r][cc] -= f * M[col][cc]
    return [M[i][3] / M[i][i] for i in range(3)]


def _inv3(A):
    cols = []
    for i in range(3):
        e = [0.0, 0.0, 0.0]
        e[i] = 1.0
        x = _solve3([row[:] for row in A], e)
        if x is None:
            return None
        cols.append(x)
    return [[cols[j][i] for j in range(3)] for i in range(3)]


def fit_logistic_clustered(samples):
    """samples: list of (x_mid_logit, feature, y, cluster_id).

    Returns dict(coef_c, se_c, z, n, n_clusters, logloss_gain) or
    None if degenerate. IRLS with a small ridge for stability;
    cluster-robust (sandwich) SE clustered on window close.
    logloss_gain = mean logloss(market-only nested fit) minus
    mean logloss(full fit), in nats/row; positive = voice helps.
    """
    n = len(samples)
    if n < 40:
        return None
    X = [[1.0, s[0], s[1]] for s in samples]
    y = [s[2] for s in samples]
    beta = [0.0, 1.0, 0.0]
    ridge = 1e-6
    for _ in range(50):
        grad = [0.0, 0.0, 0.0]
        hess = [[0.0] * 3 for _ in range(3)]
        for xi, yi in zip(X, y):
            p = _sigmoid(sum(b * v for b, v in zip(beta, xi)))
            w = max(p * (1 - p), 1e-9)
            for i in range(3):
                grad[i] += xi[i] * (yi - p)
                for j in range(3):
                    hess[i][j] += w * xi[i] * xi[j]
        for i in range(3):
            hess[i][i] += ridge
            grad[i] -= ridge * beta[i]
        step = _solve3(hess, grad)
        if step is None:
            return None
        beta = [b + s for b, s in zip(beta, step)]
        if max(abs(s) for s in step) < 1e-10:
            break
    # Cluster-robust sandwich: V = H^-1 (sum_g u_g u_g') H^-1
    hess = [[0.0] * 3 for _ in range(3)]
    scores = {}
    ll_full = 0.0
    for xi, yi, s in zip(X, y, samples):
        p = _sigmoid(sum(b * v for b, v in zip(beta, xi)))
        pc = min(1 - 1e-12, max(1e-12, p))
        ll_full += yi * math.log(pc) + (1 - yi) * math.log(1 - pc)
        w = max(p * (1 - p), 1e-9)
        for i in range(3):
            for j in range(3):
                hess[i][j] += w * xi[i] * xi[j]
        u = scores.setdefault(s[3], [0.0, 0.0, 0.0])
        for i in range(3):
            u[i] += xi[i] * (yi - p)
    hinv = _inv3(hess)
    if hinv is None:
        return None
    meat = [[0.0] * 3 for _ in range(3)]
    for u in scores.values():
        for i in range(3):
            for j in range(3):
                meat[i][j] += u[i] * u[j]
    # V = hinv @ meat @ hinv
    tmp = [[sum(hinv[i][k] * meat[k][j] for k in range(3))
            for j in range(3)] for i in range(3)]
    var = [[sum(tmp[i][k] * hinv[k][j] for k in range(3))
            for j in range(3)] for i in range(3)]
    g = len(scores)
    if g > 1:  # small-cluster correction
        corr = (g / (g - 1)) * ((n - 1) / max(n - 3, 1))
        var = [[v * corr for v in row] for row in var]
    se_c = math.sqrt(var[2][2]) if var[2][2] > 0 else float("inf")
    ll_mkt = _market_only_logloss(samples)
    return {
        "coef_c": beta[2], "se_c": se_c,
        "z": beta[2] / se_c if se_c > 0 else 0.0,
        "coef_b_mid": beta[1], "n": n, "n_clusters": g,
        "logloss_gain": (ll_full - ll_mkt) / n,
    }


def _market_only_logloss(samples):
    """Log-likelihood of logit(y) = a + b*logit(mid) (2-param IRLS
    via the 3-param fitter with feature zeroed would be singular,
    so do a tiny dedicated Newton loop)."""
    beta = [0.0, 1.0]
    for _ in range(50):
        grad = [0.0, 0.0]
        hess = [[0.0, 0.0], [0.0, 0.0]]
        for s in samples:
            xi = [1.0, s[0]]
            p = _sigmoid(beta[0] + beta[1] * s[0])
            w = max(p * (1 - p), 1e-9)
            for i in range(2):
                grad[i] += xi[i] * (s[2] - p)
                for j in range(2):
                    hess[i][j] += w * xi[i] * xi[j]
        det = hess[0][0] * hess[1][1] - hess[0][1] * hess[1][0]
        if abs(det) < 1e-12:
            break
        step = [(grad[0] * hess[1][1] - grad[1] * hess[0][1]) / det,
                (grad[1] * hess[0][0] - grad[0] * hess[1][0]) / det]
        beta = [b + s for b, s in zip(beta, step)]
        if max(abs(s) for s in step) < 1e-10:
            break
    ll = 0.0
    for s in samples:
        p = _sigmoid(beta[0] + beta[1] * s[0])
        pc = min(1 - 1e-12, max(1e-12, p))
        ll += s[2] * math.log(pc) + (1 - s[2]) * math.log(1 - pc)
    return ll


# voice name -> (extractor(row) -> p_up or None, kind)
# kind "prob": feature = logit(p) - logit(mid)
# kind "raw":  feature = raw directional value in [-1, 1]
VOICES = [
    ("core model_prob_up", lambda r: r.get("model_prob_up"), "prob"),
    ("ai_enhanced", lambda r: (r.get("shadow") or {}).get("ai_enhanced.p_up"), "prob"),
    ("allaboutai", lambda r: (r.get("shadow") or {}).get("allaboutai_correction.p_up"), "prob"),
    ("trade_model_5w", lambda r: (r.get("shadow") or {}).get("trade_model_5w.p_up"), "prob"),
    ("lgbm_blend", lambda r: (r.get("shadow") or {}).get("lgbm_5w.blend_p_up"), "prob"),
    ("settlement_har", lambda r: (r.get("shadow") or {}).get("settlement_prob_har.p_settle_up"), "prob"),
    ("ai_sentiment", lambda r: (r.get("shadow") or {}).get("ai_sentiment.p_up"), "prob"),
    ("meanrev_fade", lambda r: (r.get("shadow") or {}).get("meanrev_fade"), "raw"),
    ("shift_watch", lambda r: (r.get("shadow") or {}).get("shift_watch"), "raw"),
]


def beat_the_mid(rows_outcomes, close_time_fn):
    """rows_outcomes: list of (row, moved_up). Returns list of
    (name, result_dict) for voices with enough samples."""
    results = []
    for name, extract, kind in VOICES:
        samples = []
        for r, moved_up in rows_outcomes:
            k = r.get("kalshi_15m") or {}
            mid = k.get("yes_mid")
            v = extract(r)
            if mid is None or v is None or not (0.0 < mid < 1.0):
                continue
            # Audit fix: an invented mid from an empty/one-sided book
            # (bid 0 / ask 1 -> mid 0.50) is not market information.
            bid, ask = k.get("yes_bid"), k.get("yes_ask")
            if bid is not None and ask is not None and not (
                    0 < bid < ask < 1 and 100 * (ask - bid) <= 20):
                continue
            if kind == "prob":
                if not (0.0 < v < 1.0):
                    continue
                feat = _logit(v) - _logit(mid)
            else:
                feat = float(v)
            samples.append((_logit(mid), feat,
                            1.0 if moved_up else 0.0,
                            close_time_fn(r).isoformat()))
        res = fit_logistic_clustered(samples)
        if res is not None:
            results.append((name, res))
    return results


def print_beat_the_mid(rows_outcomes, close_time_fn):
    results = beat_the_mid(rows_outcomes, close_time_fn)
    if not results:
        return
    k = len(results)
    # Bonferroni two-sided 5% across k voices (normal approx via
    # a small table-free inversion: z for alpha=0.05/k)
    z_bonf = _z_for_alpha(0.05 / k)
    print("Beat-the-mid null test (does the voice add info beyond "
          "the Kalshi mid? logit(y)=a+b*logit(mid)+c*voice; "
          "cluster-robust SE by window; c>0 with z above the "
          f"Bonferroni bar {z_bonf:.2f} for {k} voices = real "
          "incremental signal, not crowd echo):")
    for name, r in results:
        verdict = ("BEATS MID" if r["z"] > z_bonf else
                   "suggestive" if r["z"] > 1.96 else
                   "no evidence beyond mid")
        print(f"  {name}: c={r['coef_c']:+.3f} (cluster SE "
              f"{r['se_c']:.3f}, z={r['z']:+.2f}, n={r['n']} rows / "
              f"{r['n_clusters']} windows, logloss gain "
              f"{r['logloss_gain']:+.4f} nats/row) — {verdict}")


def _z_for_alpha(alpha):
    """Two-sided normal quantile via Acklam's approximation."""
    p = 1 - alpha / 2
    a = [-3.969683028665376e+01, 2.209460984245205e+02,
         -2.759285104469687e+02, 1.383577518672690e+02,
         -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02,
         -1.556989798598866e+02, 6.680131188771972e+01,
         -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01,
         -2.400758277161838e+00, -2.549732539343734e+00,
         4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01,
         2.445134137142996e+00, 3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
