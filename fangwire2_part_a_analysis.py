#!/usr/bin/env python3
"""FANGWIRE 2.0 part A analysis (2026-12-29): independent fade
recomputation + calibration applied to trade-model OOS and paper-log
voices + rigor demos. Read-only: never writes paper log, grader
cache, coefficients, or core files. Accuracy-only; shadows zero
weight.

Usage: python3 fangwire2_part_a_analysis.py [--json /tmp/out.json]
Sections:
 1. Independent fade/quiet recomputation from raw 730d cache with
    own RSI/%B/ATR code (does not import backtest/shadow_backtest).
 2. Trade-model walk-forward OOS (imports trade_model_backtest
    build_rows/fit only; does NOT run its main, so no coef write),
    calibration raw/by-coin/by-regime + walk-forward Platt/isotonic,
    cluster bootstrap (window, day), baselines.
 3. Paper-log voices vs grader-cache outcomes (Coinbase window
    open->close, tie=UP, earliest-scan dedupe -- same basis as
    signal_engine --score, but offline from cache only; windows
    missing from cache are excluded and counted, never fetched).
"""
import argparse
import json
import math
import os
from datetime import datetime, timezone

import numpy as np

import backtest_rigor as br
import calibration as cal

HERE = os.path.dirname(os.path.abspath(__file__))
COINS8 = ["BTC", "ETH", "SOL", "HYPE", "XRP", "NEAR", "BNB", "ZEC"]


# ----------------------------------------------------------------------
# 1. Independent fade recomputation
# ----------------------------------------------------------------------
def own_rsi(closes, period=14):
    out = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = [max(closes[i] - closes[i - 1], 0.0)
             for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0.0)
              for i in range(1, len(closes))]
    ag = sum(gains[:period]) / period
    al = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        ag = (ag * (period - 1) + gains[i]) / period
        al = (al * (period - 1) + losses[i]) / period
        out[i + 1] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def own_pctb(closes, period=20, k=2.0):
    out = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        w = closes[i - period + 1:i + 1]
        m = sum(w) / period
        var = sum((x - m) ** 2 for x in w) / period
        sd = math.sqrt(var)
        lo, hi = m - k * sd, m + k * sd
        out[i] = (closes[i] - lo) / (hi - lo) if hi > lo else 0.5
    return out


def own_atr_ratio(candles, period=14, mean_w=200):
    """Wilder ATR% / its trailing mean_w mean (same seeding as
    backtest.atr_adx_series, reimplemented)."""
    n = len(candles)
    h = [c[2] for c in candles]
    l = [c[3] for c in candles]
    cl = [c[4] for c in candles]
    atr = [None] * n
    if n > 2 * period:
        tr = [0.0] * n
        for i in range(1, n):
            tr[i] = max(h[i] - l[i], abs(h[i] - cl[i - 1]),
                        abs(l[i] - cl[i - 1]))
        s = sum(tr[1:period + 1])
        for i in range(period + 1, n):
            s = s - s / period + tr[i]
            atr[i] = s / period
    atr_pct = [atr[i] / cl[i] if atr[i] is not None else None
               for i in range(n)]
    ratio = [None] * n
    filled = [x if x is not None else 0.0 for x in atr_pct]
    run = 0.0
    for i in range(n):
        run += filled[i]
        if i >= mean_w:
            run -= filled[i - mean_w]
        if i >= mean_w - 1 and atr_pct[i - mean_w + 1] is not None \
                and atr_pct[i] is not None:
            mean200 = run / mean_w
            if mean200:
                ratio[i] = atr_pct[i] / mean200
    return ratio


def independent_fade():
    meta = json.load(open(os.path.join(
        HERE, "kline_cache", "BTC_15m_730d.json")))
    span_start, span_end = meta["requested_start_ms"], meta["requested_end_ms"]
    split = span_start + 0.70 * (span_end - span_start)
    tallies = {k: [0, 0] for k in
               ("fade_test", "fade_train", "quiet_test", "quiet_train",
                "gate12_test", "storm_test")}
    per_coin = {}
    for coin in COINS8:
        d = json.load(open(os.path.join(
            HERE, "kline_cache", f"{coin}_15m_730d.json")))
        candles = d["candles"]
        closes = [c[4] for c in candles]
        rsi = own_rsi(closes)
        pctb = own_pctb(closes)
        ratio = own_atr_ratio(candles)
        cw = cn = 0
        for i in range(95, len(candles) - 1):  # composite warmup W-1
            if pctb[i] is None or rsi[i] is None:
                continue
            low = pctb[i] < 0 or rsi[i] <= 30
            high = pctb[i] > 1 or rsi[i] >= 70
            call = 1 if (low and not high) else -1 if (high and not low) else 0
            if call == 0:
                continue
            out = closes[i + 1] - closes[i]
            if out == 0:
                continue
            win = int((call > 0) == (out > 0))
            period = "test" if candles[i][0] >= split else "train"
            t = tallies[f"fade_{period}"]
            t[0] += win
            t[1] += 1
            if period == "test":
                cw += win
                cn += 1
            if ratio[i] is not None:
                if ratio[i] < 0.8:
                    t = tallies[f"quiet_{period}"]
                    t[0] += win
                    t[1] += 1
                if period == "test" and ratio[i] <= 1.2:
                    tallies["gate12_test"][0] += win
                    tallies["gate12_test"][1] += 1
                if period == "test" and ratio[i] > 1.2:
                    tallies["storm_test"][0] += win
                    tallies["storm_test"][1] += 1
        per_coin[coin] = dict(wins=cw, n=cn, acc=cw / cn if cn else None)
    out = {k: dict(wins=w, n=n, acc=w / n if n else None)
           for k, (w, n) in tallies.items()}
    out["per_coin_test"] = per_coin
    out["split_ms"] = split
    return out


# ----------------------------------------------------------------------
# 2. Trade-model OOS calibration
# ----------------------------------------------------------------------
def trade_model_oos():
    import trade_model_backtest as tm
    rows = []
    for coin in tm.COINS:
        rows += tm.build_rows(coin)
    rows.sort(key=lambda r: r["t"])
    ts = np.array([r["t"] for r in rows])
    bounds = [np.quantile(ts, q) for q in (0, .2, .4, .6, .8, 1.0)]
    oos, ps, folds = [], [], []
    for k in range(1, 5):
        train = [r for r in rows if r["t"] < bounds[k]]
        test = [r for r in rows if bounds[k] <= r["t"] < bounds[k + 1]
                or (k == 4 and r["t"] == bounds[5])]
        beta = tm.fit_ridge_logistic(
            np.array([r["x"] for r in train]),
            np.array([r["y"] for r in train], float))
        p = tm.predict(beta, np.array([r["x"] for r in test]))
        y = np.array([r["y"] for r in test], float)
        folds.append(dict(fold=k + 1, train_n=len(train),
                          test_n=len(test),
                          acc=float(np.mean((p > .5) == (y > .5))),
                          brier=float(np.mean((p - y) ** 2))))
        oos += test
        ps += list(p)
    return oos, [float(p) for p in ps], folds


def summarise_tm(oos, ps):
    ys = [r["y"] for r in oos]
    res = {}
    res["raw"] = cal.calibration_summary(ps, ys)
    res["by_coin"] = cal.grouped_summary(ps, ys, [r["coin"] for r in oos])
    regimes = ["quiet" if r["quiet"] else "storm" if r["storm"]
               else "normal" for r in oos]
    res["by_regime"] = cal.grouped_summary(ps, ys, regimes)
    for method in ("platt", "isotonic"):
        wf = cal.walk_forward_calibrate(ps, ys, method,
                                        min_train=50000, block=25000)
        res[f"wf_{method}"] = dict(
            eval_n=wf["eval_n"], raw_brier=wf["raw"]["brier"],
            cal_brier=wf["cal"]["brier"], raw_eceq=wf["raw"]["ece_quantile"],
            cal_eceq=wf["cal"]["ece_quantile"],
            blocks=wf["blocks"])
    # full-sample Platt params (descriptive, not a fit to ship)
    res["platt_full"] = repr(cal.fit_platt(ps, ys))
    # selective + cluster bootstrap by window and by day
    correct = [int((p > .5) == (y == 1)) for p, y in zip(ps, ys)]
    sel = [(c, r["t"]) for c, p, r in zip(correct, ps, oos)
           if abs(p - .5) >= .05]
    res["acc_cluster_window"] = br.cluster_bootstrap_ci(
        correct, [r["t"] for r in oos], n_boot=2000)
    res["acc_cluster_day"] = br.cluster_bootstrap_ci(
        correct, [r["t"] // 86400000 for r in oos], n_boot=2000)
    res["sel5_cluster_window"] = br.cluster_bootstrap_ci(
        [c for c, _ in sel], [t for _, t in sel], n_boot=2000)
    res["sel5_n"] = len(sel)
    res["effective_n"] = br.effective_n(correct, [r["t"] for r in oos])
    res["baselines"] = dict(
        random=br.baseline_random(len(ys)),
        majority_insample=br.baseline_majority(ys),
        fade_sign=br.baseline_sign([r["fade"] for r in oos], ys, "fade"),
        prior_momentum=br.baseline_sign(
            [r["prior_sign"] for r in oos], ys, "prior_momentum"),
        prior_fade=br.baseline_sign(
            [-r["prior_sign"] for r in oos], ys, "prior_fade"))
    return res


# ----------------------------------------------------------------------
# 3. Paper-log voices (offline, grader cache only)
# ----------------------------------------------------------------------
VOICES = {
    "core_model_prob_up": lambda r: r.get("model_prob_up"),
    "kalshi_mid": lambda r: (r.get("kalshi_15m") or {}).get("yes_mid"),
    "settlement_prob": lambda r: (r.get("shadow") or {}).get(
        "settlement_prob.p_settle_up"),
    "settlement_har": lambda r: (r.get("shadow") or {}).get(
        "settlement_prob_har.p_settle_up"),
    "trade_model_p_up": lambda r: (r.get("shadow") or {}).get(
        "trade_model_5w.p_up"),
    "trade_model_p_settle": lambda r: (r.get("shadow") or {}).get(
        "trade_model_5w.p_settle_up"),
    "lgbm_p_up": lambda r: r.get("lgbm_p_up"),
    "lgbm_blend": lambda r: r.get("lgbm_blend_p_up"),
    "allaboutai": lambda r: r.get("allaboutai_p_up"),
    "ai_enhanced": lambda r: r.get("ai_enhanced_p_up"),
    "cryptobert_stance": lambda r: r.get("ai_p_up"),
    "calibration_shrink": lambda r: (r.get("shadow") or {}).get(
        "calibration_shrink.p_cal"),
    "shrink_to_mid": lambda r: (r.get("shadow") or {}).get(
        "shrink_to_mid.p_up"),
    "settle_v1": lambda r: (r.get("shadow") or {}).get("settle_v1.p_up"),
}


def paper_rows():
    rows = [json.loads(l) for l in
            open(os.path.join(HERE, "paper_log.jsonl")) if l.strip()]
    cache = json.load(open(os.path.join(
        HERE, "grader_cache.json")))["candles"]

    def close_dt(r):
        k = r.get("kalshi_15m") or {}
        if k.get("close_time"):
            return datetime.fromisoformat(
                k["close_time"].replace("Z", "+00:00"))
        ts = datetime.fromisoformat(r["ts"])
        e = int(ts.timestamp())
        return datetime.fromtimestamp(e - e % 900 + 900, timezone.utc)

    def quarantined(r):
        return bool(r.get("sample") or r.get("quarantined")
                    or r.get("social_source") == "sample")

    seen, graded, missing = {}, [], 0
    for r in rows:
        if quarantined(r):
            continue
        seen.setdefault((r["coin"], close_dt(r)), r)  # earliest scan
    for (coin, cd), r in sorted(seen.items(), key=lambda kv: kv[0][1]):
        open_ms = int(cd.timestamp()) * 1000 - 900000
        entry = cache.get(f"coinbase-primary|{coin}|{open_ms}")
        candle = (entry or {}).get("value") if entry else None
        if not candle:
            missing += 1
            continue
        y = 1 if candle["c"] >= candle["o"] else 0  # tie = UP
        graded.append(dict(row=r, y=y, window=int(cd.timestamp()),
                           coin=coin,
                           regime=(r.get("shadow") or {}).get(
                               "vol_regime.regime") or "unknown"))
    return rows, graded, missing


def summarise_paper(graded):
    res = {"voices": {}}
    mids = [VOICES["kalshi_mid"](g["row"]) for g in graded]
    ys_all = [g["y"] for g in graded]
    for name, fn in VOICES.items():
        pairs = [(fn(g["row"]), g["y"], g) for g in graded]
        pairs = [(p, y, g) for p, y, g in pairs
                 if isinstance(p, (int, float)) and 0.0 <= p <= 1.0]
        if len(pairs) < 20:
            res["voices"][name] = dict(n=len(pairs), small=True)
            continue
        ps = [p for p, _, _ in pairs]
        ys = [y for _, y, _ in pairs]
        s = cal.calibration_summary(ps, ys)
        entry = {k: s[k] for k in
                 ("n", "base_rate", "mean_p", "brier", "brier_base_rate",
                  "brier_skill_vs_base", "logloss", "ece_width",
                  "ece_quantile", "accuracy")}
        entry["buckets"] = s["buckets"]
        entry["platt_full"] = repr(cal.fit_platt(ps, ys))
        if name != "kalshi_mid":
            btm = br.beat_the_mid(
                ps, [VOICES["kalshi_mid"](g["row"]) for _, _, g in pairs],
                ys)
            entry["beat_mid"] = {k: btm[k] for k in
                                 ("n", "mean_brier_diff", "n_disagree",
                                  "voice_right_when_disagree",
                                  "disagree_acc")}
        res["voices"][name] = entry
    # grouped for the three voices that matter most
    for name in ("core_model_prob_up", "trade_model_p_up", "kalshi_mid"):
        fn = VOICES[name]
        pairs = [(fn(g["row"]), g["y"], g) for g in graded]
        pairs = [(p, y, g) for p, y, g in pairs
                 if isinstance(p, (int, float))]
        for dim in ("coin", "regime"):
            grp = cal.grouped_summary([p for p, _, _ in pairs],
                                      [y for _, y, _ in pairs],
                                      [g[dim] for _, _, g in pairs])
            res["voices"][name][f"by_{dim}"] = {
                k: {kk: v[kk] for kk in
                    ("n", "base_rate", "mean_p", "brier", "accuracy",
                     "ece_quantile", "small")}
                for k, v in grp.items()}
    # walk-forward calibration on paper voices (time order)
    for name in ("core_model_prob_up", "trade_model_p_up",
                 "ai_enhanced", "kalshi_mid"):
        fn = VOICES[name]
        pairs = [(fn(g["row"]), g["y"]) for g in graded]
        pairs = [(p, y) for p, y in pairs if isinstance(p, (int, float))]
        if len(pairs) < 500:
            continue
        for method in ("platt", "isotonic"):
            wf = cal.walk_forward_calibrate(
                [p for p, _ in pairs], [y for _, y in pairs], method,
                min_train=400, block=100)
            res["voices"][name][f"wf_{method}"] = dict(
                eval_n=wf["eval_n"], raw_brier=wf["raw"]["brier"],
                cal_brier=wf["cal"]["brier"],
                raw_eceq=wf["raw"]["ece_quantile"],
                cal_eceq=wf["cal"]["ece_quantile"],
                raw_acc=wf["raw"]["accuracy"],
                cal_acc=wf["cal"]["accuracy"],
                last_block=wf["blocks"][-1] if wf["blocks"] else None)
    # core score -> Platt on raw score, walk-forward (the honest
    # replacement for the fixed model_prob_up slope)
    pairs = [(g["row"].get("score"), g["y"]) for g in graded]
    pairs = [(s, y) for s, y in pairs if isinstance(s, (int, float))]
    if len(pairs) >= 500:
        # expanding: fit on first 400, then refit every 100
        cal_ps, eval_ys = [], []
        for start in range(400, len(pairs), 100):
            model = cal.fit_platt_scores(
                [s for s, _ in pairs[:start]],
                [y for _, y in pairs[:start]])
            for s, y in pairs[start:start + 100]:
                cal_ps.append(model.predict_one(s))
                eval_ys.append(y)
        res["core_score_platt_wf"] = dict(
            eval_n=len(eval_ys),
            summary={k: cal.calibration_summary(cal_ps, eval_ys)[k]
                     for k in ("n", "brier", "ece_quantile", "accuracy")},
            final_model=repr(cal.fit_platt_scores(
                [s for s, _ in pairs], [y for _, y in pairs])))
    # cluster bootstrap: core accuracy + Brier diff vs mid, by window
    core = [(VOICES["core_model_prob_up"](g["row"]),
             VOICES["kalshi_mid"](g["row"]), g["y"], g["window"])
            for g in graded]
    core = [c for c in core if isinstance(c[0], (int, float))]
    correct = [int((p >= .5) == (y == 1)) for p, m, y, w in core]
    res["core_acc_cluster_window"] = br.cluster_bootstrap_ci(
        correct, [w for *_, w in core], n_boot=2000)
    paired = [c for c in core if isinstance(c[1], (int, float))]
    diffs = [(p - y) ** 2 - (m - y) ** 2 for p, m, y, w in paired]
    res["core_brier_diff_vs_mid_cluster"] = br.cluster_bootstrap_ci(
        diffs, [w for *_, w in paired], n_boot=2000)
    # baselines on graded paper windows
    def shadow_sign(key, thr=0.3):
        calls = []
        for g in graded:
            v = (g["row"].get("shadow") or {}).get(key)
            calls.append(0 if not isinstance(v, (int, float))
                         or abs(v) < thr else (1 if v > 0 else -1))
        return calls
    res["baselines"] = dict(
        random=br.baseline_random(len(ys_all)),
        majority_insample=br.baseline_majority(ys_all),
        market_implied=br.baseline_market_implied(mids, ys_all),
        meanrev_fade_sign=br.baseline_sign(
            shadow_sign("meanrev_fade"), ys_all, "meanrev_fade_|v|>=0.3"),
        prior_candle_fade_sign=br.baseline_sign(
            shadow_sign("prior_candle_fade"), ys_all,
            "prior_candle_fade_|v|>=0.3"))
    return res


def strip_buckets(obj):
    if isinstance(obj, dict):
        return {k: strip_buckets(v) for k, v in obj.items()
                if k not in ("buckets", "buckets_quantile", "brier_diff")}
    if isinstance(obj, list):
        return [strip_buckets(x) for x in obj]
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--skip-tm", action="store_true")
    args = ap.parse_args()
    out = {}

    print("== 1. independent fade recomputation (own RSI/%B/ATR) ==")
    fade = independent_fade()
    out["independent_fade"] = fade
    for k in ("fade_test", "fade_train", "quiet_test", "quiet_train",
              "gate12_test", "storm_test"):
        v = fade[k]
        print(f"  {k:<12} {v['acc'] * 100:.4f}%  n={v['n']}")
    print("  per-coin test:", {c: f"{v['acc'] * 100:.2f}%/{v['n']}"
                               for c, v in fade["per_coin_test"].items()})

    if not args.skip_tm:
        print("== 2. trade-model OOS calibration ==")
        oos, ps, folds = trade_model_oos()
        out["tm_folds"] = folds
        tm = summarise_tm(oos, ps)
        out["tm"] = strip_buckets(tm)
        print(cal.format_summary("TM raw OOS", tm["raw"]))
        print("  platt full-sample:", tm["platt_full"])
        for m in ("wf_platt", "wf_isotonic"):
            v = tm[m]
            print(f"  {m}: eval_n={v['eval_n']} Brier "
                  f"{v['raw_brier']:.6f}->{v['cal_brier']:.6f} "
                  f"ECEq {v['raw_eceq']:.4f}->{v['cal_eceq']:.4f}")
        print("  acc cluster(window):", tm["acc_cluster_window"])
        print("  acc cluster(day):", tm["acc_cluster_day"])
        print("  sel>=5pt cluster(window):", tm["sel5_cluster_window"],
              "n=", tm["sel5_n"])
        print("  effective n:", tm["effective_n"])
        print("  baselines:", json.dumps(tm["baselines"], default=str))
        print("  by coin:", {c: (v["n"], round(v["accuracy"], 4),
                                 round(v["brier"], 4),
                                 round(v["ece_quantile"], 4))
                             for c, v in tm["by_coin"].items()})
        print("  by regime:", {c: (v["n"], round(v["accuracy"], 4),
                                   round(v["brier"], 4),
                                   round(v["ece_quantile"], 4))
                               for c, v in tm["by_regime"].items()})

    print("== 3. paper-log voices ==")
    rows, graded, missing = paper_rows()
    out["paper_meta"] = dict(log_rows=len(rows),
                             last_ts=rows[-1]["ts"] if rows else None,
                             graded_windows=len(graded),
                             missing_from_cache=missing)
    print(" ", out["paper_meta"])
    paper = summarise_paper(graded)
    out["paper"] = strip_buckets(paper)
    for name, v in paper["voices"].items():
        if v.get("small"):
            print(f"  {name:<22} n={v['n']} (small, skipped)")
            continue
        btm = v.get("beat_mid") or {}
        print(f"  {name:<22} n={v['n']:>5} acc={v['accuracy'] * 100:5.2f}% "
              f"Brier={v['brier']:.4f} skill={v['brier_skill_vs_base']:+.3f} "
              f"ECEq={v['ece_quantile']:.4f} mean_p={v['mean_p']:.3f} "
              f"base={v['base_rate']:.3f} "
              f"dBrier_vs_mid={btm.get('mean_brier_diff')} "
              f"platt={v['platt_full']}")
    print("  core acc cluster(window):", paper["core_acc_cluster_window"])
    print("  core dBrier vs mid cluster:",
          paper["core_brier_diff_vs_mid_cluster"])
    print("  baselines:", json.dumps(paper["baselines"], default=str))
    if "core_score_platt_wf" in paper:
        print("  core score Platt WF:", paper["core_score_platt_wf"])

    if args.json:
        with open(args.json, "w") as f:
            json.dump(out, f, indent=1, default=str)
        print("wrote", args.json)


if __name__ == "__main__":
    main()
