# Shadow-signal backtest — fade / v2 / exhaustion / vol-gate / VWAP / spillover / session / settlement calibration
*Run 2026-12-26. Read-only research, $0, no trades. Code: `shadow_backtest.py` (imports `backtest.py` for the exact engine composite; neither it, `signal_engine.py`, nor `app/` was modified). Data cached in `kline_cache/` under distinct `*_730d.json` / `BTC_1m_*d.json` names; the original 90d cache is untouched. Machine-readable: `shadow_results.json`.*

## Verdict, plainly

On **730 days** (test = last 30%, from 2026-05-21), 15m pooled across coins with data: the **fade sub-score alone scored 54.4%** (n=25,323, ts-cluster CI [53.4%, 55.3%]), **v2_graded (0.55·composite + 0.45·fade_graded, |v2|≥0.22) scored 47.5%** (n=50,373, cluster CI [46.9%, 48.2%]), against the **current composite's 47.6%** (n=104,269). Exhaustion-flip scored 51.9% (n=104,269) vs suppress-only 49.0% (n=25,480); VWAP-deviation fade (>0.3%) 51.5% (n=125,088). BTC spillover conditional accuracy (|BTC 15m move|>0.2%, alts next 15m) was 47.6% (n=32,406, lag-1 corr -0.0097).
Settlement-probability model (BTC, test windows): Brier 0.1997 at minute 5 and 0.1384 at minute 10, vs 0.2500 naive-50% and 0.3034/0.1966 distance-sign-only — calibration evidence only, **not** market edge (no Kalshi prices in this test).

Three findings stand out. **(1) The fade is real and regime-robust, not a 90d bear artefact:** TRAIN 54.6% (n=55,249) vs TEST 54.4%, 53.8%–55.3% in every one of 5 calendar folds, bull-30d and bear-30d both ≈54–55% in test, every coin 52–56% in test, and 52.9% at 1h test. **(2) v2 as specified fails** — blending 55% of a wrong-signed composite into the fade destroys it (see (a) for the arithmetic); the fade earns a place as a standalone/gating signal, not as a 45% blend ingredient. **(3) The volatility gate helps at 15m:** fade only in quiet tape (ATR% <0.8× mean) scored 56.5% TEST (n=5,102, cluster CI [54.7%, 58.4%]) and 55.5% TRAIN, the best cell in the study — but on ~3% call rate, and the 1h version did not replicate in test, so it is a shadow candidate, not a conclusion.

Kalshi context for every accuracy below: breakeven at a 50¢ mid is **52.3%** (1¢ spread) to **56.7%** (10¢ spread) after the ~1.75¢ taker fee, and higher whenever the ask already leans your way (55¢ ask ⇒ 56.7% breakeven; 60¢ ⇒ 61.7%). An accuracy whose cluster CI straddles that band has not cleared the bar, however good the point estimate looks. Nothing here justifies a live weight change on its own; the output is a shadow-logging candidate list (end).

## Data and methodology

- **Span requested:** 730 days, 2024-12-26 → 2026-12-26T11:30Z. **Calendar split:** train first 70%, test last 30% (test from 2026-05-21). Headline = TEST. Full-period numbers in JSON are marked NOT out-of-sample.
- **Sources per series** (extended fetch vs fallback) are in the coverage table notes / JSON `series_meta`. HYPE lists on Binance spot only from 2026-09-24, so it has no train period and contributes only to test; a pooled-excluding-HYPE sensitivity for key signals is reported below.
- **Thresholds fixed a priori** (see script docstring): fade = %B<0 or RSI≤30 (long) / %B>1 or RSI≥70 (short), conflicts = no call; graded = ±0.5 per extreme indicator; v2 = 0.55·composite + 0.45·fade, call |v2|≥0.22; exhaustion |composite|≥0.35; ATR gate 1.2×/0.8× 200-candle mean; VWAP fade 0.3%/0.5%; spillover |BTC|>0.2%; session blocks Asia/EU/US UTC. No parameter was fitted on this data. **Caveat:** the candidate *ideas* were generated from the 90d backtest, which sits inside this span's test period — the pre-2026-09 portion is the genuinely fresh evidence, which is why folds and train numbers matter as much as test here.
- **Grading:** call at close of candle t vs sign(close[t+1]−close[t]), own grid per horizon, ties excluded. Composite replicated exactly via `backtest.build_context` (window-reseeded engine math).
- **Correlation:** cross-coin same-direction rate in 15m test = 74.5% (50% = independent); design-effect approx ×4.43 on variance, i.e. naive CI widths ×~2.11. Tables therefore show naive **and** timestamp-cluster-robust CIs (clusters = timestamps). Cluster CIs still ignore adjacent-candle clustering of extreme signals, so treat even them as slightly optimistic.
- **Multiple comparisons (explicit):** 17 signals × 2 horizons = 34 pooled primary tests, plus 5 folds × 5 key signals, regime/session/per-coin cells (hundreds), 3 spillover thresholds, and 2 settlement minutes. At a 5% false-positive rate, ~2 of the 34 pooled tests would look 'significant' by chance if independent (they are not — fade/BB/RSI/VWAP-fade/exhaustion are largely one overextension phenomenon). Consistency across train/test, folds, regimes, horizons and coins is the evidence; any single cell is not.

### Coverage (15m; 1h in JSON)

| Coin | Candles | Gaps | First (UTC) | Last open (UTC) | Evaluable | Train | Test | Price Δ over span |
|---|---:|---:|---|---|---:|---:|---:|---:|
| BTC | 70,080 | 0 | 2024-12-26T11:30Z | 2026-12-26T11:15Z | 69,984 | 48,961 | 21,023 | -48.5% |
| ETH | 70,080 | 0 | 2024-12-26T11:30Z | 2026-12-26T11:15Z | 69,984 | 48,961 | 21,023 | -53.4% |
| SOL | 70,080 | 0 | 2024-12-26T11:30Z | 2026-12-26T11:15Z | 69,984 | 48,961 | 21,023 | -68.5% |
| HYPE | 8,930 | 0 | 2026-09-24T11:00Z | 2026-12-26T11:15Z | 8,834 | 0 | 8,834 | -24.3% |
| XRP | 70,080 | 0 | 2024-12-26T11:30Z | 2026-12-26T11:15Z | 69,984 | 48,961 | 21,023 | -63.3% |
| NEAR | 70,080 | 0 | 2024-12-26T11:30Z | 2026-12-26T11:15Z | 69,984 | 48,961 | 21,023 | -56.6% |
| BNB | 70,080 | 0 | 2024-12-26T11:30Z | 2026-12-26T11:15Z | 69,984 | 48,961 | 21,023 | -33.2% |
| ZEC | 70,080 | 0 | 2024-12-26T11:30Z | 2026-12-26T11:15Z | 69,984 | 48,961 | 21,023 | +1027.8% |

Fallback/missing series: none — extended history fetched/cached for every series (HYPE short history is a listing fact, not a fetch failure).
Baselines 15m: train up-rate 50.0%, test up-rate 49.3% (up 75,820, down 78,020, ties 2,155); always-up (train majority) on test = 49.3%. 1h test up-rate 49.5%.

## Main results — 15m (pooled, sorted by TEST accuracy)

| Signal | TEST acc | 95% CI (naive) | 95% CI (ts-cluster) | TEST n | Mean signed bps | TRAIN acc | TRAIN n |
|---|---:|---|---|---:|---:|---:|---:|
| `fade_atr_low_08` | **56.5%** | [55.2%, 57.9%] | [54.7%, 58.4%] | 5,102 | +0.73 | 55.5% | 11,881 |
| `fade_atr_gate_12` | **54.8%** | [54.0%, 55.5%] | [53.7%, 55.9%] | 16,655 | +0.16 | 55.5% | 36,488 |
| `bb_fade` | **54.7%** | [54.0%, 55.4%] | [53.6%, 55.8%] | 18,499 | -0.32 | 55.5% | 40,645 |
| `fade_binary` | **54.4%** | [53.8%, 55.0%] | [53.4%, 55.3%] | 25,323 | -0.01 | 54.6% | 55,249 |
| `fade_ratio_known` | **54.4%** | [53.8%, 55.0%] | [53.4%, 55.3%] | 25,313 | -0.01 | 54.6% | 55,135 |
| `rsi_fade` | **54.2%** | [53.3%, 55.0%] | [52.9%, 55.5%] | 13,180 | -0.03 | 53.4% | 27,833 |
| `fade_atr_high` | **53.6%** | [52.5%, 54.6%] | [51.9%, 55.2%] | 8,658 | -0.35 | 52.8% | 18,647 |
| `exhaustion_extreme_flip_only` | **52.8%** | [52.5%, 53.2%] | [52.2%, 53.4%] | 78,789 | -0.14 | 52.8% | 175,797 |
| `exhaustion_flip` | **51.9%** | [51.6%, 52.2%] | [51.5%, 52.3%] | 104,269 | -0.04 | 51.9% | 230,538 |
| `vwap_fade_05` | **51.6%** | [51.3%, 51.9%] | [51.1%, 52.1%] | 107,426 | -0.33 | 51.2% | 244,520 |
| `vwap_fade_03` | **51.5%** | [51.2%, 51.8%] | [51.0%, 52.0%] | 125,088 | -0.26 | 51.2% | 279,456 |
| `exhaustion_suppress` | **49.0%** | [48.4%, 49.6%] | [48.3%, 49.7%] | 25,480 | +0.26 | 48.8% | 54,741 |
| `v2_graded_010` | **48.2%** | [47.9%, 48.5%] | [47.7%, 48.7%] | 98,530 | +0.12 | 48.1% | 218,821 |
| `v2_binary_022` | **48.1%** | [47.6%, 48.5%] | [47.4%, 48.7%] | 50,673 | +0.23 | 48.2% | 113,836 |
| `composite_022` | **47.6%** | [47.3%, 47.9%] | [47.1%, 48.1%] | 104,269 | +0.17 | 47.6% | 230,538 |
| `v2_graded_022` | **47.5%** | [47.1%, 47.9%] | [46.9%, 48.2%] | 50,373 | +0.16 | 47.6% | 114,478 |
| `v2_graded_gated` | **47.0%** | [46.5%, 47.5%] | [46.3%, 47.8%] | 34,021 | +0.02 | 47.5% | 77,478 |

Signal definitions: `composite_022` = Baseline: engine composite |s|>=0.22; `bb_fade` = Reference: %B>1 short, %B<0 long; `rsi_fade` = Reference: RSI>=70 short, RSI<=30 long; `fade_binary` = (a) Fade sub-score alone: +1 low-extreme-only, -1 high-extreme-only; `v2_binary_022` = (a) v2 = 0.55*composite + 0.45*fade_binary, call |v2|>=0.22; `v2_graded_022` = (a) v2 = 0.55*composite + 0.45*fade_graded, call |v2|>=0.22; `v2_graded_010` = (a) v2_graded at looser |v2|>=0.10 (sensitivity); `v2_graded_gated` = (a) v2_graded_022, suppressed if ATR%>1.2x mean or fade opposes call; `exhaustion_suppress` = (b) Composite 0.22<=|s|<0.35 only (extreme suppressed); `exhaustion_flip` = (b) Composite |s|>=0.22, flipped when |s|>=0.35; `exhaustion_extreme_flip_only` = (b) Diagnostic: flip only, |composite|>=0.35; `fade_ratio_known` = (c) Comparator: fade where ATR ratio known; `fade_atr_gate_12` = (c) Fade, no call when ATR% > 1.2x 200-candle mean; `fade_atr_low_08` = (c) Fade only when ATR% < 0.8x 200-candle mean; `fade_atr_high` = (c) Contrast: fade only when ATR% > 1.2x mean; `vwap_fade_03` = (d) VWAP-deviation fade |dev|>0.3%; `vwap_fade_05` = (d) VWAP-deviation fade |dev|>0.5%.

Pooled **excluding HYPE** (7 full-history coins), TEST, key signals: `composite_022` 47.5% (n=98,112, cluster CI [47.0%, 48.1%]); `fade_binary` 54.5% (n=23,910, cluster CI [53.5%, 55.5%]); `v2_graded_022` 47.4% (n=46,985, cluster CI [46.7%, 48.1%]); `exhaustion_flip` 51.9% (n=98,112, cluster CI [51.5%, 52.4%]); `vwap_fade_03` 51.5% (n=117,516, cluster CI [51.0%, 52.0%]).

## Main results — 1h (pooled, sorted by TEST accuracy)

| Signal | TEST acc | 95% CI (naive) | 95% CI (ts-cluster) | TEST n | Mean signed bps | TRAIN acc | TRAIN n |
|---|---:|---|---|---:|---:|---:|---:|
| `fade_atr_gate_12` | **53.6%** | [52.2%, 55.0%] | [51.5%, 55.7%] | 4,691 | -0.12 | 53.7% | 10,479 |
| `rsi_fade` | **53.3%** | [51.7%, 54.9%] | [50.8%, 55.7%] | 3,744 | -0.35 | 53.3% | 8,439 |
| `bb_fade` | **53.0%** | [51.6%, 54.4%] | [50.8%, 55.2%] | 4,735 | -1.17 | 53.3% | 10,696 |
| `fade_binary` | **52.9%** | [51.7%, 54.1%] | [51.0%, 54.8%] | 6,749 | -1.12 | 53.3% | 15,175 |
| `fade_ratio_known` | **52.9%** | [51.7%, 54.1%] | [51.0%, 54.7%] | 6,725 | -1.22 | 53.4% | 14,959 |
| `exhaustion_extreme_flip_only` | **51.9%** | [51.2%, 52.5%] | [50.8%, 52.9%] | 24,591 | -1.23 | 52.2% | 54,424 |
| `vwap_fade_05` | **51.4%** | [50.8%, 52.0%] | [50.4%, 52.4%] | 30,270 | -0.79 | 51.5% | 68,320 |
| `exhaustion_flip` | **51.4%** | [50.8%, 51.9%] | [50.5%, 52.2%] | 29,383 | -0.94 | 51.8% | 64,496 |
| `vwap_fade_03` | **51.3%** | [50.7%, 51.8%] | [50.3%, 52.2%] | 33,575 | -0.66 | 51.4% | 74,748 |
| `fade_atr_high` | **51.2%** | [49.0%, 53.3%] | [47.7%, 54.6%] | 2,034 | -3.76 | 52.8% | 4,480 |
| `fade_atr_low_08` | **51.0%** | [48.1%, 53.9%] | [46.9%, 55.1%] | 1,127 | -1.66 | 54.2% | 2,810 |
| `exhaustion_suppress` | **48.9%** | [47.4%, 50.3%] | [47.2%, 50.5%] | 4,792 | +0.54 | 49.8% | 10,072 |
| `v2_graded_010` | **48.7%** | [48.1%, 49.2%] | [47.7%, 49.6%] | 27,578 | +1.03 | 48.3% | 60,075 |
| `v2_binary_022` | **48.4%** | [47.6%, 49.1%] | [47.2%, 49.5%] | 16,707 | +1.29 | 48.2% | 36,924 |
| `composite_022` | **48.2%** | [47.7%, 48.8%] | [47.3%, 49.2%] | 29,383 | +1.11 | 48.1% | 64,496 |
| `v2_graded_022` | **48.2%** | [47.4%, 48.9%] | [47.0%, 49.3%] | 17,719 | +1.43 | 47.9% | 39,463 |
| `v2_graded_gated` | **48.2%** | [47.3%, 49.0%] | [46.9%, 49.5%] | 13,577 | +1.38 | 48.0% | 28,776 |

## (a) Mean-reversion fade sub-score and v2

- `fade_binary`: TEST **54.4%** (n=25,323, cluster CI [53.4%, 55.3%], -0.01 bps), TRAIN 54.6% (n=55,249).
- `v2_binary_022`: TEST **48.1%** (n=50,673, cluster CI [47.4%, 48.7%], +0.23 bps), TRAIN 48.2% (n=113,836).
- `v2_graded_022`: TEST **47.5%** (n=50,373, cluster CI [46.9%, 48.2%], +0.16 bps), TRAIN 47.6% (n=114,478).
- `v2_graded_010`: TEST **48.2%** (n=98,530, cluster CI [47.7%, 48.7%], +0.12 bps), TRAIN 48.1% (n=218,821).
- `v2_graded_gated`: TEST **47.0%** (n=34,021, cluster CI [46.3%, 47.8%], +0.02 bps), TRAIN 47.5% (n=77,478).
- `bb_fade`: TEST **54.7%** (n=18,499, cluster CI [53.6%, 55.8%], -0.32 bps), TRAIN 55.5% (n=40,645).
- `rsi_fade`: TEST **54.2%** (n=13,180, cluster CI [52.9%, 55.5%], -0.03 bps), TRAIN 53.4% (n=27,833).
- `composite_022`: TEST **47.6%** (n=104,269, cluster CI [47.1%, 48.1%], +0.17 bps), TRAIN 47.6% (n=230,538).

**Why v2 fails (arithmetic, not mystery):** fade is 0 on most candles, where v2 = 0.55·composite, so |v2|≥0.22 fires exactly on |composite|≥0.40 — the extreme momentum readings that are wrong-signed (unflipped extreme accuracy = 100% − exhaustion-extreme-flip ≈ 47%). The blend therefore spends most of its calls on the worst subset of the composite, and when fade *is* active the 55% composite weight often outvotes it. Gating v2 (ATR/fade-opposition) did not rescue it. **The 0.55/0.45 blend is rejected as specified.** Any successor (e.g. fade-only calls with composite as a veto, or fade-weighted ≫ composite) is a *new* hypothesis generated by this backtest and needs fresh paper-forward validation, not a claim here.

Note: sign(fade_graded) makes exactly the same calls as fade_binary (conflicts cancel to 0 either way); grading only changes v2's magnitude, which is why v2_binary vs v2_graded is the real comparison. Mean signed bps near zero alongside >50% accuracy = small wins, larger losses — fine for a fixed-payout binary *if* accuracy transfers to settlement, irrelevant-to-bad for spot P&L.

## (b) Exhaustion cap (|composite| ≥ 0.35)

- `composite_022`: TEST **47.6%** (n=104,269, cluster CI [47.1%, 48.1%], +0.17 bps), TRAIN 47.6% (n=230,538).
- `exhaustion_suppress`: TEST **49.0%** (n=25,480, cluster CI [48.3%, 49.7%], +0.26 bps), TRAIN 48.8% (n=54,741).
- `exhaustion_flip`: TEST **51.9%** (n=104,269, cluster CI [51.5%, 52.3%], -0.04 bps), TRAIN 51.9% (n=230,538).
- `exhaustion_extreme_flip_only`: TEST **52.8%** (n=78,789, cluster CI [52.2%, 53.4%], -0.14 bps), TRAIN 52.8% (n=175,797).

Suppress-only is not enough: the surviving 0.22–0.35 band is still below 50% in train and test, so there is no 'good' composite band to retreat to. Flipping extremes is consistently right-signed (extreme-flip ≈52.8% in both train and test at 15m), but the combined exhaustion-flip call set lands ≈51.9% — below Kalshi breakeven — because it still carries the mediocre band at a 67% call rate. Exhaustion is a reason to *distrust* extreme composite readings (and to shadow-log the flip), not a standalone tradable signal at this threshold.

Suppress-only asks whether the 0.22–0.35 band alone is any good; flip asks whether extremes are actively wrong-signed; the extreme-only row is the pure diagnostic (its accuracy + the unflipped extreme accuracy = 100%).

## (c) Volatility gate on fade (ATR% vs 200-candle mean)

- `fade_binary`: TEST **54.4%** (n=25,323, cluster CI [53.4%, 55.3%], -0.01 bps), TRAIN 54.6% (n=55,249).
- `fade_ratio_known`: TEST **54.4%** (n=25,313, cluster CI [53.4%, 55.3%], -0.01 bps), TRAIN 54.6% (n=55,135).
- `fade_atr_gate_12`: TEST **54.8%** (n=16,655, cluster CI [53.7%, 55.9%], +0.16 bps), TRAIN 55.5% (n=36,488).
- `fade_atr_low_08`: TEST **56.5%** (n=5,102, cluster CI [54.7%, 58.4%], +0.73 bps), TRAIN 55.5% (n=11,881).
- `fade_atr_high`: TEST **53.6%** (n=8,658, cluster CI [51.9%, 55.2%], -0.35 bps), TRAIN 52.8% (n=18,647).

The gradient is monotone and train+test consistent at 15m (low-ATR > gated > ungated > high-ATR in both periods), which is what a real vol-regime effect should look like; 'don't fade extremes in a vol storm' is supported, 'only fade in quiet tape' is the stronger, smaller-n claim. Caveat: at 1h the low-ATR cell fell to ~51% in test (train ~54%, n≈1.1k), so the quiet-tape boost is a 15m finding until paper-forward data says otherwise.

`fade_ratio_known` is the fair comparator (gated variants cannot call before the 200-candle ATR mean exists). The decision-relevant contrast is gate/low vs high-ATR subset, in train *and* test, not either alone.

## (d) VWAP-deviation reversion

- `vwap_fade_03` 15m: TEST **51.5%** (n=125,088, cluster CI [51.0%, 52.0%], -0.26 bps), TRAIN 51.2% (n=279,456).
- `vwap_fade_05` 15m: TEST **51.6%** (n=107,426, cluster CI [51.1%, 52.1%], -0.33 bps), TRAIN 51.2% (n=244,520).

Right-signed and train+test consistent, but ≈51.5% at an ~80% call rate is below every Kalshi breakeven in the table — VWAP-deviation fade alone is not tradable; at most it is a weak confirming input.

VWAP here is the engine's rolling window (96×15m), not session VWAP. Deviation-fade overlaps heavily with Bollinger-fade (both = price far from a rolling mean); do not count them as independent confirmations.

## (e) BTC spillover (alts, 15m lag-1)

- TRAIN: lag-1 corr(BTC ret t, alt ret t+1) = **-0.0052** (n=294,330, naive SE 0.0018, understated — alts pooled at same timestamps); sign(BTC) accuracy unconditional 48.4% (n=289,636), |BTC|>0.2% **46.9%** (n=72,988, cluster CI [46.2%, 47.6%], -0.46 bps), |BTC|>0.5% 45.6% (n=13,212).
- TEST: lag-1 corr(BTC ret t, alt ret t+1) = **-0.0097** (n=135,067, naive SE 0.0027, understated — alts pooled at same timestamps); sign(BTC) accuracy unconditional 48.8% (n=132,797), |BTC|>0.2% **47.6%** (n=32,406, cluster CI [46.5%, 48.6%], +0.28 bps), |BTC|>0.5% 46.8% (n=6,822).
- FULL: lag-1 corr(BTC ret t, alt ret t+1) = **-0.0066** (n=429,397, naive SE 0.0015, understated — alts pooled at same timestamps); sign(BTC) accuracy unconditional 48.6% (n=422,433), |BTC|>0.2% **47.1%** (n=105,394, cluster CI [46.5%, 47.7%], -0.23 bps), |BTC|>0.5% 46.0% (n=20,034).
- Contemporaneous corr(BTC ret t, alt ret t) in test = 0.6347 (n=135,073) — the lag-1 number should be judged against this: alts move *with* BTC in the same candle; the question is whether anything is left over for the next one.
- Per-alt TEST: ETH corr 0.0018, |BTC|>0.2% acc 46.2% (n=5,036); SOL corr -0.0092, |BTC|>0.2% acc 47.3% (n=4,961); HYPE corr -0.0326, |BTC|>0.2% acc 48.6% (n=2,502); XRP corr 0.0111, |BTC|>0.2% acc 48.7% (n=4,984); NEAR corr -0.0124, |BTC|>0.2% acc 47.4% (n=4,887); BNB corr -0.0068, |BTC|>0.2% acc 47.3% (n=5,006); ZEC corr -0.0192, |BTC|>0.2% acc 48.0% (n=5,030).
Interpretation: there is **no positive BTC→alt spillover to harvest** at 15m lag-1 — correlation is slightly *negative* and sign(BTC) accuracy is below 50% in train and test, worse for bigger BTC moves. The mirror (fade the BTC move in alts, ≈52–53% conditional) is the same overextension-reversion phenomenon as the fade signal, measured cross-asset; it is a post-hoc mirror here, not an independent signal, and would need pre-registration + fresh data before earning weight.

## (f) Session / time-of-day (15m, descriptive)

| Block | TEST up-rate | TEST fade acc (n) | TEST composite acc (n) | Full fade acc (n) |
|---|---:|---|---|---|
| Asia 00-08 UTC | 48.6% | 54.1% (7,923) | 47.7% (34,336) | 54.4% (25,075) |
| EU 08-16 UTC | 49.8% | 54.3% (10,121) | 48.0% (35,615) | 54.9% (31,069) |
| US 16-24 UTC | 49.4% | 54.8% (7,279) | 47.1% (34,318) | 54.2% (24,428) |

No session effect worth acting on: fade accuracy varies by <1pt across blocks in test and full period, composite is <50% everywhere. 
Descriptive only: 3 blocks × several stats on top of everything above is a multiple-comparisons minefield, blocks are crude UTC approximations of Asia/EU/US activity (DST ignored), and session effects in crypto are notoriously regime-dependent. A block difference needs to be large, train+test consistent, and pre-registered before it earns a gate.

## Walk-forward folds (15m, 5 equal calendar folds, thresholds fixed)

| Signal | Fold 1 (2024-12-26→2025-05-21) | Fold 2 (2025-05-21→2025-10-14) | Fold 3 (2025-10-14→2026-03-09) | Fold 4 (2026-03-09→2026-08-02) | Fold 5 (2026-08-02→2026-12-26) |
|---|---:|---:|---:|---:|---:|
| `composite_022` | 48.0% (n=67,124) | 48.0% (n=65,586) | 47.1% (n=66,054) | 46.7% (n=64,343) | 48.0% (n=71,700) |
| `fade_binary` | 54.2% (n=15,630) | 53.8% (n=15,977) | 55.1% (n=15,908) | 55.3% (n=15,493) | 54.3% (n=17,564) |
| `v2_graded_022` | 48.0% (n=34,992) | 48.1% (n=31,842) | 47.1% (n=33,186) | 46.4% (n=30,136) | 48.1% (n=34,695) |
| `exhaustion_flip` | 51.7% (n=67,124) | 51.4% (n=65,586) | 52.2% (n=66,054) | 52.5% (n=64,343) | 51.6% (n=71,700) |
| `vwap_fade_03` | 50.9% (n=81,998) | 50.9% (n=79,184) | 51.4% (n=80,624) | 51.8% (n=76,859) | 51.3% (n=85,879) |

HYPE appears only in fold 5. A candidate that only works in the last fold is a regime artefact until proven otherwise; one that is ≥52% in most folds is a real component candidate.

## Regime split by BTC trailing-30d return sign (15m)

| Signal | Bull30 TEST | Bear30 TEST | Bull30 full* | Bear30 full* |
|---|---|---|---|---|
| `composite_022` | 47.0% (n=43,583) | 48.0% (n=60,686) | 47.5% (n=153,323) | 47.6% (n=167,940) |
| `fade_binary` | 54.6% (n=10,943) | 54.2% (n=14,380) | 54.8% (n=37,064) | 54.2% (n=40,354) |
| `v2_graded_022` | 46.8% (n=19,760) | 48.0% (n=30,613) | 47.6% (n=73,213) | 47.5% (n=84,589) |
| `exhaustion_flip` | 52.1% (n=43,583) | 51.7% (n=60,686) | 51.9% (n=153,323) | 51.8% (n=167,940) |
| `vwap_fade_03` | 52.0% (n=52,439) | 51.1% (n=72,649) | 51.4% (n=183,786) | 51.2% (n=204,406) |

\* Full = train+test, descriptive. Regime is known at signal time (trailing 30d), so this split itself introduces no lookahead.

## Per-coin TEST accuracy, key signals (15m)

| Signal | BTC | ETH | SOL | HYPE | XRP | NEAR | BNB | ZEC | Pooled |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `composite_022` | 48.0% (13,154) | 46.0% (13,627) | 47.4% (14,036) | 48.9% (6,157) | 47.5% (13,804) | 48.1% (14,628) | 48.0% (13,567) | 47.7% (15,296) | **47.6%** |
| `fade_binary` | 53.4% (3,476) | 55.6% (3,514) | 54.9% (3,340) | 52.4% (1,413) | 54.1% (3,300) | 53.3% (3,312) | 54.5% (3,538) | 55.5% (3,430) | **54.4%** |
| `v2_graded_022` | 47.5% (5,240) | 46.3% (5,807) | 47.8% (6,756) | 49.0% (3,388) | 47.8% (6,482) | 47.4% (8,496) | 47.9% (5,454) | 47.1% (8,750) | **47.5%** |
| `exhaustion_flip` | 51.1% (13,154) | 52.3% (13,627) | 52.1% (14,036) | 51.3% (6,157) | 51.1% (13,804) | 52.1% (14,628) | 51.8% (13,567) | 52.9% (15,296) | **51.9%** |
| `vwap_fade_03` | 51.2% (15,211) | 52.6% (16,078) | 51.5% (16,848) | 51.7% (7,572) | 51.1% (16,607) | 51.3% (18,242) | 51.5% (15,480) | 51.2% (19,050) | **51.5%** |

Per-coin cells are descriptive (selection effects across 8 coins × signals).

## (g) Settlement-probability calibration (BTC, Kalshi-style 15m windows)

Real BTC 1m klines, 17,259 complete 15m windows (2026-06-29 → 2026-12-26T11:00Z, 19 skipped incomplete/vol-warmup). Reference = window open (first 1m open); outcome = final 1m close above/below reference (**proxy**: Kalshi settles on a 60s BRTI average, not Binance spot close — labelled approximation). At minutes 5/10, price = close of that minute's 1m candle; P = Φ(log(price/ref)/(σ₁ₘ·√minutes_left)), σ₁ₘ = stdev(trailing 96 completed 15m log returns)/√15. No fitted parameters. **Calibration ≠ edge:** if Kalshi's ask already equals this P, expected profit is negative after spread/fees. This only tests whether the model probability means what it says.

| Entry | Sample | n | Base up | Brier model | Brier naive 50% | Brier base-rate | Brier sign-only | Logloss model | Sign acc | ECE |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| minute 5 | full | 17,259 | 49.2% | **0.1959** | 0.25 | 0.2499 | 0.2952 | 0.5788 | 70.5% | 0.0348 |
| minute 5 | test | 5,178 | 47.9% | **0.1997** | 0.25 | 0.2496 | 0.3034 | 0.5865 | 69.7% | 0.0327 |
| minute 10 | full | 17,259 | 49.2% | **0.1374** | 0.25 | 0.2499 | 0.1902 | 0.4334 | 81.0% | 0.0411 |
| minute 10 | test | 5,178 | 47.9% | **0.1384** | 0.25 | 0.2496 | 0.1966 | 0.4349 | 80.3% | 0.0337 |

Reliability buckets, minute 5, TEST (mean predicted P vs observed up-rate):

| Bucket | n | Mean P | Observed |
|---|---:|---:|---:|
| [0.0,0.1) | 230 | 4.5% | 9.1% |
| [0.1,0.2) | 280 | 15.5% | 15.7% |
| [0.2,0.3) | 503 | 25.6% | 20.1% |
| [0.3,0.4) | 687 | 35.1% | 30.7% |
| [0.4,0.5) | 921 | 45.0% | 40.3% |
| [0.5,0.6) | 857 | 54.8% | 54.6% |
| [0.6,0.7) | 718 | 64.8% | 68.2% |
| [0.7,0.8) | 479 | 74.7% | 74.1% |
| [0.8,0.9) | 293 | 84.4% | 79.5% |
| [0.9,1.0) | 210 | 95.8% | 90.0% |

Reliability buckets, minute 10, TEST (mean predicted P vs observed up-rate):

| Bucket | n | Mean P | Observed |
|---|---:|---:|---:|
| [0.0,0.1) | 761 | 3.4% | 3.8% |
| [0.1,0.2) | 459 | 15.0% | 12.4% |
| [0.2,0.3) | 473 | 25.1% | 15.2% |
| [0.3,0.4) | 490 | 35.0% | 25.9% |
| [0.4,0.5) | 472 | 44.9% | 43.4% |
| [0.5,0.6) | 490 | 54.8% | 55.5% |
| [0.6,0.7) | 462 | 64.7% | 66.2% |
| [0.7,0.8) | 451 | 75.0% | 81.2% |
| [0.8,0.9) | 426 | 85.1% | 89.7% |
| [0.9,1.0) | 694 | 96.7% | 96.1% |

Reading the buckets: calibration is good but not perfect — ECE ≈3.3pts in test at both minutes. Two systematic wobbles: (i) minute-5 tails are overconfident (mean P 95.8% → observed 90.0%; 4.5% → 9.1%), i.e. trailing-24h vol understates 10-min-ahead dispersion after big early moves; minute-10 tails are much better. (ii) Below-50% buckets observe *lower* up-rates than predicted at both minutes (e.g. minute 10, P∈[0.2,0.3): mean 25.1% vs observed 15.2%) while above-50% buckets track well — consistent with the sample's downward drift (test base up-rate 47.9%) that a zero-drift model cannot know about, not necessarily a structural asymmetry. A drift/vol recalibration fitted on these windows would be in-sample; it must be validated forward.

Reading: Brier below 0.25 and below sign-only, with buckets tracking the diagonal, = the distance/vol model carries real probabilistic information mid-window. Systematic bucket deviations (e.g. observed closer to 50% than predicted in the tails = vol underestimated / mean reversion; observed more extreme = momentum) would tell us how to recalibrate — but any recalibration fitted here must be re-validated on fresh windows, and profitability still depends entirely on the ask vs this P at entry time.

## What this does and does not establish

- Direction accuracy vs 50% is not the bar; Kalshi breakeven is 52.3–56.7% at a 50¢ mid and rises with the ask. Compare cluster CIs, not point estimates, against that band.
- Next-candle Binance direction ≠ Kalshi settlement (BRTI 60s average, USDT basis, entry timing inside the window). The settlement simulation closes part of that gap for BTC calibration, but with a Binance-spot proxy and no market prices.
- Social/derivatives sub-scores remain untested (no free historical data). This is the chart/fundamentals part only.
- Candidate generation used the 90d sample inside this test period; folds 1–4 / train are the fresh-evidence check. Paper-forward shadow logging against real Kalshi asks + settlement is still the decisive test.

## Recommended shadow-logging set (no live change)

Log side-by-side with v1 at every scan, grade against Kalshi ask at scan time and actual settlement: (1) `fade_binary`/`fade_graded` standalone call, (2) fade + ATR gate (≤1.2×) and fade + low-ATR (<0.8×) variants, (3) exhaustion flag |composite|≥0.35 with flip shadow call, (4) settlement-model P at scan time (minutes-into-window aware) vs Kalshi mid/ask — the P-vs-ask gap is the only place edge could live mid-window. `v2_graded` only as a negative control; the blend as specified is rejected. Pre-register the DESIGN.md bar (≥55% and positive after fees/spread over 200+ decided calls) per shadow variant before looking at paper results; kill variants that miss it rather than re-tuning thresholds.

## Reproduce

```
cd ~/workspace/crypto-signal-algo
python3 shadow_backtest.py --offline   # cached extended data, no network
python3 shadow_backtest.py --refresh   # re-fetch 730d + BTC 1m (polite, timeboxed)
```


## Deep-dive additions (2026-12-26, deep_backtest.py)
- Settlement vol: blend HAR/Parkinson Brier min5 test 0.1966 vs current 0.1991; min10 0.1359 vs 0.1372 (BTC 1m 180d). Naive NY-calendar scaling no gain.
- Fade conditioners 730d: CLV-aligned>0.6 56.2% train/56.5% test; quiet+CLV 58.7% test screened (upper bound); VR/autocorr/jump conditioners weaker/inconsistent.
- CLV grader first read +47.95c mean n=3 (tiny sample, not evidence).
