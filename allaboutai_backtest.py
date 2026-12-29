#!/usr/bin/env python3
"""AllAboutAI-YT market-anchored correction, clean-room reimplementation.

the maintainer 2026-12-27: "integrate the all about ai prediction into our algo".
Method credited to AllAboutAI-YT/kalshi-btc15-ml-experiment (MIT):
leakage-safe features, market-anchored corrections (offset logistic on
market logit, 50% shrink back to market), expanding walk-forward,
1-day purge, 7-day lockbox, day-clustered CI. Their lockbox log-loss
improvement CI crossed zero ("not proof of durable alpha").

Our adaptation (no historical Kalshi book in cache):
- Entry minute ~3 (our entry sim optimum). Proxy market mid = zero-drift
  settlement fair value Phi(log(price_min3/strike)/(vol*sqrt(t_eff)))
  with TWAP t_eff and basis sd, same formula as shadow settlement.
  This proxy is NOT a real Kalshi mid: backtest measures correction
  vs fair-value proxy, paper-forward vs real mid is the honest test.
- Correction features (known at minute 3): 20 past-5 features +
  dist_z (log price/strike / remaining sd), |dist_z|, volreg already
  in past5, spread proxy assumed constant (excluded; live spread is
  logged, not a trained feature), minute fixed at 3.
- Model: logit(p) = logit(proxy_mid) + 0.5 * (b0 + b.x), ridge
  logistic with offset, lambda pre-registered 300 (same as ridge).
- Pooled all 8 coins (per-coin n at 180d too thin for 23 features;
  per-coin metrics reported). Expanding walk-forward 4 folds with
  1-day purge before each test fold; final 7 days = lockbox, model
  for lockbox trained only on pre-lockbox minus purge. Shipping
  coefficients refit on all data after evaluation (disclosed).
- Day-clustered bootstrap CI (resample UTC days) on log-loss and
  Brier improvement vs proxy mid, OOS and lockbox.
Outcome: 15m close > open (Binance proxy, not BRTI settlement).
"""
import json, math, os, urllib.request, urllib.parse
import numpy as np
from trade_model_backtest import build_rows, COINS, FEATURES, sigmoid

HERE = os.path.dirname(os.path.abspath(__file__))
DAYS = 180
LAM = 300.0
SHRINK = 0.5
BASIS_SD = 0.0003
EXTRA_FEATURES = ["dist_z", "abs_dist_z", "dist_z_x_volreg"]


def fetch_1m(coin):
    p = os.path.join(HERE, "kline_cache", f"{coin}_1m_180d.json")
    if os.path.exists(p):
        return json.load(open(p))["candles"]
    # align to BTC cache window if present
    btc = json.load(open(os.path.join(HERE, "kline_cache", "BTC_1m_180d.json")))
    start, end = btc["requested_start_ms"], btc["requested_end_ms"]
    sym = coin + "USDT"
    # parallel chunk fetch (1000 candles/req, 16 workers)
    from concurrent.futures import ThreadPoolExecutor
    starts = list(range(start, end, 1000 * 60000))
    def fetch_chunk(cur):
        q = urllib.parse.urlencode({"symbol": sym, "interval": "1m",
                                    "startTime": cur,
                                    "endTime": min(cur + 1000 * 60000, end),
                                    "limit": 1000})
        url = "https://data-api.binance.vision/api/v3/klines?" + q
        req = urllib.request.Request(url, headers={"User-Agent": "fangwire-research"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    candles = []
    with ThreadPoolExecutor(max_workers=16) as ex:
        for batch in ex.map(fetch_chunk, starts):
            for k in batch:
                candles.append([k[0], float(k[1]), float(k[2]), float(k[3]),
                                float(k[4]), float(k[5]), float(k[7]),
                                float(k[10])])
    candles.sort(key=lambda c: c[0])
    json.dump({"coin": coin, "interval": "1m", "symbol": sym,
               "source": "https://data-api.binance.vision/api/v3/klines",
               "days_requested": DAYS, "requested_start_ms": start,
               "requested_end_ms": end,
               "fields": ["open_time_ms", "open", "high", "low", "close",
                          "volume", "quote_volume", "taker_buy_quote_volume"],
               "candles": candles}, open(p, "w"))
    print(coin, "fetched 1m", len(candles))
    return candles


def phi(x):
    return 0.5 * (1 + np.vectorize(math.erf)(x / math.sqrt(2)))


def build_all():
    rows = []
    for coin in COINS:
        try:
            c1 = fetch_1m(coin)
        except Exception as e:
            print(coin, "1m fetch failed:", e)
            continue
        by_t = {int(c[0]): c for c in c1}
        n0 = len(rows)
        for r in build_rows(coin):
            t = r["t"]
            if t not in by_t or t + 120000 not in by_t:
                continue
            strike = by_t[t][1]
            price3 = by_t[t + 120000][4]  # close of 3rd minute
            if strike <= 0 or price3 <= 0:
                continue
            vol_min = r["sigma15"] / math.sqrt(15)
            t_eff = 12 - 2 / 3
            sd = math.sqrt(vol_min ** 2 * t_eff + BASIS_SD ** 2)
            dist = math.log(price3 / strike)
            dist_z = dist / sd
            mid = float(phi(np.array([dist_z]))[0])
            mid = min(max(mid, 0.005), 0.995)
            x = list(r["x"]) + [max(-3, min(3, dist_z)),
                                min(abs(dist_z), 3) / 3,
                                max(-1, min(1, dist_z)) * r["x"][15]]
            rows.append({"coin": coin, "t": t, "x": x, "y": r["y"],
                         "mid": mid, "dist_bp": 10000 * dist})
        print(coin, len(rows) - n0, "minute-3 rows")
    rows.sort(key=lambda r: r["t"])
    return rows


def fit_offset_ridge(X, y, offset, lam=LAM, iters=80):
    """logit(p)=offset+SHRINK*(b0+b.x); ridge on b (not intercept)."""
    Xb = np.column_stack([np.ones(len(X)), X])
    beta = np.zeros(Xb.shape[1])
    pen = np.eye(Xb.shape[1]) * lam; pen[0, 0] = 0
    for _ in range(iters):
        p = sigmoid(offset + SHRINK * (Xb @ beta))
        W = np.maximum(p * (1 - p), 1e-9) * SHRINK ** 2
        g = SHRINK * (Xb.T @ (p - y)) + pen @ beta
        H = (Xb.T * W) @ Xb + pen
        step = np.linalg.solve(H, g)
        beta -= step
        if np.max(np.abs(step)) < 1e-10:
            break
    return beta


def predict(beta, X, offset):
    Xb = np.column_stack([np.ones(len(X)), X])
    return sigmoid(offset + SHRINK * (Xb @ beta))


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def logloss(p, y):
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def day_cluster_ci(rows, p_model, p_mid, y, nboot=2000, seed=7):
    days = np.array([r["t"] // 86400000 for r in rows])
    uniq = np.unique(days)
    dll = logloss(p_mid, y) - logloss(p_model, y)      # >0 model better
    dbr = (p_mid - y) ** 2 - (p_model - y) ** 2
    by_day_ll = {d: dll[days == d].sum() for d in uniq}
    by_day_br = {d: dbr[days == d].sum() for d in uniq}
    by_day_n = {d: int((days == d).sum()) for d in uniq}
    rng = np.random.default_rng(seed)
    ll_means, br_means = [], []
    dl = np.array([by_day_ll[d] for d in uniq])
    db = np.array([by_day_br[d] for d in uniq])
    dn = np.array([by_day_n[d] for d in uniq], float)
    for _ in range(nboot):
        idx = rng.integers(0, len(uniq), len(uniq))
        ll_means.append(dl[idx].sum() / dn[idx].sum())
        br_means.append(db[idx].sum() / dn[idx].sum())
    f = lambda a: [float(np.quantile(a, 0.025)), float(np.quantile(a, 0.975))]
    return {"logloss_improve": float(dll.mean()), "logloss_ci95": f(ll_means),
            "brier_improve": float(dbr.mean()), "brier_ci95": f(br_means),
            "n_days": int(len(uniq))}


def report(rows, p, label):
    y = np.array([r["y"] for r in rows], float)
    mid = np.array([r["mid"] for r in rows])
    out = {"label": label, "n": len(rows)}
    for name, pp in (("proxy_mid", mid), ("correction", p)):
        out[name] = {"acc": float(np.mean((pp > .5) == (y > .5))),
                     "brier": float(np.mean((pp - y) ** 2)),
                     "logloss": float(np.mean(logloss(pp, y)))}
    corr = 100 * (p - mid)
    for thr in (1, 2, 3):
        m = np.abs(corr) >= thr
        if m.sum():
            # selective: follow correction direction vs outcome;
            # EV proxy: buy corrected side at mid+half spread 0.85c+fee
            side_p = np.where(corr[m] > 0, p[m], 1 - p[m])
            ask = np.where(corr[m] > 0, mid[m], 1 - mid[m]) + 0.0085
            fee = 0.07 * ask * (1 - ask)
            win = np.where(corr[m] > 0, y[m] == 1, y[m] == 0)
            ev = np.where(win, 1 - ask, -ask) - fee
            out[f"selective_{thr}c"] = {
                "n": int(m.sum()), "frac": float(m.mean()),
                "dir_acc": float(np.mean(win)),
                "ev_cents_proxy": float(100 * ev.mean())}
    out["ci"] = day_cluster_ci(rows, p, mid, y)
    print(f"\n{label}: n={len(rows)}")
    for name in ("proxy_mid", "correction"):
        d = out[name]
        print(f"  {name:<12} acc {d['acc']*100:.2f}% Brier {d['brier']:.4f} "
              f"logloss {d['logloss']:.4f}")
    for thr in (1, 2, 3):
        s = out.get(f"selective_{thr}c")
        if s:
            print(f"  |corr|>={thr}c: n={s['n']} ({s['frac']*100:.1f}%) "
                  f"dir {s['dir_acc']*100:.1f}% EVproxy {s['ev_cents_proxy']:+.2f}c")
    ci = out["ci"]
    print(f"  day-clustered ({ci['n_days']}d) logloss improve "
          f"{ci['logloss_improve']:+.5f} CI95 [{ci['logloss_ci95'][0]:+.5f},"
          f"{ci['logloss_ci95'][1]:+.5f}]  Brier improve "
          f"{ci['brier_improve']:+.5f} CI95 [{ci['brier_ci95'][0]:+.5f},"
          f"{ci['brier_ci95'][1]:+.5f}]")
    return out


def main():
    rows = build_all()
    ts = np.array([r["t"] for r in rows])
    t_end = ts.max()
    lockbox_start = t_end - 7 * 86400000
    dev = [r for r in rows if r["t"] < lockbox_start]
    lock = [r for r in rows if r["t"] >= lockbox_start]
    print(f"total {len(rows)} dev {len(dev)} lockbox(7d) {len(lock)}")
    X = lambda rs: np.array([r["x"] for r in rs])
    Y = lambda rs: np.array([r["y"] for r in rs], float)
    OFF = lambda rs: logit(np.array([r["mid"] for r in rs]))

    # expanding walk-forward on dev, 4 test folds, 1-day purge
    dts = np.array([r["t"] for r in dev])
    bounds = [np.quantile(dts, q) for q in (0, .4, .55, .7, .85, 1.0)]
    oos_rows, oos_p = [], []
    for k in range(1, 5):
        train = [r for r in dev if r["t"] < bounds[k] - 86400000]
        test = [r for r in dev if bounds[k] <= r["t"] < bounds[k + 1]
                or (k == 4 and r["t"] == bounds[5])]
        beta = fit_offset_ridge(X(train), Y(train), OFF(train))
        oos_rows += test
        oos_p += list(predict(beta, X(test), OFF(test)))
        print(f"fold {k}: train {len(train)} test {len(test)}")
    res = {"oos": report(oos_rows, np.array(oos_p),
                         "WALK-FORWARD OOS (dev, purge 1d)")}
    # per-coin OOS
    res["per_coin_oos"] = {}
    p_arr = np.array(oos_p)
    for coin in COINS:
        idx = [i for i, r in enumerate(oos_rows) if r["coin"] == coin]
        if idx:
            sub = [oos_rows[i] for i in idx]
            res["per_coin_oos"][coin] = report(
                sub, p_arr[idx], f"OOS {coin}")
    # lockbox: train dev minus 1d purge before lockbox
    train = [r for r in dev if r["t"] < lockbox_start - 86400000]
    beta_lock = fit_offset_ridge(X(train), Y(train), OFF(train))
    res["lockbox"] = report(lock, predict(beta_lock, X(lock), OFF(lock)),
                            "LOCKBOX final 7d (trained pre-lockbox, purge 1d)")
    # shipping coef: refit all data (disclosed)
    beta_all = fit_offset_ridge(X(rows), Y(rows), OFF(rows))
    coef = {"intercept": float(beta_all[0]),
            "features": FEATURES + EXTRA_FEATURES,
            "coef": [float(c) for c in beta_all[1:]],
            "lambda": LAM, "shrink": SHRINK, "entry_minute": 3,
            "method": "AllAboutAI-YT market-anchored offset logistic, "
                      "clean-room; proxy-mid backtest, real-mid paper test",
            "results": res}
    json.dump(coef, open(os.path.join(HERE, "allaboutai_coef.json"), "w"),
              indent=1)
    print("\nshipping intercept", round(beta_all[0], 4))
    for f, c in sorted(zip(coef["features"], coef["coef"]),
                       key=lambda kv: -abs(kv[1]))[:10]:
        print(f"  {f:<18} {c:+.4f}")


if __name__ == "__main__":
    main()
