#!/usr/bin/env python3
"""Tests for calibration.py + backtest_rigor.py (stdlib unittest).

Run: python3 -m unittest test_calibration -v
Synthetic data only; no network, no paper log, no core imports.
"""
import math
import random
import unittest

import backtest_rigor as br
import calibration as cal


def synth(n=6000, seed=11, overconf=1.0, base_shift=0.0):
    """True p near 0.5; reported p = overconf-scaled logit + shift."""
    rng = random.Random(seed)
    ps, ys = [], []
    for _ in range(n):
        true_p = 0.5 + rng.uniform(-0.10, 0.10)
        z = cal.logit(true_p) * overconf + base_shift
        ps.append(cal.sigmoid(z))
        ys.append(1 if rng.random() < true_p else 0)
    return ps, ys


class TestMetrics(unittest.TestCase):
    def test_brier_logloss_known(self):
        self.assertAlmostEqual(cal.brier([0.5, 0.5], [1, 0]), 0.25)
        self.assertAlmostEqual(cal.brier([1.0, 0.0], [1, 0]), 0.0)
        self.assertAlmostEqual(cal.logloss([0.5], [1]), math.log(2))
        self.assertLess(cal.logloss([0.9], [1]), cal.logloss([0.6], [1]))

    def test_ece_perfect_and_bad(self):
        ps = [0.5] * 1000
        ys = [1] * 500 + [0] * 500
        self.assertAlmostEqual(cal.ece(ps, ys), 0.0, places=9)
        ps = [0.9] * 1000
        self.assertAlmostEqual(cal.ece(ps, ys), 0.4, places=9)

    def test_buckets_wilson(self):
        bins = cal.reliability_buckets([0.55] * 100, [1] * 55 + [0] * 45)
        b = [x for x in bins if x["n"]][0]
        self.assertEqual(b["n"], 100)
        self.assertAlmostEqual(b["obs_rate"], 0.55)
        self.assertLess(b["ci_lo"], 0.55)
        self.assertGreater(b["ci_hi"], 0.55)
        self.assertFalse(b["small"])

    def test_quantile_buckets_equal_count(self):
        ps, ys = synth(1000)
        bins = cal.reliability_buckets(ps, ys, 10, "quantile")
        self.assertTrue(all(90 <= b["n"] <= 110 for b in bins))

    def test_input_validation(self):
        with self.assertRaises(ValueError):
            cal.brier([0.5], [1, 0])
        with self.assertRaises(ValueError):
            cal.brier([1.5], [1])
        with self.assertRaises(ValueError):
            cal.brier([], [])


class TestPlatt(unittest.TestCase):
    def test_recovers_overconfidence(self):
        ps, ys = synth(overconf=3.0)
        model = cal.fit_platt(ps, ys)
        self.assertLess(model.a, 0.6)          # shrink toward 0.5
        self.assertGreater(model.a, 0.15)
        self.assertLess(cal.brier(model.predict(ps), ys),
                        cal.brier(ps, ys))

    def test_identity_on_calibrated(self):
        ps, ys = synth(overconf=1.0)
        model = cal.fit_platt(ps, ys)
        self.assertAlmostEqual(model.a, 1.0, delta=0.35)
        self.assertAlmostEqual(model.b, 0.0, delta=0.2)

    def test_base_shift(self):
        ps, ys = synth(base_shift=0.8)
        model = cal.fit_platt(ps, ys)
        self.assertLess(model.b, -0.3)         # pull probs down

    def test_platt_scores(self):
        rng = random.Random(5)
        scores, ys = [], []
        for _ in range(4000):
            s = rng.uniform(-1, 1)
            scores.append(s)
            ys.append(1 if rng.random() < cal.sigmoid(0.4 * s) else 0)
        model = cal.fit_platt_scores(scores, ys)
        self.assertAlmostEqual(model.a, 0.4, delta=0.25)
        # wrong-signed score (the composite story) fits negative a
        ys_flip = [1 - y for y in ys]
        self.assertLess(cal.fit_platt_scores(scores, ys_flip).a, 0)


class TestIsotonic(unittest.TestCase):
    def test_monotone_and_improves(self):
        ps, ys = synth(overconf=3.0)
        model = cal.fit_isotonic(ps, ys)
        rates = [b[2] for b in model.blocks]
        self.assertEqual(rates, sorted(rates))
        self.assertLess(cal.brier(model.predict(ps), ys),
                        cal.brier(ps, ys))

    def test_clamps_outside_range(self):
        model = cal.fit_isotonic([0.4, 0.6] * 50, [0, 1] * 50)
        self.assertEqual(model.predict_one(0.0), model.blocks[0][2])
        self.assertEqual(model.predict_one(1.0), model.blocks[-1][2])

    def test_smoothing_avoids_extremes(self):
        model = cal.fit_isotonic([0.1, 0.9], [0, 1], smoothing=1.0)
        for p in (0.1, 0.9):
            self.assertTrue(0.0 < model.predict_one(p) < 1.0)


class TestWalkForward(unittest.TestCase):
    def test_past_only_and_improves(self):
        ps, ys = synth(6000, overconf=3.0)
        wf = cal.walk_forward_calibrate(ps, ys, "platt",
                                        min_train=1000, block=500)
        self.assertEqual(wf["eval_n"], 5000)
        self.assertFalse(any(wf["fitted"][:1000]))
        self.assertTrue(all(wf["fitted"][1000:]))
        self.assertLess(wf["cal"]["brier"], wf["raw"]["brier"])
        for blk in wf["blocks"]:
            self.assertLessEqual(blk["train_n"], blk["test_lo"])

    def test_embargo_respected(self):
        ps, ys = synth(3000)
        wf = cal.walk_forward_calibrate(ps, ys, "isotonic",
                                        min_train=1000, block=500,
                                        embargo=100)
        for blk in wf["blocks"]:
            self.assertEqual(blk["train_n"], blk["test_lo"] - 100)

    def test_grouped_summary(self):
        ps, ys = synth(2000)
        groups = ["BTC"] * 1000 + ["ETH"] * 990 + ["DOGE"] * 10
        out = cal.grouped_summary(ps, ys, groups)
        self.assertEqual(set(out), {"BTC", "ETH", "DOGE"})
        self.assertTrue(out["DOGE"]["small"])
        self.assertFalse(out["BTC"]["small"])


class TestRigor(unittest.TestCase):
    def test_purged_splits_no_leakage(self):
        times = list(range(0, 10000, 10))
        folds = br.purged_walk_forward_splits(times, n_folds=4,
                                              embargo=100,
                                              label_horizon=10)
        self.assertEqual(len(folds), 4)
        self.assertEqual(br.check_no_leakage(folds, times, 10, 100), [])
        for f in folds:
            self.assertGreater(f["n_purged"], 0)
            self.assertTrue(all(times[i] < f["test_lo_time"]
                                for i in f["train_idx"]))

    def test_cluster_ci_wider_than_naive_when_correlated(self):
        rng = random.Random(3)
        vals, clus = [], []
        for w in range(300):
            hot = rng.random() < 0.5
            for _ in range(9):
                vals.append(1 if rng.random() < (0.75 if hot else 0.35)
                            else 0)
                clus.append(w)
        boot = br.cluster_bootstrap_ci(vals, clus, n_boot=800)
        lo, hi = br.naive_binom_ci(sum(vals), len(vals))
        self.assertGreater(boot["hi"] - boot["lo"], hi - lo)
        eff = br.effective_n(vals, clus)
        self.assertLess(eff["n_eff"], eff["n"])

    def test_cluster_ci_independent_close_to_naive(self):
        rng = random.Random(4)
        vals = [1 if rng.random() < 0.55 else 0 for _ in range(4000)]
        clus = list(range(4000))
        boot = br.cluster_bootstrap_ci(vals, clus, n_boot=800)
        lo, hi = br.naive_binom_ci(sum(vals), len(vals))
        self.assertAlmostEqual(boot["hi"] - boot["lo"], hi - lo,
                               delta=0.01)

    def test_multiple_testing(self):
        pvals = [0.001, 0.02, 0.04, 0.5]
        adj, rej, per = br.bonferroni(pvals)
        self.assertAlmostEqual(per, 0.0125)
        self.assertEqual(rej, [True, False, False, False])
        hadj, hrej = br.holm(pvals)
        self.assertTrue(hrej[0])
        self.assertTrue(all(h <= a + 1e-12 for h, a in zip(hadj, adj)))
        badj, brej = br.benjamini_hochberg(pvals)
        self.assertTrue(brej[0])
        self.assertTrue(all(b <= h + 1e-12 for b, h in zip(badj, hadj)))

    def test_baselines(self):
        ys = [1, 1, 0, 1, 0]
        self.assertEqual(br.baseline_majority(ys, [0, 0, 1])["direction"],
                         "down")
        fade = br.baseline_sign([-1, -1, 1, 0, 1], ys, "fade")
        self.assertEqual(fade["n"], 4)
        self.assertAlmostEqual(fade["call_rate"], 0.8)
        mkt = br.baseline_market_implied([0.6, 0.4, 0.5, None], [1, 0, 1, 1])
        self.assertEqual(mkt["n_decided"], 2)
        self.assertEqual(mkt["accuracy"], 1.0)
        btm = br.beat_the_mid([0.7, 0.3], [0.55, 0.55], [1, 0])
        self.assertLess(btm["mean_brier_diff"], 0)
        self.assertEqual(btm["n_disagree"], 1)
        self.assertEqual(btm["voice_right_when_disagree"], 1)


if __name__ == "__main__":
    unittest.main()
