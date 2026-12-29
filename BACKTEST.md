# Backtest — Can chart indicators predict the next 15m/1h candle?
*Run 2026-12-26. Read-only research, $0, no trades. Code: `backtest.py`; data cached in `kline_cache/`; reruns offline in ~16s (`python3 backtest.py --offline`). This tests the **fundamentals/chart** part only — social and derivatives cannot be honestly backtested on free historical data (see DESIGN.md), so they are not in here.*

## Verdict, plainly

**Almost nothing predicts next-candle direction well, and the engine's current momentum-style composite predicts it slightly *worse* than a coin flip out-of-sample.** The one pattern that held up in both the train and test periods, at both horizons, on nearly every coin, is **mean reversion at extremes**: when price closes beyond its Bollinger band (or RSI is beyond 70/30), the next candle more often goes the *other* way. That is the opposite sign from most of what the current fundamentals score rewards.

Headline out-of-sample (TEST = last 30%, ~27 days, pooled across 8 coins):

| Signal | 15m TEST | 1h TEST |
|---|---:|---:|
| Bollinger %B beyond band, faded (`bb_pctb_meanrev`) | **54.7%** (n=2,401) | **52.6%** (n=585) |
| RSI >70/<30, faded (`rsi_meanrev_70_30`) | **53.3%** (n=1,912) | **52.6%** (n=496) |
| Train-best signal + low-ATR filter (`best_train_atr_low`) | 54.6% (n=326, wide CI) | 57.8% (n=142, wide CI) |
| Majority vote of train-top-5 signals | 50.6% (n=9,140) | 51.5% (n=1,547) |
| **Engine composite fundamentals, \|s\|≥0.22** | **49.1%** (n=14,714) | **48.9%** (n=3,848) |
| Donchian-20 breakout continuation | 46.0% (n=1,854) | 45.8% (n=496) |
| Baseline: always-down (train majority direction) | 51.3% | 50.1% |
| Baseline: coin flip | 50.0% | 50.0% |

Three honest qualifiers on the "winner" before anyone gets excited:

1. **One regime.** The 90 days tested (2026-09-27 → 2026-12-26) were a brutal bear market: BTC -42%, ETH -42%, SOL -52%, HYPE -26%, XRP -48%, NEAR -58%, BNB -40%, ZEC -52%. Mean-reversion-at-extremes may be partly a feature of *this* tape. It needs a multi-regime history before it earns real weight.
2. **Pooled n overstates independence.** At the same timestamp, two coins' next candles moved the same direction 75% of the time at 15m (75% at 1h) — 50% would be independence. A rough design-effect correction (pairwise correlation ≈0.50, cluster of 8 → effective n ≈ pooled/4.5) widens the Bollinger-fade 15m CI from the naive [52.7%, 56.7%] to about [50.5%, 58.9%]. Still suggestive, no longer decisive. Extreme signals also fire in time-clusters, which shrinks effective n further.
3. **Winning often ≠ winning much.** The Bollinger fade's mean signed next-candle return was only +0.41 bps at 15m and -10.60 bps at 1h; the RSI fade's was -0.81 bps at 15m despite winning 53.3% of calls — wins are small, losses are bigger. For a fixed-payout binary (Kalshi) accuracy is what matters, but only if the accuracy survives translation to Kalshi settlement and entry price, which is a separate, harder test (see Kalshi math below).

So: **does anything beat ~52–53% out-of-sample?** At 15m, the two mean-reversion-extreme signals do on the pooled numbers (54.7% and 53.3%), consistently with their train numbers (53.6% and 53.7%), and the Bollinger fade was above 52% on all 8 coins individually in test. At 1h the same signals scored 52.6%/52.6% on much smaller n, with CIs that include 50%. Everything momentum-flavoured — EMA trend, MACD, VWAP side, RSI momentum zone, breakouts, the composite at every threshold — was at or below 50% in test, most of it below in train too. Nobody should claim 60–70% next-15m direction accuracy from indicators; on this evidence the realistic ceiling for a selective signal is the low-to-mid 50s, in favourable regimes, before fees.

## Data and methodology

- **Data:** Binance spot `COINUSDT` klines from `data-api.binance.vision` (free, no key), fetched 2026-12-26, cached as JSON in `kline_cache/` (16 files). All 8 coins (BTC ETH SOL HYPE XRP NEAR BNB ZEC) had the full 90 days — no short-history coin. Per coin: 8,640 × 15m candles and 2,160 × 1h candles, 2026-09-27 → 2026-12-26, **zero gaps** in every series.
- **Task:** at the close of candle *t*, call the direction of candle *t+1* (close vs close). Each horizon is graded on its own candle grid (15m signals on 15m candles, 1h on 1h), so graded outcomes do not overlap in time within a coin. Ties (next close exactly equal) excluded: 335 at 15m test, 38 at 1h test.
- **Walk-forward split:** per coin/horizon, first 70% of evaluable candles = train, last 30% = test. 15m: 8,544 evaluable per coin (train 5,980, test 2,564, test from 2026-11-29). 1h: 2,100 per coin (train 1,470, test 630, test from 2026-11-30). **Headline claims use TEST only.** Full-period numbers are shown for context and marked with `*` — they are not out-of-sample.
- **Thresholds fixed a priori** (textbook zones, chosen before looking at results): RSI 55/45 momentum and 70/30 extremes, RSI cross of 50, MACD histogram sign/slope, rolling VWAP (96×15m / 48×1h, as the engine does) and ±0.2% deviation, Bollinger %B(20,2) 0.8/0.2 momentum and beyond-band (>1.0/<0.0) mean reversion, volume z>1 (engine definition: quote volume vs prior window), taker-buy ratio 0.55/0.45 and 0.60/0.40 (last candle and last 4), Donchian-20 breakout, Stochastic %K(14)/%D(SMA3) cross, CCI(20) ±100, ADX(14)>25 filter, ATR(14)% vs its 200-candle mean (high >1.2×, low <0.8×), composite |s| ≥ 0.10/0.22/0.35.
- **The only data-driven choices were made on TRAIN:** which base/component signal counts as "best" for the ATR/ADX filter variants (15m: `rsi_meanrev_70_30`; 1h: `bb_pctb_meanrev` — the two mean-reversion signals were the top two on train at both horizons, by a clear margin over everything else, which was ≤49.5% at 15m), and the top-5 majority-vote membership. Both were then applied unchanged to test. Minimum train n for eligibility: 800 (15m) / 250 (1h) decided calls, so a tiny-n fluke could not be "best".
- **Engine composite replicated exactly:** same sub-score formulas and weights as `signal_engine.fundamentals_score` (trend 30%, MACD 20%, RSI 15%, VWAP 15%, last-4 return×vol-z 10%, taker flow 10%), same 96/48-candle window, indicators re-seeded inside each window exactly as the live engine does. The fast implementation was verified against a literal transcription of the engine code (max difference 0.0 on sampled windows). Note this is the fundamentals **sub-score for one timeframe**; the live total also blends the other timeframe, social, and derivatives, so |s|≥0.22 here is not the same event as the engine's BUY UP/DOWN.
- **Multiple comparisons:** 40 signals × 2 horizons = 80 pooled tests, plus 640 per-coin cells. At a 5% false-positive rate you'd expect ~4 pooled "significant" results by chance if tests were independent — they aren't (signals overlap heavily; the mean-reversion family is one phenomenon wearing several costumes, see below). Treat any single z-score with suspicion; train+test+horizon+coin consistency is the evidence that matters.
- **CIs** in tables are naive normal-approximation 95% intervals on pooled n. Given the 75% cross-coin same-direction rate, they are **too narrow** — roughly 2.1× too narrow under the design-effect approximation above. z-scores are likewise inflated by ~2.1×.

## Baselines and regime

Pooled next-candle up-rate: 15m train 48.9%, test 48.7%; 1h train 48.0%, test 49.9%. Always-down (the train majority direction, applied honestly to test) scored 51.3% at 15m and 50.1% at 1h — i.e. **most momentum signals in the tables below did worse than just always saying "down"**, and worse than a coin flip. That is the bar, and it is not a high one.

## Results — 15m horizon (pooled, sorted by TEST accuracy)

| Signal | Type | TEST acc | 95% CI (naive) | TEST n | Call rate | z vs 50% | Mean signed next-candle return | TRAIN acc | TRAIN n | Full* |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `bb_pctb_meanrev` | base | **54.7%** | [52.7%, 56.7%] | 2,401 | 12% | +4.59 | +0.41 bps | 53.6% | 5,723 | 53.9% |
| `best_train_atr_low` | derived(train-selected) | **54.6%** | [49.2%, 60.0%] | 326 | 2% | +1.66 | +0.66 bps | 57.4% | 444 | 56.2% |
| `rsi_meanrev_70_30` | base | **53.3%** | [51.1%, 55.5%] | 1,912 | 9% | +2.88 | -0.81 bps | 53.7% | 4,285 | 53.6% |
| `best_train_adx25` | derived(train-selected) | **52.8%** | [50.3%, 55.2%] | 1,632 | 8% | +2.23 | -1.66 bps | 53.1% | 3,682 | 53.0% |
| `taker_last4_60_40` | base | **50.7%** | [49.2%, 52.3%] | 3,978 | 19% | +0.92 | +0.57 bps | 48.9% | 11,851 | 49.4% |
| `majority_top5_train` | derived(train-selected) | **50.6%** | [49.6%, 51.6%] | 9,140 | 45% | +1.13 | +0.89 bps | 49.8% | 22,288 | 50.1% |
| `comp_flow_sign` | component | **50.3%** | [49.6%, 51.0%] | 20,177 | 98% | +0.82 | +0.89 bps | 49.4% | 47,371 | 49.6% |
| `vol_z_confirm` | base | **50.2%** | [48.2%, 52.2%] | 2,452 | 12% | +0.20 | +4.27 bps | 48.1% | 5,354 | 48.8% |
| `taker_last4_55_45` | base | **50.0%** | [49.0%, 51.0%] | 10,220 | 50% | +0.00 | +0.49 bps | 49.4% | 26,254 | 49.6% |
| `taker_last_55_45` | base | **50.0%** | [49.1%, 50.8%] | 13,310 | 65% | -0.05 | +0.88 bps | 49.2% | 32,631 | 49.4% |
| `comp_rsi_sign` | component | **50.0%** | [49.3%, 50.6%] | 20,177 | 98% | -0.11 | +0.45 bps | 49.4% | 47,371 | 49.5% |
| `macd_hist_slope` | base | **49.8%** | [49.1%, 50.5%] | 20,177 | 98% | -0.63 | +1.26 bps | 48.8% | 47,371 | 49.1% |
| `combo_ema_vwap_taker` | combo | **49.6%** | [48.6%, 50.6%] | 9,472 | 46% | -0.78 | +1.23 bps | 48.2% | 22,604 | 48.6% |
| `ema_state_adx25` | combo | **49.5%** | [48.5%, 50.5%] | 9,652 | 47% | -0.92 | +0.47 bps | 49.1% | 20,958 | 49.2% |
| `comp_macd_sign` | component | **49.5%** | [48.8%, 50.1%] | 20,177 | 98% | -1.53 | +0.97 bps | 49.2% | 47,371 | 49.3% |
| `vwap_state` | base | **49.4%** | [48.8%, 50.1%] | 20,177 | 98% | -1.60 | +0.39 bps | 48.8% | 47,371 | 49.0% |
| `comp_vwap_sign` | component | **49.4%** | [48.8%, 50.1%] | 20,177 | 98% | -1.60 | +0.39 bps | 48.8% | 47,371 | 49.0% |
| `comp_trend_sign` | component | **49.4%** | [48.7%, 50.1%] | 20,177 | 98% | -1.68 | +0.44 bps | 48.9% | 47,371 | 49.0% |
| `composite_0.10` | composite | **49.4%** | [48.6%, 50.1%] | 17,508 | 85% | -1.60 | +1.07 bps | 48.6% | 39,950 | 48.9% |
| `macd_hist_sign` | base | **49.4%** | [48.7%, 50.0%] | 20,177 | 98% | -1.84 | +0.65 bps | 49.4% | 47,371 | 49.4% |
| `vwap_dev_strong` | base | **49.3%** | [48.6%, 50.0%] | 18,514 | 90% | -1.85 | +0.44 bps | 48.7% | 41,318 | 48.9% |
| `ema_state` | base | **49.3%** | [48.6%, 50.0%] | 20,177 | 98% | -1.99 | +0.07 bps | 48.9% | 47,371 | 49.0% |
| `comp_ret_sign` | component | **49.2%** | [48.5%, 49.9%] | 20,042 | 98% | -2.18 | +1.07 bps | 48.9% | 47,151 | 49.0% |
| `macd_sign_slope_agree` | base | **49.2%** | [48.2%, 50.1%] | 10,617 | 52% | -1.70 | +1.82 bps | 48.2% | 24,784 | 48.5% |
| `composite_equal_0.22` | composite | **49.2%** | [48.3%, 50.0%] | 13,805 | 67% | -1.97 | +1.26 bps | 48.3% | 30,115 | 48.6% |
| `composite_0.22` | composite | **49.1%** | [48.3%, 49.9%] | 14,714 | 72% | -2.24 | +0.97 bps | 48.4% | 32,070 | 48.6% |
| `composite_trendmacd_0.22` | composite | **49.0%** | [48.2%, 49.8%] | 15,630 | 76% | -2.45 | +0.82 bps | 48.7% | 34,079 | 48.8% |
| `price_vs_ema9` | base | **49.0%** | [48.3%, 49.7%] | 20,177 | 98% | -2.87 | +1.28 bps | 48.7% | 47,371 | 48.8% |
| `rsi_cross_50` | base | **49.0%** | [46.9%, 51.1%] | 2,150 | 10% | -0.95 | +0.16 bps | 47.6% | 5,593 | 47.9% |
| `cci_zones_100` | base | **49.0%** | [47.9%, 50.0%] | 8,266 | 40% | -1.89 | +1.65 bps | 47.9% | 18,774 | 48.2% |
| `last_candle_momentum` | reference | **48.9%** | [48.2%, 49.6%] | 19,851 | 97% | -3.03 | +0.75 bps | 48.6% | 46,914 | 48.7% |
| `combo_ema_macdslope` | combo | **48.9%** | [47.8%, 50.0%] | 8,350 | 41% | -2.04 | +1.62 bps | 47.2% | 19,767 | 47.7% |
| `ema_state_slope_agree` | base | **48.7%** | [47.8%, 49.7%] | 10,014 | 49% | -2.52 | +1.65 bps | 47.8% | 23,797 | 48.0% |
| `rsi_momentum_55_45` | base | **48.7%** | [47.9%, 49.5%] | 14,041 | 68% | -3.06 | +0.68 bps | 48.3% | 31,433 | 48.4% |
| `bb_pctb_momentum` | base | **48.6%** | [47.6%, 49.7%] | 8,796 | 43% | -2.54 | +1.64 bps | 47.6% | 19,982 | 47.9% |
| `combo_ema_rsi` | combo | **48.6%** | [47.8%, 49.4%] | 13,558 | 66% | -3.26 | +0.57 bps | 48.3% | 30,466 | 48.4% |
| `best_train_atr_high` | derived(train-selected) | **48.6%** | [45.0%, 52.1%] | 764 | 4% | -0.80 | -6.39 bps | 54.2% | 2,151 | 52.7% |
| `composite_0.35` | composite | **48.5%** | [47.6%, 49.5%] | 11,688 | 57% | -3.13 | +0.99 bps | 48.1% | 24,228 | 48.3% |
| `stoch_cross` | base | **48.5%** | [47.4%, 49.6%] | 8,272 | 40% | -2.68 | -0.17 bps | 49.5% | 19,283 | 49.2% |
| `donchian20_breakout` | base | **46.0%** | [43.7%, 48.2%] | 1,854 | 9% | -3.48 | +1.82 bps | 44.4% | 4,364 | 44.8% |

\* Full = train+test, **not** out-of-sample, context only. "Mean signed return" is the average next-candle return in the direction called, in basis points (1 bp = 0.01%) — it shows win-size asymmetry that accuracy hides.

## Results — 1h horizon (pooled, sorted by TEST accuracy)

| Signal | Type | TEST acc | 95% CI (naive) | TEST n | Call rate | z vs 50% | Mean signed next-candle return | TRAIN acc | TRAIN n | Full* |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `best_train_atr_low` | derived(train-selected) | **57.8%** | [49.6%, 65.9%] | 142 | 3% | +1.85 | +13.16 bps | 53.1% | 207 | 55.0% |
| `bb_pctb_meanrev` | base | **52.6%** | [48.6%, 56.7%] | 585 | 12% | +1.28 | -10.60 bps | 53.7% | 1,439 | 53.4% |
| `rsi_meanrev_70_30` | base | **52.6%** | [48.2%, 57.0%] | 496 | 10% | +1.17 | +0.04 bps | 53.6% | 1,068 | 53.3% |
| `vol_z_confirm` | base | **52.2%** | [48.4%, 55.9%] | 694 | 14% | +1.14 | +16.25 bps | 50.4% | 1,625 | 50.9% |
| `majority_top5_train` | derived(train-selected) | **51.5%** | [49.0%, 54.0%] | 1,547 | 31% | +1.19 | +6.37 bps | 50.8% | 3,780 | 51.0% |
| `rsi_cross_50` | base | **51.4%** | [47.2%, 55.6%] | 537 | 11% | +0.65 | +8.57 bps | 48.0% | 1,354 | 49.0% |
| `taker_last_55_45` | base | **50.6%** | [48.7%, 52.6%] | 2,519 | 50% | +0.62 | +4.34 bps | 49.9% | 6,454 | 50.1% |
| `stoch_cross` | base | **50.2%** | [48.0%, 52.4%] | 2,006 | 40% | +0.18 | +5.12 bps | 47.5% | 4,734 | 48.3% |
| `comp_rsi_sign` | component | **50.2%** | [48.8%, 51.6%] | 5,002 | 99% | +0.25 | +2.16 bps | 50.0% | 11,708 | 50.0% |
| `comp_macd_sign` | component | **49.8%** | [48.4%, 51.2%] | 5,002 | 99% | -0.25 | +2.26 bps | 48.9% | 11,708 | 49.2% |
| `ema_state` | base | **49.8%** | [48.4%, 51.2%] | 5,002 | 99% | -0.31 | +0.53 bps | 48.7% | 11,708 | 49.0% |
| `last_candle_momentum` | reference | **49.7%** | [48.3%, 51.1%] | 4,965 | 99% | -0.47 | +4.37 bps | 49.1% | 11,656 | 49.3% |
| `best_train_adx25` | derived(train-selected) | **49.6%** | [43.2%, 56.0%] | 236 | 5% | -0.13 | -19.64 bps | 53.0% | 628 | 52.1% |
| `macd_hist_sign` | base | **49.5%** | [48.1%, 50.8%] | 5,002 | 99% | -0.76 | +1.65 bps | 49.3% | 11,708 | 49.3% |
| `vwap_dev_strong` | base | **49.4%** | [48.0%, 50.9%] | 4,715 | 94% | -0.77 | +0.27 bps | 49.3% | 10,723 | 49.3% |
| `ema_state_adx25` | combo | **49.4%** | [47.3%, 51.6%] | 2,078 | 41% | -0.53 | -2.43 bps | 48.6% | 5,501 | 48.9% |
| `vwap_state` | base | **49.3%** | [47.9%, 50.7%] | 5,002 | 99% | -1.02 | +0.12 bps | 49.4% | 11,708 | 49.3% |
| `comp_vwap_sign` | component | **49.3%** | [47.9%, 50.7%] | 5,002 | 99% | -1.02 | +0.12 bps | 49.4% | 11,708 | 49.3% |
| `comp_trend_sign` | component | **49.2%** | [47.8%, 50.6%] | 5,002 | 99% | -1.10 | +0.11 bps | 48.5% | 11,708 | 48.7% |
| `composite_0.10` | composite | **49.1%** | [47.6%, 50.6%] | 4,316 | 86% | -1.19 | +1.65 bps | 48.9% | 10,316 | 48.9% |
| `composite_trendmacd_0.22` | composite | **49.0%** | [47.4%, 50.6%] | 3,930 | 78% | -1.24 | +1.91 bps | 48.4% | 9,098 | 48.6% |
| `price_vs_ema9` | base | **49.0%** | [47.6%, 50.4%] | 5,002 | 99% | -1.44 | +3.42 bps | 48.9% | 11,708 | 48.9% |
| `composite_0.22` | composite | **48.9%** | [47.3%, 50.5%] | 3,848 | 76% | -1.35 | +1.92 bps | 48.9% | 9,016 | 48.9% |
| `comp_flow_sign` | component | **48.9%** | [47.5%, 50.3%] | 5,002 | 99% | -1.58 | +0.41 bps | 49.4% | 11,708 | 49.2% |
| `composite_0.35` | composite | **48.8%** | [47.1%, 50.5%] | 3,313 | 66% | -1.41 | +2.53 bps | 48.6% | 7,522 | 48.7% |
| `composite_equal_0.22` | composite | **48.7%** | [47.1%, 50.3%] | 3,653 | 72% | -1.57 | +2.36 bps | 48.9% | 8,526 | 48.9% |
| `combo_ema_rsi` | combo | **48.6%** | [46.9%, 50.3%] | 3,318 | 66% | -1.60 | +0.97 bps | 48.5% | 7,544 | 48.5% |
| `rsi_momentum_55_45` | base | **48.6%** | [46.9%, 50.3%] | 3,435 | 68% | -1.66 | +0.99 bps | 48.7% | 7,842 | 48.7% |
| `taker_last4_55_45` | base | **48.4%** | [45.9%, 50.8%] | 1,625 | 32% | -1.31 | +0.01 bps | 49.2% | 4,620 | 49.0% |
| `ema_state_slope_agree` | base | **48.4%** | [46.5%, 50.3%] | 2,628 | 52% | -1.68 | +2.38 bps | 47.3% | 5,839 | 47.7% |
| `combo_ema_vwap_taker` | combo | **48.2%** | [46.2%, 50.2%] | 2,468 | 49% | -1.77 | +0.66 bps | 48.5% | 6,095 | 48.4% |
| `comp_ret_sign` | component | **48.1%** | [46.7%, 49.5%] | 4,987 | 99% | -2.70 | +1.63 bps | 49.4% | 11,675 | 49.0% |
| `macd_hist_slope` | base | **47.7%** | [46.3%, 49.1%] | 5,002 | 99% | -3.22 | +0.03 bps | 48.5% | 11,708 | 48.3% |
| `bb_pctb_momentum` | base | **47.5%** | [45.4%, 49.6%] | 2,195 | 44% | -2.33 | +1.60 bps | 47.5% | 4,819 | 47.5% |
| `macd_sign_slope_agree` | base | **47.2%** | [45.3%, 49.2%] | 2,535 | 50% | -2.80 | +1.65 bps | 47.8% | 5,973 | 47.6% |
| `combo_ema_macdslope` | combo | **47.0%** | [44.9%, 49.1%] | 2,089 | 41% | -2.73 | +0.66 bps | 46.6% | 4,825 | 46.8% |
| `cci_zones_100` | base | **46.9%** | [44.8%, 49.1%] | 2,080 | 41% | -2.81 | +1.31 bps | 47.2% | 4,530 | 47.1% |
| `taker_last4_60_40` | base | **45.9%** | [40.9%, 50.8%] | 388 | 8% | -1.62 | -0.88 bps | 49.3% | 1,341 | 48.5% |
| `donchian20_breakout` | base | **45.8%** | [41.4%, 50.1%] | 496 | 10% | -1.89 | -6.04 bps | 46.6% | 1,024 | 46.3% |
| `best_train_atr_high` | derived(train-selected) | **45.7%** | [37.8%, 53.6%] | 151 | 3% | -1.06 | -40.98 bps | 50.0% | 328 | 48.6% |

\* Full = train+test, **not** out-of-sample, context only.

## Per-coin TEST accuracy for the signals that matter

15m:

| Signal | BTC | ETH | SOL | HYPE | XRP | NEAR | BNB | ZEC | Pooled TEST |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bb_pctb_meanrev` | 53.4% (n=311) | 55.0% (n=322) | 55.2% (n=306) | 54.0% (n=287) | 54.8% (n=294) | 52.9% (n=291) | 55.3% (n=293) | 56.9% (n=297) | **54.7% (n=2,401)** |
| `rsi_meanrev_70_30` | 52.0% (n=273) | 56.7% (n=314) | 53.5% (n=269) | 57.6% (n=191) | 53.3% (n=227) | 49.8% (n=241) | 49.8% (n=207) | 53.2% (n=190) | **53.3% (n=1,912)** |
| `composite_0.22` | 52.0% (n=1,863) | 46.5% (n=1,848) | 50.0% (n=1,853) | 47.2% (n=1,810) | 49.2% (n=1,805) | 49.6% (n=1,822) | 49.1% (n=1,777) | 49.0% (n=1,936) | **49.1% (n=14,714)** |
| `donchian20_breakout` | 46.0% (n=211) | 43.0% (n=207) | 44.0% (n=207) | 48.6% (n=290) | 46.2% (n=221) | 45.0% (n=249) | 48.5% (n=235) | 45.3% (n=234) | **46.0% (n=1,854)** |
| `majority_top5_train` | 50.2% (n=1,132) | 49.6% (n=889) | 47.3% (n=1,136) | 51.0% (n=1,352) | 51.5% (n=1,235) | 51.3% (n=1,059) | 52.3% (n=1,139) | 51.2% (n=1,198) | **50.6% (n=9,140)** |
| `vol_z_confirm` | 49.2% (n=311) | 46.9% (n=311) | 48.9% (n=315) | 48.9% (n=317) | 49.7% (n=304) | 52.3% (n=300) | 52.6% (n=287) | 53.4% (n=307) | **50.2% (n=2,452)** |

1h:

| Signal | BTC | ETH | SOL | HYPE | XRP | NEAR | BNB | ZEC | Pooled TEST |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bb_pctb_meanrev` | 50.0% (n=84) | 53.6% (n=69) | 52.1% (n=71) | 53.7% (n=67) | 52.1% (n=71) | 51.4% (n=70) | 55.4% (n=74) | 53.2% (n=79) | **52.6% (n=585)** |
| `rsi_meanrev_70_30` | 46.3% (n=67) | 51.3% (n=74) | 61.8% (n=55) | 50.0% (n=30) | 54.9% (n=71) | 53.3% (n=60) | 52.6% (n=57) | 51.2% (n=82) | **52.6% (n=496)** |
| `composite_0.22` | 53.2% (n=491) | 48.3% (n=466) | 50.1% (n=481) | 46.2% (n=481) | 48.6% (n=477) | 49.8% (n=484) | 46.5% (n=477) | 48.5% (n=491) | **48.9% (n=3,848)** |
| `donchian20_breakout` | 45.7% (n=70) | 50.0% (n=56) | 46.9% (n=64) | 49.1% (n=55) | 48.5% (n=68) | 45.7% (n=70) | 39.3% (n=56) | 40.4% (n=57) | **45.8% (n=496)** |
| `majority_top5_train` | 54.8% (n=186) | 52.7% (n=169) | 53.2% (n=169) | 44.2% (n=217) | 50.3% (n=171) | 50.2% (n=213) | 53.9% (n=215) | 53.6% (n=207) | **51.5% (n=1,547)** |
| `vol_z_confirm` | 54.9% (n=91) | 50.5% (n=99) | 58.6% (n=99) | 44.3% (n=79) | 52.2% (n=90) | 49.4% (n=83) | 50.0% (n=80) | 56.2% (n=73) | **52.2% (n=694)** |

The Bollinger fade is the only signal that is ≥50% on every coin at both horizons in test, and >52% on every coin at 15m. The composite is a coin-by-coin mess (15m: BTC 52.0% but ETH 46.5%, HYPE 47.2%), which is what noise around 49–50% looks like. Per-coin cells are descriptive only — with 640 of them, the best-looking ones are selection effects.

## The engine composite, specifically

| Threshold | 15m TEST | 15m TRAIN | 1h TEST | 1h TRAIN |
|---|---:|---:|---:|---:|
| \|s\| ≥ 0.10 | 49.4% (n=17,508) | 48.6% | 49.1% (n=4,316) | 48.9% |
| \|s\| ≥ 0.22 | 49.1% (n=14,714) | 48.4% | 48.9% (n=3,848) | 48.9% |
| \|s\| ≥ 0.35 | 48.5% (n=11,688) | 48.1% | 48.8% (n=3,313) | 48.6% |
| Equal-weight variant, \|s\| ≥ 0.22 | 49.2% | 48.3% | 48.7% | 48.9% |
| Trend+MACD only, \|s\| ≥ 0.22 | 49.0% | 48.7% | 49.0% | 48.4% |

Raising the threshold made it *worse*, not better, at both horizons — the opposite of what a call threshold is for. The score-bucket table shows why: the relationship between score and next-candle direction is not monotone; at the extremes it inverts (exhaustion).

15m composite buckets (TEST):

| Composite score band | TEST n | Next candle up |
|---|---:|---:|
| [-1.01,-0.35) | 6,227 | 50.4% |
| [-0.35,-0.22) | 1,521 | 47.7% |
| [-0.22,-0.10) | 1,382 | 47.2% |
| [-0.10,+0.10) | 2,669 | 47.9% |
| [+0.10,+0.22) | 1,412 | 49.4% |
| [+0.22,+0.35) | 1,505 | 49.8% |
| [+0.35,+1.01) | 5,461 | 47.4% |

1h composite buckets (TEST):

| Composite score band | TEST n | Next candle up |
|---|---:|---:|
| [-1.01,-0.35) | 1,719 | 51.4% |
| [-0.35,-0.22) | 274 | 51.8% |
| [-0.22,-0.10) | 245 | 45.7% |
| [-0.10,+0.10) | 686 | 49.7% |
| [+0.10,+0.22) | 223 | 46.6% |
| [+0.22,+0.35) | 261 | 51.3% |
| [+0.35,+1.01) | 1,594 | 48.9% |

Read the 15m buckets: the most bearish scores (<−0.35) were followed by an up candle 50.4% of the time, and the most bullish (>+0.35) by an up candle only 47.4% of the time. A score that is supposed to mean "strongly down/up next" instead marks local exhaustion in this sample. Component signs tell the same story — every engine sub-score, taken alone, was 49–50.3% in 15m test (flow 50.3%, RSI 50.0%, MACD 49.5%, VWAP 49.4%, trend 49.4%, return 49.2%), and the two a-priori reweightings (equal weights; trend+MACD only) did no better. **No reweighting of these six momentum-signed components fixes a sign problem.**

## What worked, what didn't, and what's the same thing twice

- **Mean reversion at extremes — the one real pattern.** Bollinger-fade and RSI-fade were #1/#2 on train at both horizons and stayed on top in test. But note the mirrors: fading Donchian breakouts (the exact inverse of `donchian20_breakout`) would have scored 55.6% train / 54.0% test at 15m and 53.4% / 54.2% at 1h; fading Bollinger-%B momentum and RSI momentum likewise land in the 51–53% range. These are **not independent confirmations** — a close beyond the band, an RSI extreme, and a 20-candle breakout are largely the same event. There is one phenomenon here (short-horizon overextension reverts), measured several ways. The Donchian mirror is a post-hoc observation from this backtest, not a pre-registered signal; it belongs in a fresh test, not in a claim.
- **Momentum continuation — consistently wrong-signed at these horizons in this regime.** EMA state 49.3%/49.8%, price-vs-EMA9, MACD sign/slope/agreement, VWAP side and strong deviation, RSI 55/45 zone, CCI ±100, stochastic cross, agreement combos (`combo_ema_rsi`, `combo_ema_macdslope`, `combo_ema_vwap_taker`) — all ≤50% in test, nearly all <50% in train too. Agreement filters made momentum *worse*, not better: requiring EMA+MACD-slope agreement dropped 15m accuracy to 48.9%.
- **Taker-buy flow — no edge at these thresholds.** Last-candle and last-4 ratios at 0.55/0.45 were ~50.0% at 15m and below 50% at 1h; the stricter 0.60/0.40 last-4 was 50.7% at 15m but 45.9% at 1h. The engine's flow sub-score sign was the least-bad component at 15m (50.3%) and below 50% at 1h (48.9%). Nothing here earns flow more than its current small weight; arguably it earns less.
- **Volume-z confirmation — magnitude, not direction.** Accuracy 50.2%/52.2% is unremarkable (and train was 48.1%/50.4%), but mean signed return was the largest of any signal in test (+4.27 bps 15m, +16.25 bps 1h): when volume confirms, wins are bigger than losses. That matters for spot-style P&L, much less for a binary payout, and the train bps were far smaller (+0.85/+0.03), so don't bank on the test magnitude.
- **ATR regime filter — promising, tiny n.** Restricting the train-best mean-reversion signal to quiet tape (ATR% <0.8× its 200-candle mean) gave the highest test accuracies in the whole study (54.6% 15m, 57.8% 1h) but on n=326 and n=142 with CIs spanning 50%. The mirror is clearer: in *high*-ATR tape the same signal collapsed (48.6% 15m, 45.7% 1h; train 54.2%/50.0%). "Don't fade extremes in a volatility storm" is plausible and consistent; "only fade in quiet tape" needs more data.
- **ADX>25 trend filter — hurts the thing that works.** Applied to the train-best (mean-reversion) signal it lowered test accuracy at both horizons (52.8% 15m, 49.6% 1h), and EMA-state-with-ADX was 49.5%/49.4%. Strong-trend tape is exactly where fading extremes and following EMA both fail here.
- **Majority vote of train-top-5** — 50.6% (15m, n=9,140) and 51.5% (1h, n=1,547), train 49.8%/50.8%. Voting dilutes the two good signals with three ~49.5% ones. Ensembling weak momentum signals does not manufacture edge.

## Kalshi math: what accuracy actually has to beat

Direction accuracy vs 50% is **not** the bar. On Kalshi you buy at the ask and pay a taker fee of approximately `0.07 × P × (1−P)` per contract — 1.75¢ at P=50¢ (fees round up per order, which hurts very small orders most). Holding to settlement, breakeven accuracy = ask + fee:

| Situation (mid 50¢) | Ask | Fee | Total cost | Breakeven accuracy |
|---|---:|---:|---:|---:|
| 1¢ spread | 50.5¢ | 1.75¢ | 52.25¢ | **52.3%** |
| 2¢ spread | 51.0¢ | 1.75¢ | 52.75¢ | **52.8%** |
| 4¢ spread | 52.0¢ | 1.75¢ | 53.75¢ | **53.8%** |
| 6¢ spread | 53.0¢ | 1.75¢ | 54.74¢ | **54.7%** |
| 10¢ spread | 55.0¢ | 1.73¢ | 56.73¢ | **56.7%** |

And that table is the *kind* case, where the market mid is exactly 50¢. If the ask on the side you want is already 55¢ — because the move is partly priced in, or price is already well away from the window open — breakeven is 55 + 1.73 = **56.7%**; at a 60¢ ask it is **61.7%**. Accuracy measured against a coin flip overstates edge whenever the market already leans your way. Expected value per contract at a 51¢ ask: 50% accuracy → −2.75¢; 52% → −0.75¢; 53.5% → +0.75¢; 55% → +2.25¢; 54.7% (the Bollinger fade's pooled 15m test number, *if* it transferred perfectly) → about +1.9¢ — and at the bottom of its correlation-adjusted CI (~50.5%) → about −2.3¢. The whole game lives inside the error bars.

Two further translation losses between this backtest and a Kalshi ticket:

1. **Next-candle direction ≠ Kalshi 15m settlement.** Kalshi settles on a 60-second average of the BRTI index at the end of the window versus the window's opening reference — not on Binance's next close vs this close. BRTI is a multi-exchange USD index; Binance USDT pairs deviate from it (USDT basis, single-venue wiggles). A signal can be right about Binance's next close and wrong about settlement, especially when the move is small — and the mean-reversion wins above are, on average, *very* small (+0.41 bps).
2. **Entry timing within the window.** This backtest grades calls made exactly at a candle close — the favourable case, equivalent to entering at the window open with price ≈ reference and ask ≈ 50¢. The live engine scans whenever it runs; mid-window, price has already moved away from the open, the ask already reflects that, and "next 15m direction from now" is a different question from "settles above the open". Accuracy will degrade, and breakeven rises, the later in the window the entry is.

Conclusion on tradability: even taking the best signal at face value, its pooled accuracy (54.7% 15m) clears breakeven only in the tight-spread, enter-at-the-open, accuracy-transfers-perfectly case, and its uncertainty interval straddles breakeven everywhere else. **Nothing in this backtest clears the DESIGN.md bar (≥55% and positive P&L after fees/spread) with evidence to spare.** That bar should stay.

## Recommendation for the engine's fundamentals weights

**Keep the current weights (trend 30 / MACD 20 / RSI 15 / VWAP 15 / return 10 / flow 10) for now — not because they tested well (they didn't), but because this backtest does not justify any specific retune.** Every component tested at 49–50.3%, the two pre-registered reweightings did no better, and fitting new weights to a single 90-day bear regime is exactly the overfitting the kill criterion exists to prevent. Specifically, the evidence does **not** support: raising the trend/MACD weights, raising the call threshold to be "more selective" (accuracy fell as threshold rose), or adding agreement filters.

What the evidence *does* support is registering **one** candidate variant, generated by this backtest and therefore requiring fresh data to validate:

> **Candidate v2 (hypothesis, not a finding):** add a mean-reversion-extreme sub-score and treat extreme composite readings as exhaustion rather than strength. E.g. `meanrev = +1` if (%B < 0 or RSI ≤ 30) and not (%B > 1 or RSI ≥ 70); `−1` vice versa; `0` otherwise (including conflicts). `fundamentals_v2 = 0.55 × current_composite + 0.45 × meanrev`, with a hard gate: no momentum-direction call when the meanrev signal is actively against it, and no call at all in high-ATR tape (ATR% > 1.2× its 200-candle mean). The 0.55/0.45 split is a round-number prior, not fitted.

Validation path before v2 (or any weight change) touches the live score, in order:

1. **Longer, multi-regime backtest** — same code, `--days 730` (fetch is polite/paginated; expect a longer first download, then cached). Walk-forward in several folds, not one split. If the Bollinger/RSI fade survives bull and sideways regimes at ≥52–53% pooled, it's a real component; if it's a bear-market artefact, we find out for $0.
2. **Paper-forward A/B** — log v1 and v2 scores side by side with the Kalshi ask at scan time and grade against actual settlement (60s BRTI average), not next-close direction. This is the only test that includes spread, fees, entry timing, and BRTI translation.
3. Only then, one pre-registered retune per the DESIGN.md kill criterion. If v2 also lands <53% after 200+ decided paper calls, the honest answer is the chart part has no edge and the project lives or dies on social/derivatives.

If the maintainer wants a change *before* that evidence exists, the smallest defensible one is defensive, not directional: **cap how much an extreme composite (|s| ≥ 0.35) can contribute** — in this sample those readings marked exhaustion at both horizons, so treating them as "strongest calls" is the one behaviour the data actively contradicts. Everything else waits for the longer backtest.

## Limitations

- **Single 90-day bear regime** (BTC -42%, NEAR -58% over the window; test period also mostly down). Results may not transfer to bull/sideways tape; trend-following in particular often looks worst exactly in choppy downtrends. This is the biggest limitation and the reason for the 2-year follow-up.
- **Correlated samples:** 75% cross-coin same-direction rate; pooled CIs/z-scores in the tables are optimistic by roughly 2.1×. Signal clustering in time (extremes persist for several candles) reduces effective n further. Per-coin n is the more honest scale: the Bollinger fade's 15m test is ~300 calls/coin.
- **Close-to-close, no execution model:** no spread/fees/slippage in accuracy; Binance spot closes, not BRTI; calls graded at candle close only.
- **Social and derivatives sub-scores are untested here** — no free historical social data exists to backtest honestly, and funding/OI history wasn't in scope. The composite tested is fundamentals-only.
- **Indicator definitions** are standard (Wilder RSI/ATR/ADX, MACD 12/26/9, Bollinger 20/2 population sd, stochastic %K14/%D SMA3, CCI 20, Donchian prior-20). Other conventions (e.g. SMA-seeded RSI, slow stochastic) would move numbers slightly, not change the story.
- Overlapping-candle autocorrelation was avoided by grading each horizon on its own grid; the remaining autocorrelation is the cross-coin/time-cluster kind above.

## Reproduce

```
cd ~/workspace/crypto-signal-algo
python3 backtest.py --offline          # cached data, ~16s, prints all tables
python3 backtest.py --refresh          # extend cache to today first (polite, paginated)
python3 backtest.py --days 730         # the multi-regime follow-up (first fetch is slow)
python3 backtest.py --offline --json /tmp/results.json   # full machine-readable results
```

Cache: `kline_cache/COIN_INTERVAL.json` (16 files, 7.4 MB total), fields `[open_time_ms, open, high, low, close, volume_base, quote_volume, taker_buy_quote_volume]`. Reruns with a covering cache never touch the network; `--offline` guarantees it.
