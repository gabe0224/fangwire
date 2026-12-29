# FANGWIRE Experiment Registry

Objective: **accuracy of UP/DOWN resolution only.** No fee/P&L framing.
Machine-readable twin: `experiments.json` (keep both in sync; the
test in `test_part_c.py` checks ids/statuses match).

## No silent production changes

- Core scoring, thresholds, weights, logging, and grading never change silently.
- Every production-affecting change is pre-registered here first, versioned (v2 beside v1), and announced with a new build stamp.
- Shadow/display voices carry zero scoring weight until promotion criteria are met and recorded here.
- Backtest-only evidence never promotes; paper-forward or locked out-of-sample evidence is required.
- If a change is reverted, the revert is recorded here with the reason.

## Promotion criteria (all required)

- **min_decided**: 200
- **hit_rate**: >50% with cluster-aware confidence interval excluding 50% (coins in the same window are correlated; naive binomial CIs are too narrow)
- **beat_the_mid**: Directional accuracy must beat simply following the market mid at the same decision minute (beat-the-mid test), not just beat 50%
- **calibration**: Stated probabilities/support must calibrate: bucket hit rates monotonic and within sampling error of stated values; Brier score no worse than the market mid
- **out_of_sample**: Evidence must be paper-forward or locked out-of-sample; in-sample backtest alone never promotes
- **one_change**: Promotion is one pre-registered change at a time, versioned (v2 beside v1), never a silent retune
- **accuracy_only**: Judged on UP/DOWN resolution accuracy only; no fee/P&L framing (the maintainer, 2026-12-29)

## Experiments

| id | status | weight | hypothesis | evidence |
|---|---|---|---|---|
| `core_call` | production | 1 | 15m/1h fundamentals + social + crowding composite calls UP/DOWN direction. | Paper-graded 50.1% (261/521) at 2026-12-29 snapshot; backtest ~49% OOS. Proof bar NOT cleared. |
| `quant_regime_display` | display_only | 0 | Regime label + competing strategy support shares explain the call and its alternatives better than a single score. | No accuracy evidence yet; simplified worker-computed live display counterpart to Part B regime_selector. Support shares are relative support, not win probabilities. |
| `regime_selector` | shadow_paper | 0 | 11-regime classifier + momentum/mean-reversion/breakout/no-trade selector with cross-asset features beats a single composite. | Backtest in regime_strategies_backtest.py / FANGWIRE_2_0_PART_B.md (Part B); paper-forward collecting as shadow signal regime_selector. Regime/strategy shares are relative fit, not calibrated probabilities. |
| `chartscanai` | shadow_paper | 0 | Trader indicator confluence (BB/RSI/VWAP/EMA/MACD/volume/S-R/flow) flags temporary momentum shifts, especially against the crowd. | 200-day sim: strength>=55 54.0%, strong>=65 55.5%, strong UP 57.7%. Live paper grading collecting; on-device monitor now splits by coin/strategy/regime with calibration, coverage, drift. |
| `shift_watch` | shadow_paper | 0 | Core not BUY UP + AI-enhanced correction/fade/funding alignment catches up-reversals in bearish tape. | 0 flags in first ~800 rows; collecting. |
| `meanrev_fade` | shadow_paper | 0 | Fading stretched extremes beats continuation at 15m. | 730d backtest 54.4% (56.5% quiet tape), cluster CI above 50%; blending into momentum failed (47.5%). Strongest simple signal; still shadow. |
| `trade_model_5w` | shadow_paper | 0 | Past-5 candle features predict next-window direction selectively. | 730d 52.17% all, 56.0% selective; paper selective 63.1% (53/84) small sample. |
| `lgbm_5w` | shadow_paper | 0 | Gradient boosting beats ridge on past-5 features. | OOS Brier 0.24915 vs ridge 0.24923 (marginal); paper selective 63.0% (63/100). |
| `ai_enhanced` | shadow_paper | 0 | Educated blend beside the core improves direction calls. | Paper selective 56.0% (256/457), UP side 61.1% (n=211). Beside core, never replaces it. |
| `allaboutai_correction` | shadow_paper | 0 | Correction vs market mid adds directional information. | Paper selective 53.9% (230/427); original lockbox CI crossed zero. |
| `ai_sentiment` | shadow_paper | 0 | Transformer stance on social posts beats keyword counting. | Paper 52.5% (385/734), heavily UP-skewed sample. |
| `settlement_prob_har` | shadow_paper | 0 | Distance-to-strike / vol / time estimates settle probability better than mid alone. | Brier beats naive in backtest; drives lock display blend, not the core call. |
| `locked_calls` | collecting | 0 | Freezing direction at first 65% settle-probability crossing is a disciplined, gradeable record. | 0 graded locks at 2026-12-29; buckets collecting. Same-minute comparison only. |
| `late_calls` | collecting | 0 | Near-settlement locked calls grade honestly when compared same-minute. | Collecting; high hit rate expected because outcome is mostly decided. |
| `prior_candle_fade` | shadow_paper | 0 | Prior candle direction fades next window. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `book_imbalance` | shadow_paper | 0 | Coinbase book imbalance predicts short-term direction. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `btc_spillover` | shadow_paper | 0 | BTC move spills into alt direction. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `calibration_shrink` | shadow_paper | 0 | Shrinking stated probabilities toward 50% improves calibration. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `crowding_extreme` | shadow_paper | 0 | Extreme long/short crowding fades. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `exhaustion` | shadow_paper | 0 | Extreme composite scores mark exhaustion, not continuation. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `fade_clv` | shadow_paper | 0 | Fade entries judged by closing-line value vs mid. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `funding_extreme` | shadow_paper | 0 | Extreme funding fades the crowded side. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `late_favorite` | shadow_paper | 0 | Late-window favorite keeps winning (lock-in). | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `liquidation_event` | shadow_paper | 0 | Liquidation cascades mark local extremes. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `longshot_veto` | shadow_paper | 0 | Veto longshot-side calls with poor base rates. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `rti_dispersion` | shadow_paper | 0 | Venue price dispersion flags unreliable settlement basis. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `settlement_prob` | shadow_paper | 0 | Settlement fair-value (non-HAR) baseline. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `spread_lifecycle` | shadow_paper | 0 | Spread widening/narrowing lifecycle predicts resolution. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `taker_flow_divergence` | shadow_paper | 0 | Taker flow diverging from price predicts reversal. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `tie_rounding` | shadow_paper | 0 | Near-strike tie/rounding effects on resolution. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `vol_regime` | shadow_paper | 0 | Volatility regime gates which signals work (fade collapsed in high ATR). | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `vwap_reversion` | shadow_paper | 0 | VWAP stretch reverts. | Paper-logged and graded with the shadow suite; no promotion evidence yet. |
| `xvenue_gap` | shadow_paper | 0 | Cross-venue price gap (superseded by xvenue_mismatch_v2 where present). | Paper-logged and graded with the shadow suite; no promotion evidence yet. |

## Change log

- 2026-12-29: 2.0 Part C: quantitative regime/strategy display (worker simplified v1), ChartScanAI regime/strategy tags + accuracy monitor splits, this registry. Zero scoring weight; core call, logging, grading unchanged.

## How to add an experiment

1. Add the entry here and in `experiments.json` BEFORE it runs.
2. State the hypothesis, decision minute, and grading basis up front.
3. Log it paper-forward at zero scoring weight.
4. Promote only when every promotion criterion is met; record the
   numbers (n, hit rate, cluster-aware CI, beat-the-mid, calibration)
   in the change log with the build stamp that shipped it.
