# Backtest rigor — how FANGWIRE numbers should be produced and read
*2026-12-29, FANGWIRE 2.0 part A. Utilities: `backtest_rigor.py`
(stdlib, numpy fast path for cluster bootstrap means), calibration:
`calibration.py`, tests: `test_calibration.py`. Accuracy-only:
nothing here prices fees/asks, and a rigorous accuracy CI is still
not an edge claim. Core scoring/logging untouched; shadows zero
weight until the existing promotion bar is met.*

## The five failure modes this guards against

1. **Correlated pooled samples.** 8–9 coins share each 15m window
   and move together (~75% same-direction). Pooled n=393,457
   coin-windows is not 393k independent trials. Naive binomial CIs
   are roughly 2× too narrow; z-scores roughly 2× too big.
2. **Split leakage.** Features look back (past-5 windows, trailing-96
   normalisers, 200-candle ATR mean) and labels look forward (next
   candle close vs this close; or same-window open→close for
   in-progress voices). Random splits, and even time splits without
   purge/embargo, leak outcome information into training.
3. **Selection across many tests.** 40 signals × 2 horizons (90d
   study), 17 × 2 plus folds/regimes/sessions/per-coin cells (730d
   study), plus every shadow variant since. The best-looking cell
   is expected to look good by chance; uncorrected p-values on the
   winner are meaningless.
4. **No baseline, or the wrong one.** Beating 50% is not the bar.
   The bars, in increasing honesty: coin flip → majority direction
   (chosen on train) → momentum/fade sign → **market-implied**
   (Kalshi mid direction + Brier). A voice that beats 50% but loses
   to the mid carries no information the market lacks.
5. **Target mismatch.** Backtests grade *completed candle t →
   candle t+1*. Live core/most shadows score the *in-progress*
   candle at ~minute 4–6 and are graded on that same window's
   open→close (AUDIT_2026-12-28.md #1). Numbers from the two targets
   are not comparable and must never be averaged, ranked together,
   or used to validate each other. Every reported number must name
   its target: feature time, outcome window, outcome definition
   (close-vs-prev-close / close-vs-open / tie rule), venue basis
   (Binance USDT / Coinbase USD / BRTI settlement proxy).

## Utilities (`backtest_rigor.py`)

### Purged walk-forward splits with embargo
`purged_walk_forward_splits(times, n_folds, embargo, label_horizon)`
— expanding folds over time; training rows whose label window
`[t, t+label_horizon]` reaches the test segment are purged, and
rows inside `embargo` before the test start are dropped.
`check_no_leakage(...)` verifies both properties.

Settings for FANGWIRE targets (times in ms):
- Completed→next 15m: `label_horizon = 900_000` (outcome candle),
  `embargo >= 900_000` minimum; use embargo = longest feature
  lookback (96 windows = 86,400,000 ms) when features are refit
  per fold and normaliser overlap matters, or accept and disclose
  the smaller embargo when features are fixed a priori.
- In-progress same-window voices: decision at minute ~4–6, label
  resolves at window close: `label_horizon` = time from decision
  to close; embargo at least one full window so no training label
  resolves inside the test window.
- Trade model past-5: features end at the last completed window,
  label is the next window open→close: purge 1 window at fold
  boundaries (its current quantile folds do not purge; with
  98k-row folds the boundary overlap is ~9 rows/fold — negligible
  numerically, but purge anyway so the claim is clean).

### Cluster bootstrap CIs
`cluster_bootstrap_ci(values, clusters)` resamples whole clusters:
- **by window timestamp** (all coins in one 15m window) — the
  default for pooled coin-window accuracy/Brier;
- **by day** — stricter; captures regime clustering across windows
  (extreme signals fire in time-clusters). Report both when they
  differ materially; the wider one governs claims.
`effective_n(values, clusters)` gives the design-effect diagnostic:
how many independent trials the pooled n is actually worth.
`naive_binom_ci` exists only to show the contrast — never headline
it for pooled data.

### Multiple testing
`bonferroni`, `holm` (same family-wise guarantee, more power —
prefer Holm), `benjamini_hochberg` (FDR; for screening candidate
lists where some false leads are acceptable).
Rules:
- State the test count m *before* quoting any p-value, including
  variants that were tried and dropped. If m is unknowable
  (open-ended shadow exploration), say so and treat paper-forward
  data as the only confirmatory sample.
- Promotion decisions (shadow → weight) use family-wise control
  (Holm/Bonferroni) on top of the existing bar (≥200 decided,
  accuracy significantly >50% cluster-aware, beat-the-mid).
- Screening (which candidates to paper-log) may use BH at q=0.05,
  labelled as screening.
- Correlated tests (fade family = one phenomenon) make Bonferroni
  conservative; that is acceptable for promotion, and consistency
  across folds/regimes/coins is the complementary evidence.

### Baselines
`baseline_random` (50% ± sampling sd), `baseline_majority`
(train-chosen direction), `baseline_sign` (momentum sign, fade
sign, any {-1,0,+1} call set with call rate), 
`baseline_market_implied` (mid direction accuracy + mid Brier),
`beat_the_mid` (paired Brier difference + disagreement record;
significance via cluster bootstrap on the paired differences).
Every voice report includes, on the *same rows*: n, call rate,
accuracy, Brier, market-implied Brier/accuracy where mids exist,
and the fade/momentum sign baselines where the data allows.

## Calibration protocol (`calibration.py`)

- Report Brier, log-loss, ECE (width **and** quantile buckets —
  FANGWIRE probs cluster near 0.5, so width buckets are mostly
  empty and quantile buckets do the work), reliability table with
  Wilson CIs and n per bucket, split by coin and by vol regime.
  Buckets/groups with n<30 are anecdotes; mark them, never rank on
  them. Per-coin paper cells (~120 windows/coin) have ±9pt Wilson
  intervals — descriptive only.
- Platt (`fit_platt`, on logit(p)) for smooth voices; isotonic
  (`fit_isotonic`, PAVA + smoothing) only with large n (≥5k) —
  on paper-scale n it memorises noise. `fit_platt_scores` maps raw
  scores (e.g. composite) to probabilities; a fitted slope near or
  below zero is the calibration-language statement of "this score
  does not predict direction".
- **Walk-forward only**: `walk_forward_calibrate` fits on the past
  (expanding, optional embargo) and evaluates on future blocks.
  Full-sample Platt parameters may be reported descriptively but
  never as evidence. Calibrating on the same rows you grade is
  in-sample and will flatter every voice.
- Calibration ≠ edge. A perfectly calibrated 52% voice still loses
  to a 55¢ ask. Calibration's job is honest probabilities for
  sizing/edge arithmetic done elsewhere, and detecting
  overconfidence (Platt a<1) or wrong-signed scores (a≤0).

## Reporting checklist (every future backtest/paper readout)

1. Target definition (feature time, outcome, tie rule, venue).
2. Data span, cache files, and whether the window is anchored to
   wall-clock now (see FANGWIRE_2_0_PART_A.md: `backtest.py`
   offline reruns silently truncate as the cache ages — pin the
   span or the numbers drift).
3. Split scheme: folds, purge, embargo, what was selected on train
   vs fixed a priori, and the test count m.
4. n, call rate, clusters, effective n; cluster-bootstrap CI
   (window; day if materially wider).
5. Baselines on identical rows, market-implied where available.
6. Calibration summary for any probability voice.
7. What would falsify it: the pre-registered bar and the sample
   that will judge it (paper-forward, fresh span), stated before
   looking.

## Worked example

`fangwire2_part_a_analysis.py` applies all of the above to the
trade-model OOS predictions and the paper-log voices; results and
interpretation in `FANGWIRE_2_0_PART_A.md`. Reproduce:
`python3 fangwire2_part_a_analysis.py --json /tmp/part_a.json`
(~2–3 min, offline, read-only). Tests:
`python3 -m unittest test_calibration -v`.
