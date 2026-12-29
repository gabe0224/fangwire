#!/usr/bin/env python3
"""Past-5-window trade model backtest + entry-minute simulation.

the maintainer 2026-12-27: game out the 15m window from the past 5 windows,
predict the next 15m, recommend an entry time.

Method (honest by construction):
- Outcome = next 15m candle close > open (Binance proxy; Kalshi settles
  on 60s CF Benchmarks averages, so this is direction, not settlement).
- Features use only the 5 completed windows before the outcome window,
  plus trailing-96-window volatility/volume normalisation and 20-window
  Bollinger/RSI context (normalisers, disclosed).
- Ridge-logistic, expanding walk-forward over 5 calendar folds
  (train on earlier folds only). Comparators: naive 50%, prior-candle
  fade, Bollinger/RSI fade (the known 54.4% signal), hand reversal
  kernel, and a Markov state table (last sign x streak x vol regime).
- Entry timing: BTC 1m, 180d. Model coefficients trained only on data
  before the 1m sample. Market price proxy = zero-drift settlement fair
  value (distance-to-strike / HAR vol / TWAP time) + half the typical
  spread for that minute (spread lifecycle: min1 2.2c, min2-9 1.7c,
  min10 2.0c assumed). Taker fee 0.07p(1-p); maker fee 0 (verified
  quadratic series). Maker fills modelled optimistic (at mid) and
  pessimistic (fill only on 1c trade-through within 2m = adverse
  selection). No historical Kalshi book exists in our cache, so entry
  EV is a simulation against a fair-market proxy, NOT measured edge.
"""
import json, math, os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
COINS = ["BTC", "ETH", "SOL", "HYPE", "XRP", "NEAR", "BNB", "ZEC"]
FEATURES = [
    "ret_lag1", "ret_lag2", "ret_lag3", "ret_lag4", "ret_lag5",
    "cum5", "clv_w", "clv_x_ret1", "range_last", "volz_last",
    "volz_mean5", "upcount", "streak", "flips", "volreg_x_fade",
    "volreg", "pctb_c", "rsi_c", "vwap5_dev", "ret1_x_volz",
]
LAMBDA = 300.0  # strong ridge: signal is thin, variance is the enemy


def load(coin, interval="15m", days="730d"):
    p = os.path.join(HERE, "kline_cache", f"{coin}_{interval}_{days}.json")
    d = json.load(open(p))
    a = np.array(d["candles"], dtype=float)
    return a  # t,o,h,l,c,vol,qv,taker_qv


def rolling_mean(x, w):
    cs = np.concatenate([[0.0], np.cumsum(x)])
    out = np.full(len(x), np.nan)
    out[w - 1:] = (cs[w:] - cs[:-w]) / w
    return out


def rolling_std(x, w):
    m = rolling_mean(x, w)
    m2 = rolling_mean(x * x, w)
    return np.sqrt(np.maximum(m2 - m * m, 0))


def rsi_series(closes, period=14):
    out = np.full(len(closes), 50.0)
    gains = np.maximum(np.diff(closes), 0)
    losses = np.maximum(-np.diff(closes), 0)
    if len(gains) < period:
        return out
    ag = gains[:period].mean(); al = losses[:period].mean()
    for i in range(period, len(gains)):
        ag = (ag * (period - 1) + gains[i]) / period
        al = (al * (period - 1) + losses[i]) / period
        out[i + 1] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def build_rows(coin):
    """Rows for every outcome candle i>=120: features from i-5..i-1."""
    a = load(coin)
    t, o, h, l, c, qv, tqv = a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 6], a[:, 7]
    n = len(a)
    ret_cc = np.zeros(n); ret_cc[1:] = np.log(c[1:] / c[:-1])
    ret_win = np.log(c / o)
    sigma = rolling_std(ret_cc, 96)          # sigma[i-1] known pre-window i
    logqv = np.log(np.maximum(qv, 1e-9))
    volz = (logqv - rolling_mean(logqv, 96)) / np.maximum(rolling_std(logqv, 96), 1e-9)
    clv = np.where(h > l, ((c - l) - (h - c)) / np.maximum(h - l, 1e-12), 0.0)
    rng = np.log(h / np.maximum(l, 1e-12))
    ma20 = rolling_mean(c, 20); sd20 = rolling_std(c, 20)
    pctb = np.where(sd20 > 0, (c - (ma20 - 2 * sd20)) / (4 * np.maximum(sd20, 1e-12)), 0.5)
    rsi = rsi_series(c)
    rv5 = np.sqrt(rolling_mean(ret_cc ** 2, 5))
    rv96 = np.sqrt(rolling_mean(ret_cc ** 2, 96))
    tp = (h + l + c) / 3
    rows = []
    for i in range(120, n):
        j = i - 1  # last completed window
        sig = max(sigma[j], 1e-5)
        lags = [ret_win[j - k] for k in range(5)]          # lag1..lag5
        z = [math.tanh(x / sig) for x in lags]
        cum5 = math.log(c[j] / o[j - 4])
        cum5z = math.tanh(cum5 / (sig * math.sqrt(5)))
        clvs = [clv[j - k] for k in range(5)]
        clv_w = 0.40 * clvs[0] + 0.25 * clvs[1] + 0.15 * clvs[2] + 0.10 * clvs[3] + 0.10 * clvs[4]
        signs = [1 if x > 0 else -1 if x < 0 else 0 for x in lags]
        upcount = sum(1 for s in signs if s > 0)
        streak = 0
        for s in signs:
            if s != 0 and (streak == 0 or (s > 0) == (streak > 0)):
                streak += s
            else:
                break
        flips = sum(1 for k in range(4) if signs[k] * signs[k + 1] < 0)
        volreg = math.tanh(math.log(max(rv5[j], 1e-9) / max(rv96[j], 1e-9)))
        w5 = slice(j - 4, j + 1)
        vwap5 = float(np.sum(tp[w5] * qv[w5]) / max(np.sum(qv[w5]), 1e-9))
        vz = [float(volz[j - k]) for k in range(5)]
        feat = [
            z[0], z[1], z[2], z[3], z[4], cum5z, clv_w,
            clvs[0] * abs(z[0]),
            math.tanh((rng[j] / sig - 1.5) / 1.5),
            math.tanh(vz[0] / 2), math.tanh(np.mean(vz) / 2),
            (upcount - 2.5) / 2.5, max(-3, min(3, streak)) / 3,
            (flips - 2) / 2, volreg * (-cum5z), volreg,
            max(-1.5, min(1.5, (pctb[j] - 0.5) * 2)),
            (rsi[j] - 50) / 50,
            math.tanh(math.log(c[j] / vwap5) / sig),
            z[0] * math.tanh(vz[0] / 2),
        ]
        y = 1 if c[i] > o[i] else 0 if c[i] < o[i] else -1
        if y < 0:
            continue
        fade = 0
        if (pctb[j] < 0 or rsi[j] <= 30) and not (pctb[j] > 1 or rsi[j] >= 70):
            fade = 1
        elif (pctb[j] > 1 or rsi[j] >= 70) and not (pctb[j] < 0 or rsi[j] <= 30):
            fade = -1
        rows.append({
            "coin": coin, "t": int(t[i]), "x": feat, "y": y,
            "fade": fade, "prior_sign": signs[0], "streak": streak,
            "quiet": bool(rv5[j] < 0.8 * rv96[j]),
            "storm": bool(rv5[j] > 1.2 * rv96[j]),
            "sigma15": float(sig),
        })
    return rows


def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def fit_ridge_logistic(X, y, lam=LAMBDA, iters=60):
    Xb = np.column_stack([np.ones(len(X)), X])
    beta = np.zeros(Xb.shape[1])
    pen = np.eye(Xb.shape[1]) * lam; pen[0, 0] = 0
    for _ in range(iters):
        p = sigmoid(Xb @ beta)
        W = np.maximum(p * (1 - p), 1e-9)
        g = Xb.T @ (p - y) + pen @ beta
        H = (Xb.T * W) @ Xb + pen
        step = np.linalg.solve(H, g)
        beta -= step
        if np.max(np.abs(step)) < 1e-10:
            break
    return beta


def predict(beta, X):
    return sigmoid(np.column_stack([np.ones(len(X)), X]) @ beta)


def hand_kernel_p(rows):
    w = [0.45, 0.24, 0.15, 0.09, 0.07]
    out = []
    for r in rows:
        x = r["x"]
        score = -sum(w[k] * x[k] for k in range(5)) - 0.35 * x[5] - 0.20 * x[6]
        out.append(1 / (1 + math.exp(-0.9 * score)))
    return np.array(out)


def markov_fit_predict(train, test):
    """P(up | last sign, |streak|>=2, quiet/storm/normal), Laplace."""
    from collections import defaultdict
    cnt = defaultdict(lambda: [1.0, 2.0])  # wins,total prior 50%
    def key(r):
        regime = "quiet" if r["quiet"] else "storm" if r["storm"] else "normal"
        return (r["prior_sign"], abs(r["streak"]) >= 2, regime)
    for r in train:
        k = key(r); cnt[k][0] += r["y"]; cnt[k][1] += 1
    return np.array([cnt[key(r)][0] / cnt[key(r)][1] for r in test])


def metrics(p, y, label):
    y = np.asarray(y, float); p = np.asarray(p, float)
    acc = np.mean((p > 0.5) == (y > 0.5))
    brier = np.mean((p - y) ** 2)
    ll = -np.mean(y * np.log(np.clip(p, 1e-9, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-9, 1)))
    # AUC via ranks
    order = np.argsort(p); ranks = np.empty(len(p)); ranks[order] = np.arange(len(p))
    # average ranks for ties (approx: fine at this n)
    npos, nneg = y.sum(), len(y) - y.sum()
    auc = (ranks[y == 1].sum() - npos * (npos - 1) / 2) / (npos * nneg)
    print(f"{label:<28} n={len(y):>7} acc={acc*100:5.2f}%  Brier={brier:.4f}  logloss={ll:.4f}  AUC={auc:.4f}")
    return {"n": int(len(y)), "acc": float(acc), "brier": float(brier),
            "logloss": float(ll), "auc": float(auc)}


def selective(p, y, thr):
    m = np.abs(p - 0.5) >= thr
    if m.sum() == 0:
        return None
    acc = np.mean((p[m] > 0.5) == (np.asarray(y)[m] > 0.5))
    print(f"  selective |p-.5|>={thr:.2f}: n={int(m.sum())} ({m.mean()*100:.1f}% of windows) acc={acc*100:.2f}%")
    return {"thr": thr, "n": int(m.sum()), "acc": float(acc)}


def main():
    all_rows = []
    for coin in COINS:
        r = build_rows(coin)
        print(coin, len(r), "rows")
        all_rows += r
    all_rows.sort(key=lambda r: r["t"])
    ts = np.array([r["t"] for r in all_rows])
    bounds = [np.quantile(ts, q) for q in (0, .2, .4, .6, .8, 1.0)]
    print("fold bounds (UTC):", [str(np.datetime64(int(b), 'ms')) for b in bounds])

    oos_rows, oos_p, oos_hand, oos_markov = [], [], [], []
    fold_betas = []
    for k in range(1, 5):
        train = [r for r in all_rows if r["t"] < bounds[k]]
        test = [r for r in all_rows if bounds[k] <= r["t"] < bounds[k + 1] or (k == 4 and r["t"] == bounds[5])]
        Xtr = np.array([r["x"] for r in train]); ytr = np.array([r["y"] for r in train], float)
        Xte = np.array([r["x"] for r in test]); yte = np.array([r["y"] for r in test], float)
        beta = fit_ridge_logistic(Xtr, ytr)
        fold_betas.append(beta)
        p = predict(beta, Xte)
        print(f"\n-- fold {k+1} test (train n={len(train)}) --")
        metrics(p, yte, "ridge-logistic past5")
        metrics(hand_kernel_p(test), yte, "hand reversal kernel")
        metrics(markov_fit_predict(train, test), yte, "markov state table")
        oos_rows += test; oos_p += list(p)
        oos_hand += list(hand_kernel_p(test))
        oos_markov += list(markov_fit_predict(train, test))

    y = np.array([r["y"] for r in oos_rows], float)
    p = np.array(oos_p)
    print("\n=== POOLED WALK-FORWARD OOS (folds 2-5) ===")
    res = {}
    res["ridge"] = metrics(p, y, "ridge-logistic past5")
    res["hand"] = metrics(np.array(oos_hand), y, "hand reversal kernel")
    res["markov"] = metrics(np.array(oos_markov), y, "markov state table")
    res["naive50"] = metrics(np.full(len(y), 0.5), y, "naive 50%")
    # fade comparator (only when it calls)
    fm = np.array([r["fade"] != 0 for r in oos_rows])
    fade_acc = np.mean([(r["fade"] > 0) == (r["y"] == 1) for r in oos_rows if r["fade"] != 0])
    print(f"{'fade %B/RSI (calls only)':<28} n={int(fm.sum()):>7} acc={fade_acc*100:5.2f}%  (call rate {fm.mean()*100:.1f}%)")
    res["fade"] = {"n": int(fm.sum()), "acc": float(fade_acc)}
    pm = np.array([r["prior_sign"] != 0 for r in oos_rows])
    prior_acc = np.mean([(r["prior_sign"] < 0) == (r["y"] == 1) for r in oos_rows if r["prior_sign"] != 0])
    print(f"{'prior-candle fade sign':<28} n={int(pm.sum()):>7} acc={prior_acc*100:5.2f}%")
    res["prior_fade_acc"] = float(prior_acc)
    for thr in (0.02, 0.03, 0.05, 0.08):
        selective(p, y, thr)
    # calibration buckets
    print("calibration (predicted vs observed up-rate):")
    for lo in np.arange(0.35, 0.65, 0.05):
        m = (p >= lo) & (p < lo + 0.05)
        if m.sum() > 50:
            print(f"  p in [{lo:.2f},{lo+0.05:.2f}): n={int(m.sum())} mean p={p[m].mean():.3f} observed={y[m].mean():.3f}")
    print("per coin (ridge OOS):")
    for coin in COINS:
        m = np.array([r["coin"] == coin for r in oos_rows])
        if m.sum():
            metrics(p[m], y[m], f"  {coin}")
            res[f"coin_{coin}"] = {"n": int(m.sum()),
                "acc": float(np.mean((p[m] > .5) == (y[m] > .5))),
                "brier": float(np.mean((p[m] - y[m]) ** 2))}
    for name, m in [("quiet", np.array([r["quiet"] for r in oos_rows])),
                    ("storm", np.array([r["storm"] for r in oos_rows])),
                    ("normal", np.array([not r["quiet"] and not r["storm"] for r in oos_rows]))]:
        metrics(p[m], y[m], f"regime {name}")
        selective(p[m], y[m], 0.03)
        res[f"regime_{name}"] = {"n": int(m.sum()),
            "acc": float(np.mean((p[m] > .5) == (y[m] > .5)))}

    # lambda sensitivity (same walk-forward; reported, not selected on)
    for lam in (30.0, 1000.0):
        ps = []
        for k in range(1, 5):
            train = [r for r in all_rows if r["t"] < bounds[k]]
            test = [r for r in all_rows if bounds[k] <= r["t"] < bounds[k + 1] or (k == 4 and r["t"] == bounds[5])]
            beta = fit_ridge_logistic(np.array([r["x"] for r in train]),
                                      np.array([r["y"] for r in train], float), lam=lam)
            ps += list(predict(beta, np.array([r["x"] for r in test])))
        metrics(np.array(ps), y, f"ridge lambda={lam:g} (sensitivity)")

    # final coefficients: refit on ALL 730d after OOS evaluation.
    # Frozen for app/Python shadow; paper-forward is the next judge.
    Xall = np.array([r["x"] for r in all_rows]); yall = np.array([r["y"] for r in all_rows], float)
    beta_all = fit_ridge_logistic(Xall, yall)
    print("\nfinal frozen coefficients (refit all data, lambda=300):")
    print("  intercept", round(float(beta_all[0]), 4))
    for name, b in zip(FEATURES, beta_all[1:]):
        print(f"  {name:<16} {b:+.4f}")
    coef = {"intercept": float(beta_all[0]),
            "features": FEATURES,
            "coef": [float(b) for b in beta_all[1:]],
            "lambda": LAMBDA, "oos": res}
    json.dump(coef, open(os.path.join(HERE, "trade_model_coef.json"), "w"), indent=1)

    entry_sim(all_rows)
    print("\nwrote trade_model_coef.json")


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def phi_inv(p):
    # Acklam approximation
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5; r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5]) * q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


def entry_sim(all_rows):
    """BTC 1m entry-minute simulation vs fair-market proxy."""
    print("\n=== ENTRY-MINUTE SIM (BTC 1m 180d, fair-market proxy) ===")
    a1 = load("BTC", "1m", "180d")
    start_ms = int(a1[0, 0])
    # coefficients trained ONLY before the 1m sample starts
    train = [r for r in all_rows if r["t"] < start_ms]
    beta = fit_ridge_logistic(np.array([r["x"] for r in train]),
                              np.array([r["y"] for r in train], float))
    btc_rows = {r["t"]: r for r in all_rows if r["coin"] == "BTC"}
    # index 1m candles by window
    windows = {}
    for row in a1:
        w = int(row[0]) // 900000 * 900000
        windows.setdefault(w, []).append(row)
    spread = {0: 2.2, 1: 2.2, 3: 1.7, 5: 1.7, 7: 1.7, 10: 2.0}
    minutes = [0, 1, 3, 5, 7, 10]
    # strategies: forced taker, selective taker edge>=3, maker optimistic,
    # maker pessimistic trade-through
    stats = {(m, s): [0, 0, 0.0] for m in minutes for s in
             ("taker_forced", "taker_edge3", "maker_opt", "maker_pess")}
    # Calibrate the zero-drift fair proxy walk-forward (Platt on logit,
    # refit monthly on prior windows only, first 30d are calibration
    # burn-in and excluded from trading stats). Without this, the raw
    # trailing-vol fair is miscalibrated late-window (observed outcomes
    # more extreme than predicted) and "edge" would just be proxy error
    # a real market would already price.
    calib = {}  # minute -> (a,b) current
    calib_data = {m: [] for m in range(16)}
    used = 0
    first_w = min(windows)
    for w, mins in sorted(windows.items()):
        if len(mins) < 15 or w not in btc_rows:
            continue
        mins = sorted(mins, key=lambda r: r[0])[:15]
        strike = mins[0][1]
        outcome_up = mins[-1][4] > strike
        if mins[-1][4] == strike:
            continue
        r = btc_rows[w]
        p_dir = float(predict(beta, np.array([r["x"]]))[0])
        sig15 = max(r["sigma15"], 1e-5)
        mu15 = sig15 * phi_inv(min(max(p_dir, 0.01), 0.99))  # implied drift
        vol_min = sig15 / math.sqrt(15)
        fair_path = []
        for m in range(16):
            price = strike if m == 0 else mins[m - 1][4]
            left = 15 - m
            t_eff = max(left - 2 / 3, 0.05) if left > 1 else max(left ** 3 / 3, 0.01)
            sd = math.sqrt(vol_min ** 2 * t_eff + 0.0003 ** 2)
            fair_path.append(phi(math.log(price / strike) / sd))
        # update calibration store, refit monthly
        for m in range(16):
            calib_data[m].append((fair_path[m], 1.0 if outcome_up else 0.0))
        if (w - first_w) % (30 * 86400000) < 900000:
            for m in range(16):
                d = calib_data[m][:-1]
                if len(d) > 2000:
                    X = np.array([[1.0, math.log(min(max(p,1e-6),1-1e-6)/(1-min(max(p,1e-6),1-1e-6)))] for p,_ in d])
                    yy = np.array([y_ for _, y_ in d])
                    beta_c = fit_ridge_logistic(X[:,1:], yy, lam=1.0)
                    calib[m] = (float(beta_c[0]), float(beta_c[1]))
        if w - first_w < 30 * 86400000:
            continue  # calibration burn-in
        used += 1
        for m in minutes:
            price = strike if m == 0 else mins[m - 1][4]
            left = 15 - m
            t_eff = max(left - 2 / 3, 0.05) if left > 1 else max(left ** 3 / 3, 0.01)
            sd = math.sqrt(vol_min ** 2 * t_eff + 0.0003 ** 2)
            a_c, b_c = calib.get(m, (0.0, 1.0))
            def platt(p_):
                p_ = min(max(p_, 1e-6), 1 - 1e-6)
                return 1 / (1 + math.exp(-(a_c + b_c * math.log(p_ / (1 - p_)))))
            p_mkt = platt(fair_path[m])  # calibrated zero-drift fair = market proxy mid
            p_drift_raw = phi((math.log(price / strike) + mu15 * left / 15) / sd)
            # model = calibrated market + drift logit shift only
            def logit(p_):
                p_ = min(max(p_, 1e-6), 1 - 1e-6); return math.log(p_ / (1 - p_))
            p_model = 1 / (1 + math.exp(-(logit(p_mkt) + logit(p_drift_raw) - logit(fair_path[m]))))
            side_up = p_model >= 0.5
            p_side_model = p_model if side_up else 1 - p_model
            mid_side = p_mkt if side_up else 1 - p_mkt
            win = outcome_up == side_up
            ask = min(mid_side + spread[m] / 200, 0.99)
            fee = 0.07 * ask * (1 - ask)
            edge_c = 100 * p_side_model - 100 * ask - 100 * fee
            def record(strat, price_paid, fee_paid):
                s = stats[(m, strat)]
                s[0] += 1; s[1] += int(win)
                s[2] += (100 if win else 0) - 100 * price_paid - 100 * fee_paid
            record("taker_forced", ask, fee)
            if edge_c >= 3:
                record("taker_edge3", ask, fee)
            # maker optimistic: fill at mid, no fee, only if model edge vs mid >=2c
            if 100 * (p_side_model - mid_side) >= 2:
                record("maker_opt", mid_side, 0)
            # maker pessimistic: resting bid at mid-0.5c; fills only if
            # fair value trades through bid-1c within next 2 minutes
            bid = mid_side - 0.005
            if bid > 0.01 and 100 * (p_side_model - bid) >= 2:
                filled = False
                for mm in range(m + 1, min(m + 3, 16)):
                    aa, bb = calib.get(mm, (0.0, 1.0))
                    fp = min(max(fair_path[mm],1e-6),1-1e-6)
                    fair_cal = 1/(1+math.exp(-(aa+bb*math.log(fp/(1-fp)))))
                    fair_side = fair_cal if side_up else 1 - fair_cal
                    if fair_side <= bid - 0.01:
                        filled = True; break
                if filled:
                    record("maker_pess", bid, 0)
    print(f"windows used: {used} (model trained pre-sample, n={len(train)})")
    print(f"{'minute':>6} {'strategy':<14} {'trades':>7} {'fill%':>6} {'win%':>6} {'EV c/contract':>14}")
    out = {}
    for m in minutes:
        for s in ("taker_forced", "taker_edge3", "maker_opt", "maker_pess"):
            n, wins, pnl = stats[(m, s)]
            if n:
                print(f"{m:>6} {s:<14} {n:>7} {n/used*100:5.1f}% {wins/n*100:5.1f}% {pnl/n:+14.2f}")
                out[f"min{m}_{s}"] = {"n": n, "win_rate": wins / n, "ev_cents": pnl / n}
    p = os.path.join(HERE, "trade_model_coef.json")
    d = json.load(open(p)); d["entry_sim_btc180d"] = out
    json.dump(d, open(p, "w"), indent=1)


if __name__ == "__main__":
    main()
