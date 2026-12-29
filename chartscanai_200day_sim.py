#!/usr/bin/env python3
"""ChartScanAI 200-day simulated paper trade (the maintainer, 2026-12-28).

Last 200 complete UTC days (2026-06-11 .. 2026-12-28 excl.), 9 coins,
Coinbase Exchange 5m candles (grader basis). Score = shipped combo
(chartscanai.score parts, flow off = scan-side) evaluated on completed
5m candles at each 15m window open; enter minute 3 at modeled ask =
Platt-calibrated settlement-fair proxy mid + half 1.7c spread + Kalshi
taker fee. Maker variant: resting bid ask-1c, pessimistic fill only if
fair proxy trades through bid-1c within 2 minutes. Grade window
open->close. No historical Kalshi book exists: P&L is vs a fair-market
proxy, NOT measured edge. See CHARTSCANAI_200DAY_SIM.md.
"""
import json, math, os, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

import numpy as np
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "HYPE", "NEAR", "BNB", "ZEC"]
END = datetime(2026, 12, 28, tzinfo=timezone.utc)          # excl.
START = END - timedelta(days=200)
FETCH_START = START - timedelta(days=63)                    # calib+warmup
SPREAD_C = 1.7                                              # minute-3, trade-model assumption


def fetch_coin(coin):
    path = os.path.join(HERE, "kline_cache", f"{coin}_5m_coinbase_263d.json")
    if os.path.exists(path):
        d = json.load(open(path))
        if d.get("end") == END.isoformat():
            return coin, d["candles"]
    chunks = []
    t = FETCH_START
    while t < END:
        chunks.append(t)
        t += timedelta(seconds=300 * 300)
    def get(t0):
        t1 = min(t0 + timedelta(seconds=300 * 300), END)
        for attempt in range(12):
            try:
                r = requests.get(
                    f"https://api.exchange.coinbase.com/products/{coin}-USD/candles",
                    params={"granularity": 300, "start": t0.isoformat(),
                            "end": t1.isoformat()}, timeout=20,
                    headers={"User-Agent": "fangwire-chartscanai-sim/1.0"})
                if r.status_code == 200:
                    return r.json()
                if r.status_code not in (429, 500, 502, 503):
                    raise RuntimeError(
                        f"Coinbase {r.status_code} {coin} {t0}: {r.text[:120]}")
                time.sleep(min(30, 2 ** attempt))
            except requests.RequestException:
                time.sleep(min(30, 2 ** attempt))
        raise RuntimeError(f"Coinbase fetch failed {coin} {t0}")

    rows = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        for batch in ex.map(get, chunks):
            for c in batch:  # [time, low, high, open, close, volume]
                rows[int(c[0])] = [int(c[0]), c[3], c[2], c[1], c[4], c[5]]
    candles = [rows[k] for k in sorted(rows)]
    if len(candles) < 10000:
        raise RuntimeError(f"{coin}: only {len(candles)} candles fetched")
    json.dump({"coin": coin, "source": "coinbase-exchange 5m",
               "start": FETCH_START.isoformat(), "end": END.isoformat(),
               "candles": candles}, open(path, "w"))
    return coin, candles


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def platt_fit(xs, ys):
    """Logistic regression y~a+b*x by Newton iterations."""
    a, b = 0.0, 1.0
    xs, ys = np.asarray(xs), np.asarray(ys, float)
    for _ in range(30):
        p = 1 / (1 + np.exp(-(a + b * xs)))
        g = np.array([np.sum(p - ys), np.sum((p - ys) * xs)])
        w = p * (1 - p) + 1e-9
        H = np.array([[np.sum(w), np.sum(w * xs)],
                      [np.sum(w * xs), np.sum(w * xs * xs)]]) + np.eye(2)
        step = np.linalg.solve(H, g)
        a, b = a - step[0], b - step[1]
        if np.max(np.abs(step)) < 1e-8:
            break
    return a, b


def score_series(df):
    """Vectorized replica of chartscanai.score parts (flow off).
    Returns score/against arrays indexed like df (completed 5m candles)."""
    c, h, l, v = df.c, df.h, df.l, df.v
    e9, e21 = c.ewm(alpha=2/10, adjust=False).mean(), c.ewm(alpha=2/22, adjust=False).mean()
    d = c.diff()
    g = d.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    lo = (-d).clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    # chartscanai rsi seeds g=l=0 then EMA alpha=1/14: ewm adjust=False on
    # diff series with first NaN->0 matches that recursion.
    rsi = np.where(lo == 0, 100.0, 100 - 100 / (1 + g / lo.replace(0, np.nan)))
    rsi = pd.Series(rsi, index=df.index).fillna(50.0)
    mid = c.rolling(20).mean(); sd = c.rolling(20).std(ddof=0)
    pctb = (c - (mid - 2 * sd)) / (4 * sd.replace(0, np.nan))
    macd_line = c.ewm(alpha=2/13, adjust=False).mean() - c.ewm(alpha=2/27, adjust=False).mean()
    hist = macd_line - macd_line.ewm(alpha=2/10, adjust=False).mean()
    tp = (h + l + c) / 3
    vwap = (tp * v).rolling(96).sum() / v.rolling(96).sum()
    dev = (c / vwap - 1) * 100
    prior_v = v.shift(1).rolling(20)
    vol_z = (v - prior_v.mean()) / prior_v.std(ddof=0).replace(0, np.nan)
    mom1h = (c / c.shift(12) - 1) * 100
    support, resistance = l.rolling(48).min(), h.rolling(48).max()
    s = pd.Series(0.0, index=df.index)
    s += np.select([pctb < 0, pctb < .1, pctb < .25, pctb > 1, pctb > .9, pctb > .75],
                   [26, 19, 9, -26, -19, -9], 0)
    rp = rsi.shift(1)
    s += np.select([(rsi < 30) & (rsi > rp), rsi < 35,
                    (rsi > 70) & (rsi < rp), rsi > 65], [20, 10, -20, -10], 0)
    s += np.select([(c < c.shift(10)) & (rsi > rsi.shift(10) + 3),
                    (c > c.shift(10)) & (rsi < rsi.shift(10) - 3)], [14, -14], 0)
    s += np.select([dev < -.6, dev < -.25, dev > .6, dev > .25],
                   [15, 8, -15, -8], 0)
    crossed = pd.Series(0, index=df.index)
    for j in range(3):
        up = (e9.shift(j) > e21.shift(j)) & (e9.shift(j+1) <= e21.shift(j+1))
        dn = (e9.shift(j) < e21.shift(j)) & (e9.shift(j+1) >= e21.shift(j+1))
        crossed = np.where(up, 1, np.where(dn, -1, crossed))
    s += np.where(crossed != 0, crossed * 18, np.where(e9 > e21, 5, -5))
    hp = hist.shift(1)
    s += np.select([(hist > 0) & (hp <= 0), (hist < 0) & (hp >= 0)],
                   [14, -14], np.where(hist > hp, 4, -4))
    s += np.where(vol_z > 1.5, np.where(c >= c.shift(1), 10, -10), 0)
    d_sup = (c / support - 1) * 100
    d_res = (resistance / c - 1) * 100
    s += np.select([(d_sup < .25) & (c >= c.shift(1)),
                    (d_res < .25) & (c <= c.shift(1))], [14, -14], 0)
    against = ((s > 0) & (mom1h < -0.25)) | ((s < 0) & (mom1h > 0.25))
    s = s + np.where(against, np.where(s > 0, 10, -10), 0)
    return s.clip(-100, 100).round(), against, pctb, rsi


def coin_windows(coin, candles):
    df = pd.DataFrame(candles, columns=["t", "o", "h", "l", "c", "v"])
    df = df.drop_duplicates("t").sort_values("t").reset_index(drop=True)
    # complete 5m grid; gaps -> NaN rows so windows with holes drop out
    grid = pd.DataFrame({"t": np.arange(int(FETCH_START.timestamp()),
                                        int(END.timestamp()), 300)})
    df = grid.merge(df, on="t", how="left")
    score, against, pctb15_src, _ = score_series(df)
    df["score"], df["against"] = score, against
    # 15m windows from 5m triples
    df["w"] = df.t // 900
    rows = []
    for w, grp in df.groupby("w"):
        if len(grp) != 3 or grp[["o", "h", "l", "c"]].isna().any().any():
            continue
        start = int(w) * 900
        idx0 = grp.index[0]
        if idx0 < 130:      # indicator warmup (VWAP96/SR48/EMA)
            continue
        prev = df.iloc[idx0 - 1]           # last completed 5m pre-window
        if pd.isna(prev.score):
            continue
        strike, close = grp.o.iloc[0], grp.c.iloc[2]
        if close == strike:
            continue
        # trailing 15m vol: log close-close of prior 96 windows
        rows.append({"coin": coin, "t": start, "strike": strike,
                     "close": close, "up": close > strike,
                     "first5_close": grp.c.iloc[0],
                     "score": prev.score, "against": bool(prev.against),
                     "prev_close": prev.c})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    ret = np.log(out.close / out.prev_close)
    out["sigma15"] = ret.shift(1).rolling(96).std(ddof=0)
    # fade baseline on 15m: %B(20)/RSI(14) of prior completed windows
    c15 = out.close
    mid, sd = c15.rolling(20).mean(), c15.rolling(20).std(ddof=0)
    pctb = (c15 - (mid - 2 * sd)) / (4 * sd.replace(0, np.nan))
    d = c15.diff()
    g = d.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    lo = (-d).clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    rsi15 = pd.Series(np.where(lo == 0, 100.0,
                               100 - 100 / (1 + g / lo.replace(0, np.nan))),
                      index=out.index).fillna(50)
    v = np.select([pctb > 1, pctb > .8, pctb < 0, pctb < .2],
                  [-1.0, -0.5 * (pctb - .8) / .2, 1.0,
                   0.5 * (.2 - pctb) / .2], 0.0)
    v = np.where((rsi15 >= 70) & (v < 0), np.maximum(v - .25, -1), v)
    v = np.where((rsi15 <= 30) & (v > 0), np.minimum(v + .25, 1), v)
    v = np.where(((rsi15 >= 70) & (v > 0)) | ((rsi15 <= 30) & (v < 0)), 0, v)
    out["fade_v"] = pd.Series(v, index=out.index).shift(1)  # prior window
    return out


def fair_up(row, minute):
    """Settlement-fair P(up) at entry minute; price log-interpolated
    open->first-5m-close (minute 5 = actual first 5m close)."""
    frac = min(minute, 5) / 5
    price = math.exp(math.log(row.strike) +
                     frac * math.log(row.first5_close / row.strike))
    left = 15 - minute
    t_eff = max(left - 2/3, 0.05)
    sd = math.sqrt((max(row.sigma15, 1e-5) / math.sqrt(15)) ** 2 * t_eff
                   + 0.0003 ** 2)
    return phi(math.log(price / row.strike) / sd)


def trade_rows(df, direction):
    """direction: Series of +1/-1/0 per window. Returns trades df."""
    sel = df[direction != 0].copy()
    sel["dir_up"] = direction[direction != 0] > 0
    sel["win"] = sel.up == sel.dir_up
    mid_side = np.where(sel.dir_up, sel.p_mid, 1 - sel.p_mid)
    ask = np.minimum(mid_side + SPREAD_C / 200, 0.99)
    fee = 0.07 * ask * (1 - ask)
    sel["ask_c"] = ask * 100
    sel["pnl_taker"] = np.where(sel.win, 100, 0) - ask * 100 - fee * 100
    # maker: resting bid ask-1c, no fee; pessimistic fill = fair proxy
    # side trades through bid-1c at minute 4 or 5
    bid = ask - 0.01
    fair4 = np.where(sel.dir_up, sel.p_fair4, 1 - sel.p_fair4)
    fair5 = np.where(sel.dir_up, sel.p_fair5, 1 - sel.p_fair5)
    sel["maker_fill"] = (fair4 <= bid - 0.01) | (fair5 <= bid - 0.01)
    sel["pnl_maker"] = np.where(sel.win, 100, 0) - bid * 100
    sel["pnl_maker_opt"] = sel.pnl_maker  # all-fill variant
    return sel


def stats(tr, label):
    if tr is None or len(tr) == 0:
        return {"label": label, "n": 0}
    cum = tr.sort_values("t").pnl_taker.cumsum()
    dd = float((cum - cum.cummax()).min())
    fills = tr[tr.maker_fill]
    return {"label": label, "n": int(len(tr)),
            "hit": float(tr.win.mean()),
            "pnl_per": float(tr.pnl_taker.mean()),
            "pnl_total": float(tr.pnl_taker.sum()),
            "max_dd": dd,
            "avg_ask": float(tr.ask_c.mean()),
            "maker_fill_rate": float(tr.maker_fill.mean()),
            "maker_n": int(len(fills)),
            "maker_hit": float(fills.win.mean()) if len(fills) else None,
            "maker_pnl_per": float(fills.pnl_maker.mean()) if len(fills) else None,
            "maker_opt_pnl_per": float(tr.pnl_maker_opt.mean())}


def main():
    allw = []
    for coin in COINS:
        _, candles = fetch_coin(coin)
        w = coin_windows(coin, candles)
        span = (f"{datetime.fromtimestamp(w.t.min(), timezone.utc):%Y-%m-%d}.."
                f"{datetime.fromtimestamp(w.t.max(), timezone.utc):%Y-%m-%d}"
                if len(w) else "none")
        print(coin, "candles", len(candles), "windows", len(w), span)
        allw.append(w)
    df = pd.concat(allw).sort_values(["t", "coin"]).reset_index(drop=True)
    df = df.dropna(subset=["sigma15"])
    df["p_fair3"] = [fair_up(r, 3) for r in df.itertuples()]
    df["p_fair4"] = [fair_up(r, 4) for r in df.itertuples()]
    df["p_fair5"] = [fair_up(r, 5) for r in df.itertuples()]
    # Platt calibration walk-forward: refit monthly on prior windows only
    df["p_mid"] = np.nan
    start_ts = int(START.timestamp())
    calib = (0.0, 1.0)
    next_refit = start_ts
    for t in sorted(df.t.unique()):
        if t >= next_refit:
            prior = df[df.t < t]
            if len(prior) > 5000:
                calib = platt_fit([logit(p) for p in prior.p_fair3],
                                  prior.up.astype(float))
            next_refit = t + 30 * 86400
        if t >= start_ts:
            m = df.t == t
            a, b = calib
            df.loc[m, "p_mid"] = 1 / (1 + np.exp(
                -(a + b * df.loc[m, "p_fair3"].map(logit))))
    sim = df[df.t >= start_ts].copy()
    print("sim windows", len(sim), "calib final", calib)
    direction = np.sign(sim.score).astype(int)
    sets = {
        "alerts>=55": sim[sim.score.abs() >= 55],
        "strong>=65": sim[sim.score.abs() >= 65],
        "shift>=55": sim[(sim.score.abs() >= 55) & sim.against],
        "shift>=65": sim[(sim.score.abs() >= 65) & sim.against],
        "with_momentum>=55": sim[(sim.score.abs() >= 55) & ~sim.against],
    }
    results = {}
    for name, sub in sets.items():
        tr = trade_rows(sub, np.sign(sub.score).astype(int))
        results[name] = stats(tr, name)
        results[name + "_up"] = stats(tr[tr.dir_up], name + " UP")
        results[name + "_down"] = stats(tr[~tr.dir_up], name + " DOWN")
        if name == "alerts>=55":
            results["per_coin"] = {
                c: stats(tr[tr.coin == c], c) for c in COINS}
            results["tiers"] = {
                "55-64": stats(tr[tr.score.abs() < 65], "55-64"),
                "65-74": stats(tr[(tr.score.abs() >= 65) &
                                  (tr.score.abs() < 75)], "65-74"),
                "75+": stats(tr[tr.score.abs() >= 75], "75+")}
            tr.to_csv(os.path.join(HERE, "chartscanai_200day_trades.csv"),
                      index=False)
    fade_dir = np.where(sim.fade_v.abs() >= 0.5, np.sign(sim.fade_v), 0)
    results["fade_baseline"] = stats(trade_rows(sim, pd.Series(
        fade_dir, index=sim.index)), "fade |v|>=0.5")
    results["meta"] = {
        "period": f"{START.date()}..{END.date()} excl",
        "windows": int(len(sim)),
        "windows_per_coin": {c: int((sim.coin == c).sum()) for c in COINS},
        "up_rate": float(sim.up.mean())}
    json.dump(results, open(os.path.join(
        HERE, "chartscanai_200day_results.json"), "w"), indent=1)
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
