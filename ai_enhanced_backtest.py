#!/usr/bin/env python3
"""AI-ENHANCED educated blend backtest (price/market parts only).

the maintainer 2026-12-27 educated guess: logit(P_enh) = logit(mid)
+ AllAboutAI correction + 0.35*logit(ridge+LGBM blend)
+ 0.15*CryptoBERT social tilt.
Social tilt CANNOT backtest (no historical social archive) — it is
paper-forward only; this script evaluates blend-without-social vs
proxy mid vs AllAboutAI alone vs ridge+LGBM blend alone, minute-3
rows from allaboutai_backtest.build_all, same purge/lockbox split.
Caveat: ridge/LGBM coefficients were fit on 730d including this
180d span (mild in-sample optimism for blend term, disclosed);
AllAboutAI coef here refit walk-forward-style per split.
"""
import json, math, os
import numpy as np
import shadow
from allaboutai_backtest import (build_all, fit_offset_ridge, predict,
                                logit, report, day_cluster_ci, logloss)

HERE = os.path.dirname(os.path.abspath(__file__))


def blend_p(rows):
    out = []
    for r in rows:
        feat = r["x"][:20]
        ridge_logit = shadow.TRADE_MODEL_INTERCEPT + sum(
            b * x for b, x in zip(shadow.TRADE_MODEL_COEF, feat))
        p_ridge = 1 / (1 + math.exp(-ridge_logit))
        p_lgbm = shadow._lgbm_p_up(feat)
        out.append(0.5 * p_ridge + 0.5 * p_lgbm)
    return np.array(out)


def enhanced_p(rows, p_aa, p_blend, w_blend=0.35):
    mid = np.array([r["mid"] for r in rows])
    total = (logit(p_aa) - logit(mid)) + w_blend * logit(p_blend)
    total = np.clip(total, -1.2, 1.2)
    return 1 / (1 + np.exp(-(logit(mid) + total)))


def main():
    rows = build_all()
    ts = np.array([r["t"] for r in rows])
    lock_start = ts.max() - 7 * 86400000
    dev = [r for r in rows if r["t"] < lock_start]
    lock = [r for r in rows if r["t"] >= lock_start]
    X = lambda rs: np.array([r["x"] for r in rs])
    Y = lambda rs: np.array([r["y"] for r in rs], float)
    OFF = lambda rs: logit(np.array([r["mid"] for r in rs]))

    # walk-forward OOS on dev (same folds/purge as allaboutai)
    dts = np.array([r["t"] for r in dev])
    bounds = [np.quantile(dts, q) for q in (0, .4, .55, .7, .85, 1.0)]
    oos_rows, oos_aa = [], []
    for k in range(1, 5):
        train = [r for r in dev if r["t"] < bounds[k] - 86400000]
        test = [r for r in dev if bounds[k] <= r["t"] < bounds[k + 1]
                or (k == 4 and r["t"] == bounds[5])]
        beta = fit_offset_ridge(X(train), Y(train), OFF(train))
        oos_rows += test
        oos_aa += list(predict(beta, X(test), OFF(test)))
    oos_aa = np.array(oos_aa)
    oos_blend = blend_p(oos_rows)
    res = {}
    res["oos_aa"] = report(oos_rows, oos_aa, "OOS AllAboutAI alone")
    res["oos_enhanced_nosocial"] = report(
        oos_rows, enhanced_p(oos_rows, oos_aa, oos_blend),
        "OOS AI-ENHANCED (no social tilt)")
    y = Y(oos_rows)
    res["oos_blend_alone"] = {
        "acc": float(np.mean((oos_blend > .5) == (y > .5))),
        "brier": float(np.mean((oos_blend - y) ** 2)),
        "logloss": float(np.mean(logloss(oos_blend, y)))}
    print(f"\nOOS ridge+LGBM blend alone (directional, unanchored): "
          f"acc {res['oos_blend_alone']['acc']*100:.2f}% "
          f"Brier {res['oos_blend_alone']['brier']:.4f} "
          f"logloss {res['oos_blend_alone']['logloss']:.4f}")
    # weight sensitivity (pre-registered grid, all reported)
    res["w_sensitivity"] = {}
    for w in (0.0, 0.2, 0.35, 0.5, 0.75):
        p = enhanced_p(oos_rows, oos_aa, oos_blend, w)
        res["w_sensitivity"][str(w)] = {
            "brier": float(np.mean((p - y) ** 2)),
            "logloss": float(np.mean(logloss(p, y)))}
        print(f"  w_blend={w}: Brier {res['w_sensitivity'][str(w)]['brier']:.5f} "
              f"logloss {res['w_sensitivity'][str(w)]['logloss']:.5f}")
    # lockbox
    train = [r for r in dev if r["t"] < lock_start - 86400000]
    beta = fit_offset_ridge(X(train), Y(train), OFF(train))
    lock_aa = predict(beta, X(lock), OFF(lock))
    lock_blend = blend_p(lock)
    res["lockbox_aa"] = report(lock, lock_aa, "LOCKBOX AllAboutAI alone")
    res["lockbox_enhanced_nosocial"] = report(
        lock, enhanced_p(lock, lock_aa, lock_blend),
        "LOCKBOX AI-ENHANCED (no social tilt)")
    json.dump(res, open(os.path.join(HERE, "ai_enhanced_results.json"), "w"),
              indent=1)
    print("\nwrote ai_enhanced_results.json")


if __name__ == "__main__":
    main()
