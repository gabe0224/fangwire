# FANGWIRE 2.0 part A — reproduction, calibration, backtest rigor
*2026-12-29. Accuracy-only (no fees/asks/edge claims). Core scoring
and logging untouched; all shadows remain zero weight. New code:
`calibration.py`, `backtest_rigor.py`, `test_calibration.py`
(20 tests, passing), `fangwire2_part_a_analysis.py`; protocol doc:
`BACKTEST_RIGOR.md`. All reruns offline from cache, outputs to
`/tmp` so no repo artifact was overwritten.*

## Verdict, plainly

**All three headline numbers reproduce exactly** when the data span
is pinned to the original cache. The one real discrepancy found is
a reproducibility trap: `backtest.py --offline` anchors its 90-day
window to wall-clock *now*, so rerunning it three days later
silently truncates the head of the cache and shifts the split
(49.0%, n=14,229 instead of 49.1%, n=14,714) with no warning.
Calibration: the trade model is genuinely well calibrated
out-of-sample and recalibrating it walk-forward makes it slightly
*worse* — leave it alone. The core `model_prob_up` is overconfident
and information-poor (Platt slope 0.29, Brier worse than the base
rate, far worse than the Kalshi mid). CryptoBERT stance carries
essentially zero directional information (Platt slope ≈ 0).
Isotonic recalibration hurt every voice tested, including at
n=343k — do not use it here. Settlement voices (~69% paper
accuracy) and next-direction voices (~51–55%) grade different
targets and must never be ranked together.

## 1. Reproduction

### Momentum composite ~49% (90d)
Claim (BACKTEST.md): composite |s|≥0.22, 15m TEST **49.1%**
(n=14,714), 1h TEST 48.9% (n=3,848); train 48.4%/48.9%.
- `python3 backtest.py --offline` (2026-12-29): **49.0%**
  (n=14,229) 15m, 49.3% (n=3,715) 1h — *discrepancy explained*:
  `get_candles` sets `end = now`, `start = end − 90d`, then filters
  the cache to that window. The cache ends 2026-12-26, so each
  passing day cuts ~96 candles off the head and moves the 70/30
  split. The doc's "reruns offline in ~16s" is only true on the
  day of the fetch.
- `python3 backtest.py --offline --days 94` (covers the full
  8,640-candle cache, 2026-09-27→12-26): **49.08% (7,221/14,714)**
  15m and **48.91% (1,882/3,848)** 1h — exact match, including
  bb_fade 54.7% (n=2,401) and rsi_fade 53.3% (n=1,912).
- Fix recommendation (not applied; core-adjacent): anchor offline
  reruns to the cache span (`--end` pin or span from cache
  metadata, as `shadow_backtest.py` already does), and print the
  effective span in the header.

### Fade 54.4% / quiet-tape 56.5% (730d)
Claim (SHADOW_BACKTEST.md): `fade_binary` 15m TEST **54.4%**
(n=25,323, cluster CI [53.4, 55.3]), train 54.6% (n=55,249);
`fade_atr_low_08` **56.5%** (n=5,102), train 55.5%.
- Rerun `shadow_backtest.py --offline` to `/tmp`: identical
  numbers; diff vs repo `SHADOW_BACKTEST.md` is only the run date
  and the manually appended deep-dive section. This script anchors
  to cache metadata, so it is rerun-stable.
- **Independent recomputation** (`fangwire2_part_a_analysis.py`
  §1, own RSI/%B/Wilder-ATR code, no imports from
  backtest/shadow_backtest): fade TEST **54.37%** (13,768/25,324),
  train 54.60% (30,168/55,250), quiet TEST **56.54%**
  (2,885/5,103), quiet train 55.49%, gate≤1.2× 54.78%
  (n=16,656), storm 53.56% (n=8,658). Two extra boundary calls in
  80,574 (one SOL test, one train) from floating-point %B at the
  band edge (rolling-sum vs direct-sum variance) — immaterial,
  and exactly the kind of thing independent recomputation exists
  to surface. Per-coin test 52.4% (HYPE) to 55.6% (ETH).

### Trade model past-5: 52.17% all / 56.0% selective (730d)
Claim (TRADE_MODEL.md): ridge-logistic expanding walk-forward,
folds 2–5 pooled OOS n=393,457, **52.17%**, Brier 0.2492, AUC
0.531; selective |P−50%|≥5pts **56.0%** (9.4% of windows).
- Replicated by importing `build_rows`/`fit_ridge_logistic`/
  `predict` only (not `main()`, so `trade_model_coef.json` was
  not rewritten): pooled **52.1668%**, Brier **0.249226**,
  selective ≥2/3/5/8pts = 53.62/54.38/**56.04**/55.40%
  (n=191,792/119,598/37,096/3,002). Fold accuracies
  52.21/52.35/52.33/51.77%. Refit-on-all coefficients match the
  frozen file exactly (max diff 0.0). Exact reproduction.
- Comparators on the same OOS rows: fade sign 54.61%
  (n=64,644, 16.4% call rate), prior-candle fade 51.97%,
  prior-candle momentum 48.03%, majority (in-sample) 50.25%.

### Target definitions (the part that invalidates naive comparisons)
| Study | Features at | Outcome | Tie | Venue basis |
|---|---|---|---|---|
| backtest.py 90d | close of completed candle t | sign(close[t+1]−close[t]) | excluded | Binance USDT |
| shadow_backtest 730d | close of completed candle t | sign(close[t+1]−close[t]) | excluded | Binance USDT |
| trade model 730d | past 5 **completed** windows | close>open of outcome window | excluded | Binance USDT |
| paper log (core + most shadows) | **in-progress** candle, ~min 4–6 | same window open→close | tie = UP | Coinbase USD candle (BRTI proxy) |
| paper settlement voices | in-progress + distance to strike | same window open→close | tie = UP | Coinbase USD candle |

Completed→next and in-progress→same-window are different events
(AUDIT_2026-12-28.md #1). The paper fade-family signs illustrate
it brutally: live `meanrev_fade` |v|≥0.3 graded **38.4%**
(83/216) and `prior_candle_fade` |v|≥0.3 **12.0%** (29/241) on
the same-window target, vs 54.4% for the completed-candle fade
backtest. That is target mismatch (partial-candle extremes tend
to persist to the close), not evidence the backtest was wrong —
and not evidence the live shadow is right, either. Any 2.0 voice
must declare which target it predicts and be graded only on it.

## 2. Calibration (`calibration.py`)

Stdlib-only Platt (Newton, L2 prior toward identity), isotonic
(PAVA, smoothing inside the pooling so monotonicity holds),
Brier/log-loss/ECE (width + quantile)/MCE, reliability buckets
with Wilson CIs, grouped by coin/regime, and
`walk_forward_calibrate` (expanding, fit-on-past-only, optional
embargo). Applied in `fangwire2_part_a_analysis.py` §2–3.

### Trade model OOS (n=393,457) — well calibrated, leave it alone
- Raw: mean_p 0.500, base 0.498, Brier 0.24923 (skill +0.003 vs
  base rate), log-loss 0.6916, ECE-width 0.0025, ECE-quantile
  0.0036. Buckets: p∈[0.40,0.50) mean 0.477 → obs 0.476
  (n=200,178); [0.50,0.60) 0.524 → 0.520 (n=193,111). Tails are
  thin and noisy ([0.60,0.70): 0.604 → 0.539, n=141).
- Full-sample Platt a=0.94, b=−0.01 (near identity).
  **Walk-forward** Platt (fit past 50k+, eval 343,457): Brier
  0.249247 → 0.249257, ECEq 0.0044 → 0.0056 — recalibration
  *hurts*. Walk-forward isotonic: Brier → 0.249401, ECEq →
  0.0215 — hurts more. Conclusion: raw TM probabilities are the
  calibrated ones; any recalibration layer is variance, not fix.
- By coin: ETH best (53.22%, Brier 0.2486), HYPE worst (50.50%,
  Brier 0.2504 — worse than naive 0.25, ECEq 0.0208, n=8,655).
  By vol regime: quiet 51.91% / normal 52.34% / storm 52.58%,
  ECEq ≤0.0087 in all — no regime miscalibration worth acting on.

### Paper-log voices (1,124 log rows → 1,106 graded deduped
windows, earliest scan per coin+window, Coinbase open→close,
tie=UP, offline from grader cache; 9 newest windows not yet in
cache, excluded)
Next-direction voices (comparable to each other, not to
settlement voices):

| Voice | n | Acc | Brier | Skill vs base | ECEq | Platt a (full-sample, descriptive) |
|---|---:|---:|---:|---:|---:|---:|
| trade_model_p_up | 1,098 | 54.46% | 0.2472 | +0.011 | 0.040 | 1.82 |
| lgbm_blend | 1,098 | 55.37% | 0.2472 | +0.011 | 0.050 | 1.86 |
| lgbm_p_up | 1,098 | 55.28% | 0.2473 | +0.011 | 0.040 | 1.85 |
| core_model_prob_up | 999 | 50.75% | 0.2526 | −0.011 | 0.047 | 0.29 |
| cryptobert_stance | 1,064 | 51.41% | 0.2663 | −0.065 | 0.132 | −0.03 |

- **Core** is overconfident and weak: Brier worse than predicting
  the base rate, Platt slope 0.29 (a 65% core prob is really
  ~55%), score→Platt walk-forward slope 0.21. Walk-forward Platt
  on core: Brier 0.2535 → 0.2524 (eval n=599) — small real gain,
  still worse than base rate. The fixed `model_prob_up` slope
  should eventually be replaced by a walk-forward-fitted one, but
  calibration cannot create direction the score doesn't have.
- **TM/LGBM paper Platt a≈1.8** looks "underconfident", but
  walk-forward Platt *worsened* Brier (0.2482 → 0.2492, eval
  n=698) and isotonic worsened it more (→0.2502). The full-sample
  slope is in-sample flattery on ~3 days of clustered windows.
  Do not sharpen. This is the calibration version of the
  multiple-testing trap.
- **CryptoBERT**: mean_p 0.590 vs base 0.508, slope ≈0 — stance
  is a bullishness meter, not a return probability. Keep at zero
  weight; if shown, label as stance, never as P(up).
- Per-coin paper cells (~110–123 windows/coin) and regime cells
  (quiet n=69–75) are descriptive only: e.g. TM quiet-regime
  paper accuracy 36% (n=75) vs 51.9% backtest — clustered noise
  until proven otherwise. Core by coin ranges 47.8% (ETH/SOL) to
  57.8% (ZEC) on ~110 each: Wilson ±9pts, no ranking justified.

Settlement-target voices (same-window; the ~69% is mostly
distance-already-moved, cf. Kalshi mid 67.53%, Brier 0.2020):

| Voice | n | Acc | Brier | ΔBrier vs mid |
|---|---:|---:|---:|---:|
| trade_model_p_settle | 999 | 69.87% | 0.1970 | −0.0046 |
| calibration_shrink | 999 | 69.07% | 0.1976 | −0.0040 |
| settlement_prob / _har | 999 | 69.67% | 0.1988/0.1989 | −0.0028/−0.0027 |
| allaboutai / ai_enhanced | 999 | 68.97/68.77% | 0.1996 | −0.0021/−0.0020 |
| kalshi_mid (baseline) | 1,007 | 67.53% | 0.2020 | — |
| core_model_prob_up | 999 | 50.75% | 0.2526 | **+0.0510** |

Settlement voices beat the mid's Brier by 0.002–0.005 on this
sample — directionally encouraging, ~3 days, clustered; not yet
evidence. Core vs mid ΔBrier +0.0510 with window-cluster CI
[+0.024, +0.074] — the core probability is decisively worse than
the market it claims to misprice. `shrink_to_mid` (n=50) and
`settle_v1` (n=27) are too small to read; their pretty Briers are
selection + tiny-n.

## 3. Rigor utilities (`backtest_rigor.py`, `BACKTEST_RIGOR.md`)

Purged walk-forward splits with embargo (+ leakage verifier),
cluster bootstrap by window/day, effective-n diagnostic,
Bonferroni/Holm/BH, and baselines (random / majority / sign /
market-implied / beat-the-mid). Applied findings:
- **TM accuracy cluster CIs**: all-windows 52.17% → window-cluster
  [51.93, 52.41], day-cluster [51.94, 52.41] (55,768 windows /
  582 days). Selective ≥5pts 56.04% → [55.27, 56.86]. Effective n
  ≈ 171,925 of 393,457 (design effect 2.29) — pooled n overstates
  independence ~2.3×, consistent with the ~75% same-direction
  rate. The TM/fade effects survive clustering easily; the
  composite's 90d "49.1%" does not survive much of anything
  (naive p=0.03, Bonferroni over the study's 80 pooled tests
  → p=1; its 730d 47.6% is the decisive read).
- **Multiple testing**: fade (naive p≈6e-44) and TM selective
  (p≈1e-119) survive any plausible correction (×80, ×1,000) —
  these are real accuracy effects. What correction *does* kill
  is best-cell shopping: per-coin/per-regime/session winners,
  quiet+CLV-style screened cells, and full-sample Platt slopes.
  Promotion stays family-wise (Holm) + paper-forward; screening
  may use BH, labelled as screening.
- **Baselines on identical rows** are now one call each; the
  market-implied baseline is mandatory wherever mids are logged.
  Paper baselines: majority 50.27%, market-implied 67.53%
  (settlement target), fade-family live signs 38.4%/12.0%
  (target mismatch, above).
- **Purge/embargo**: TM quantile folds don't purge the ~9
  boundary rows/fold (numerically negligible at 98k/fold, fix for
  cleanliness); completed→next studies need label_horizon=1
  window minimum; in-progress voices need embargo ≥1 window.
  Settings table in `BACKTEST_RIGOR.md`.

## Recommendations (no live changes made)
1. Pin `backtest.py` offline span to cache metadata; print span.
2. Ship no recalibration layer for TM/LGBM; raw probs are
   calibrated. Ban isotonic at paper scale (and it lost at 343k
   too).
3. When core probability is next touched: walk-forward Platt on
   score (slope ~0.2–0.3), labelled as calibrated-but-weak; the
   honest fix remains target/signal, not calibration.
4. Label CryptoBERT output as stance, not P(up).
5. Every future readout: target definition, span/cache, split +
   purge/embargo, test count m, cluster CI + effective n,
   baselines incl. market-implied, calibration summary —
   checklist in `BACKTEST_RIGOR.md`.
6. Settlement-voice ΔBrier vs mid is the most promising paper
   signal; judge it on the pre-registered bar over fresh windows,
   cluster-bootstrapped, not on this 3-day read.

## Reproduce
```
cd ~/workspace/crypto-signal-algo
python3 backtest.py --offline --days 94 --json /tmp/bt.json   # composite exact
python3 shadow_backtest.py --offline --md /tmp/s.md --json /tmp/s.json  # fade exact
python3 fangwire2_part_a_analysis.py --json /tmp/part_a.json  # indep. fade + calibration + rigor (~2.5 min)
python3 -m unittest test_calibration -v                       # 20 tests
```
Paper numbers are as of log row 1,124 (2026-12-29T10:05Z); reruns
will include newer windows.
