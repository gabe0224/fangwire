# FANGWIRE 2.0 Report — 2026-12-29

Accuracy-only objective (fees deleted per the maintainer). Core/logging continuity preserved.
All new voices shadow, zero scoring weight until proof (≥200 decided, >50%
cluster-aware, beat-the-mid same-minute, calibrated). Live build 2026-12-29 04:18 CT
at https://fangwire.batchandbuild.workers.dev/

## 1. Reproduction (Part A — FANGWIRE_2_0_PART_A.md)
- Momentum composite 90d: 49.08% 15m / 48.91% 1h — exact. Discrepancy: offline
  backtest anchors 90d to wall-clock, truncating aging cache (49.0%/n=14,229);
  fix recommended, not applied.
- Fade 730d: 54.4% (n=25,323), quiet 56.5% — identical rerun; independent
  recomputation 54.37%/56.54%.
- Trade model: 52.17% pooled OOS (n=393,457), selective 56.04% (n=37,096);
  coefficients match frozen file exactly.
- Target mismatch confirmed: backtests completed t→t+1; paper core in-progress
  ~min 4–6 → same-window. Live fade 38.4% on same-window target vs 54.4%
  backtest — not comparable.

## 2. Calibration + backtest rigor (calibration.py, backtest_rigor.py, BACKTEST_RIGOR.md)
- Trade model OOS well calibrated (ECE 0.0036); Platt/isotonic recalibration
  worsens walk-forward Brier — ship none; isotonic banned here.
- Core overconfident: Brier 0.2526 worse than base rate, Δ vs Kalshi mid
  +0.0510 CI [+0.024,+0.074]. CryptoBERT stance, not P(up).
- Settlement voices ~69%, ΔBrier vs mid −0.002..−0.005, ~3 clustered days.
- Purged walk-forward + embargo, cluster bootstrap, effective-n (DEFF 2.29),
  Bonferroni/Holm/BH, baselines. Fade/TM survive multiple-testing correction.

## 3. Regime + strategies + selector + cross-asset (Part B)
- regime_strategies.py: 11-regime transparent classifier, probs/evidence/
  transitioning; 4 strategies (momentum, mean reversion w/ ≥2 exhaustion
  evidences, breakout, no-trade); selector SIT OUT capable; cross-asset
  BTC/ETH lead-lag/corr/beta/spillover. Paper-logged shadow.
- Backtest 730d 497,082 windows: selector 50.9%; mean reversion 53.7% active,
  54.3% strong, monotonic in exhaustion count — only real voice. Momentum
  continuation 47.8%, breakout 44.5% losing at 15m. Cross-asset spillover
  following 48.0% contrarian — logged only.
- Recommendation: do not promote selector; judge exhaustion MR in paper.

## 4. App quant section + ChartScanAI + registry (Part C)
- Worker quantAnalysis: regime, strategy support shares (not win probs),
  multi-TF votes, cross-asset, model-vs-market, uncertainty/sample, why +
  contradictory evidence. Ask AI "Why better than alternatives?" grounded,
  says when not clearly better.
- ChartScanAI alerts carry regime/strategy; accuracy monitor by coin/strategy/
  regime, calibration buckets, coverage, drift flag.
- EXPERIMENTS.md + experiments.json: 33 experiments, promotion criteria,
  no silent production changes.

## 5. Chart Intelligence Engine (CHART_INTELLIGENCE.md)
- Deterministic patterns/candlesticks/structure (BOS/CHoCH/FVG/supply-demand),
  MTF confluence 5m–1d, annotations, structured reader, Ask AI grounded
  (cannot invent patterns; developing never confirmed). Shadow paper-logged.
- Honest: patterns ~coin-flip walk-forward (62,301 windows); confirmed worse
  than developing; random-walk FP 74% any pattern / 30% confirmed.
  Descriptive value only, zero weight.

## 6. Premium UI redesign (UI_REDESIGN_2026-12-29.md)
- Institutional terminal system mobile-first: deep navy/graphite, restrained
  cyan/blue/purple neon, tabular numbers, market summary strip, premium call
  cards, watchlist rows, mismatches feed, bottom nav retained.
- Calls ON charts: strike line, direction/lock marker, call chip mobile /
  side panel desktop, merged with pattern annotations, Call toggle.
- 0 ids/handlers/functions lost; phone + desktop headless verified.

## What improved / what didn't
Improved: measurement rigor, calibration honesty, regime/strategy shadow
infrastructure, mean-reversion exhaustion voice identified, quant transparency,
chart description, UI.
Didn't: no voice promoted; core still ~50% and overconfident; selector,
momentum continuation, breakout, patterns, cross-asset following all fail
backtest promotion. Settlement + exhaustion MR + sign-agree remain candidates
for paper-forward proof.
