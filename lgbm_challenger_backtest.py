#!/usr/bin/env python3
"""LightGBM challenger vs ridge-logistic past-5 trade model.

Same rows/features/folds as trade_model_backtest.py (expanding
walk-forward, folds 2-5 pooled OOS). Configs are pre-registered
shallow/regularized variants — all reported, none selected on OOS
for shipping unless it clearly beats ridge Brier 0.2492 / selective
|p-.5|>=.05 56.0%. Also tests 50/50 ridge+LGBM blend (AI complements
algo: ensemble check, not replacement).
Run: .venv/bin/python lgbm_challenger_backtest.py
"""
import json, os
import numpy as np
import lightgbm as lgb
from trade_model_backtest import (COINS, FEATURES, build_rows,
                                  fit_ridge_logistic, predict, metrics,
                                  selective)

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIGS = {
    "lgbm_d2_l7": dict(max_depth=2, num_leaves=7, learning_rate=0.03,
                       n_estimators=300, min_child_samples=500,
                       subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                       reg_lambda=10.0),
    "lgbm_d3_l15": dict(max_depth=3, num_leaves=15, learning_rate=0.03,
                        n_estimators=300, min_child_samples=500,
                        subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                        reg_lambda=10.0),
    "lgbm_d2_l7_100": dict(max_depth=2, num_leaves=7, learning_rate=0.05,
                           n_estimators=100, min_child_samples=1000,
                           subsample=0.8, subsample_freq=1,
                           colsample_bytree=0.8, reg_lambda=20.0),
}

def main():
    all_rows = []
    for coin in COINS:
        all_rows += build_rows(coin)
    all_rows.sort(key=lambda r: r["t"])
    ts = np.array([r["t"] for r in all_rows])
    bounds = [np.quantile(ts, q) for q in (0, .2, .4, .6, .8, 1.0)]
    oos_y, preds = [], {k: [] for k in CONFIGS}
    ridge_p = []
    for k in range(1, 5):
        train = [r for r in all_rows if r["t"] < bounds[k]]
        test = [r for r in all_rows
                if bounds[k] <= r["t"] < bounds[k + 1]
                or (k == 4 and r["t"] == bounds[5])]
        Xtr = np.array([r["x"] for r in train]); ytr = np.array([r["y"] for r in train], float)
        Xte = np.array([r["x"] for r in test]); yte = np.array([r["y"] for r in test], float)
        beta = fit_ridge_logistic(Xtr, ytr)
        ridge_p += list(predict(beta, Xte))
        oos_y += list(yte)
        for name, cfg in CONFIGS.items():
            cfg = dict(cfg)
            n_est = cfg.pop("n_estimators")
            params = {**cfg, "objective": "binary", "seed": 7,
                      "num_threads": 4, "verbosity": -1}
            bst = lgb.train(params, lgb.Dataset(Xtr, label=ytr),
                            num_boost_round=n_est)
            preds[name] += list(bst.predict(Xte))
        print(f"fold {k+1} done (train {len(train)}, test {len(test)})")
    y = np.array(oos_y); rp = np.array(ridge_p)
    print("\n=== POOLED WALK-FORWARD OOS (same folds as ridge) ===")
    out = {"ridge": metrics(rp, y, "ridge-logistic past5")}
    selective(rp, y, 0.05)
    for name in CONFIGS:
        p = np.array(preds[name])
        out[name] = metrics(p, y, name)
        selective(p, y, 0.03); selective(p, y, 0.05)
        blend = 0.5 * rp + 0.5 * p
        out[name + "+ridge50"] = metrics(blend, y, name + " + ridge 50/50")
        selective(blend, y, 0.05)
    json.dump(out, open(os.path.join(HERE, "lgbm_challenger_results.json"), "w"),
              indent=1)
    print("\nwrote lgbm_challenger_results.json")

if __name__ == "__main__":
    main()
