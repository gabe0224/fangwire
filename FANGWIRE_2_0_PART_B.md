# FANGWIRE 2.0 Part B — Regime Classifier + 4 Strategies + Selector + Cross-Asset

**Shadow only, zero scoring weight.** Nothing here touches the core score,
reliability, edge, or shadow consensus (`regime_selector` is NOT in
`shadow.CONSENSUS_MEMBERS`). Core/logging continuity preserved: one new
shadow signal appended in `shadow.compute_shadow`, compact fields in
`paper_log.jsonl`, graded by the existing grader (|value| ≥ 0.3) against
window direction. Promotion bar unchanged: ≥200 decided paper windows,
significantly >50% **and** beat-the-mid.

Files:
- `regime_strategies.py` — classifier, strategies, selector, cross-asset, `shadow_signal()`
- `regime_strategies_backtest.py` — 730d cached-candle backtest → `regime_strategies_results.json`, `regime_strategy_perf.json` (v1 preserved as `*_v1.json`)
- `test_regime_strategies.py` — synthetic regimes, exhaustion gate, selector SIT OUT, cross-asset lag, no-lookahead, shadow wiring. **ALL PASS**
- Wiring: `shadow.py` (`compute_shadow(..., eth_candles15, buzz_z, stale_sec)` optional kwargs; compact-log whitelist) and `signal_engine.py` (captures ETH 15m like BTC, passes buzz z + kline stale sec). All additive/back-compatible.

## Headline verdict (read this first)

Backtest: 497,082 windows, 8 coins (BTC/ETH/SOL/XRP/HYPE/NEAR/BNB/ZEC;
DOGE has no 730d cache, HYPE history shorter), Binance 15m, features from
completed candles ≤ i predicting candle i+1 (close ≥ open = up; 6,694 ties).

| voice | hit | n |
|---|---|---|
| **Selector (selected only, 47.7% of windows)** | **50.9%** | 237,148 |
| Selector first half / second half | 51.1% / 50.7% | 116,136 / 121,012 |
| Selector 2nd half, walk-forward hist table | 50.8% (vs 50.7% no-hist) | 119,945 |
| Mean reversion active (setup ≥ 0.5) | **53.7%** | 116,208 |
| Mean reversion strong (setup ≥ 0.65) | **54.3%** | 73,541 |
| Momentum continuation active | 47.8% | 143,316 |
| Breakout active (triggered) | 44.5% | 23,438 |

**The selector (50.9%) is worse than mean reversion alone (53.7%)** because
it still selects momentum continuation in 133k windows at 48.7%. Momentum
continuation and breakout continuation are *losing* directional hypotheses
at 15m next-candle horizon — consistent with prior evidence (momentum
49.1% 90d; fade is the strongest simple signal). This module's value is
(a) a transparent regime labeler, (b) an exhaustion-gated fade voice that
grades cleanly in paper, (c) logged cross-asset/no-trade fields. It is
**not** evidence for promoting a regime selector into scoring.

## 1. Regime classifier (`classify_regime`, `regime_at`)

11 regimes: `strong_bull, weak_bull, strong_bear, weak_bear, sideways,
vol_compression, vol_expansion, mean_reverting, momentum_driven,
liquidation_proxy, news_proxy`.

- Features (completed candles only): ATR% + ATR ratio vs 200-candle mean,
  realized-vol ratio (16 vs 96), Wilder ADX + DI diff, EMA9/21 separation
  and EMA21 slope in ATR units, price vs EMA21/50, lag-1 return
  autocorrelation (48), RSI14, relative volume + log-volume z (vs prior
  48), VWAP(96) deviation in ATRs, Kaufman efficiency ratio (20),
  HH/HL-vs-LH/LL structure (16), Bollinger %B + bandwidth ratio,
  ret1/4/16 in sigma units, close position, wicks, distance to 48-candle
  high/low in ATRs, streak, taker-buy ratio.
- Transparent additive rule scores → softmax. Output: `probs` (all 11),
  `top`, `confidence` (= top share), `margin`, `runner_up`, `evidence`
  list (human-readable, per fired rule), `direction` D ∈ [−1,1],
  `trend_strength` T ∈ [0,1], `transitioning` flag (top regime changed vs
  4 candles/1h ago, or confidence < 0.22, or margin < 0.05), `prev_top`.
- **Honesty:** regimes overlap in reality (strong-bull + vol-expansion can
  co-occur); softmax shares are a relative ranking, NOT calibrated
  probabilities of mutually exclusive states.
- Liquidation/news are **proxies only** (rel-volume/ATR/ret-z spikes +
  funding extreme; buzz z when supplied) and labeled "PROXY" in evidence
  and notes. No liquidation tape or news feed is consumed. In the candle
  backtest (no buzz input) `news_proxy` was never top; `liquidation_proxy`
  was top in 314 windows (next-up rate 47.1%).
- Live note: scan fetches 120 candles/coin, so live ATR-ratio baseline is
  ~120 candles vs 200 in backtest. Deliberately NOT changed — raising the
  fetch would shift other shadow voices' values and break continuity.

Regime prevalence + next-candle up-rate (v2): mean_reverting 153,358
(50.4% up), sideways 74,437 (50.5%), momentum_driven 71,972 (50.6%),
vol_compression 69,927 (50.5%), weak_bear 28,912 (51.2%), weak_bull 28,593
(49.4%), strong_bear 23,794 (**53.7% up** — strong downtrends bounce next
candle), strong_bull 23,573 (**48.0% up**), vol_expansion 22,202 (49.8%),
liquidation_proxy 314 (47.1%). The strong-trend base rates alone say
"fade, don't follow" at this horizon.

Selector hit by regime: sideways 53.1% (n=6,087), mean_reverting 52.2%
(59,686), vol_compression 51.9% (19,429), vol_expansion 51.3% (14,794),
momentum_driven 51.2% (61,404), weak_bear 50.1% (14,607), weak_bull 50.0%
(13,801), strong_bull 49.0% (23,528), strong_bear 48.1% (23,761).
Transitioning vs stable: 50.9% vs 50.8% — the flag does not sort selector
accuracy (logged anyway; may sort other voices in paper).

## 2. Four strategies (`strategies`)

Each returns `direction, setup_prob` (conditions met, 0–1 — not a win
prob), `p_up` (shrunk lean, capped [0.35, 0.65]), `evidence`,
`invalidation`.

1. **Momentum continuation** — ADX, |D|, ER, autocorr, RSI momentum zone,
   rel volume. Active 47.8% (n=143,316), strong 47.8% (63,934). Losing
   hypothesis at 15m; kept as a labeled shadow voice + selector input so
   paper can confirm/kill it, with a 0.85 prior (below).
2. **Mean reversion** — **exhaustion evidence required, never auto-fade**:
   needs ≥2 of {%B outside bands, RSI extreme, |VWAP dev| ≥ 1.5 ATR,
   climax volume + rejection wick, streak ≥ 3, |ret4| ≥ 1.8σ}; penalized
   in strong trends (ADX > 30) unless climax. Hit by exhaustion count is
   near-monotonic: exh=2 → 53.0% (66,499), 3 → 54.4% (26,052), 4 → 54.8%
   (13,417), 5 → 55.5% (8,534), 6 → 53.3% (1,706). By regime (active):
   strong_bear 55.6% (6,823), mean_reverting 54.4% (39,452),
   vol_compression 54.5% (12,397), momentum_driven 53.5% (31,228),
   sideways 53.1% (5,973), weak_bear 53.0% (3,549), strong_bull 52.5%
   (7,065), vol_expansion 52.3% (5,981), weak_bull 50.3% (3,500).
   This is the one genuinely useful voice; it overlaps existing
   `meanrev_fade`/`regime_fade_v2` — paper grading will show whether the
   exhaustion-count version adds anything over them.
3. **Breakout** — compression (ATR/BBW ratios) + 48-candle S/R edge +
   volume + close position; `triggered` (closed beyond range) vs armed
   (setup × 0.65). Triggered active: 44.5% (23,418). Breakouts *reverse*
   next candle at 15m. Selector rarely picks it now (1,741 picks, 43.3%).
   Kept shadow-only; a fade-the-breakout variant is a future hypothesis,
   not implemented (would be backtest-derived).
4. **No-trade classifier** — strategy conflict, transitioning regime, dead
   vol (ATR ratio < 0.55 + RV ratio < 0.8), wide spread (> 3c), stale
   data (> 120s), liquidation/news proxy share > 0.18, no setup ≥ 0.40.
   Candle-backtest honesty: nt ≥ 0.55 windows (n=2,786) had *larger* moves
   (mean |next move| 43.2bp vs 27.7bp) and best-lean hit 51.3% — as a
   *direction* veto it does not sort. Its defensible components
   (spread/stale/dead-vol vs fees) are untestable on candles and only
   paper grading vs market price can judge them.

## 3. Strategy selector (`select_strategy`)

Score = setup_prob × regime-fit (probability-weighted `REGIME_FIT` matrix,
fixed a priori) × strategy prior × shrunk historical factor.
Priors from **pre-Part-B** evidence: mean_reversion 1.15, momentum 0.85,
breakout 0.80 (fade strongest documented; momentum/spillover-following
documented losers). Historical factor: `regime_strategy_perf.json`
(strategy × regime hit/n from this backtest), applied only at n ≥ 1,000,
shrunk by n/20,000, capped ±15% — in-sample-derived, hence the shrink;
backtest selector itself ran with `perf_table={}` so it never grades
itself. Walk-forward check (table from first half → second half):
50.8% (n=119,945) vs 50.7% (121,012) without — **+0.1pp, negligible**;
the table is a placeholder, not an edge.

SIT OUT if no-trade prob ≥ 0.55 or best directional score < 0.35.
Output: `selected`/`action` (BUY UP / BUY DOWN / SIT OUT), `direction`,
`p_up` (shrunk by competing directional mass), `strength`, `competing`
normalized probs, raw `scores`, `rejected` reason per loser, `reasons`
for SIT OUT. Selector by coin: BTC 51.3%, ETH 51.3%, NEAR 51.1%, ZEC
50.9%, SOL 50.7%, BNB 50.5%, XRP 50.5%, HYPE 49.4%.

### v1 → v2 revision (disclosed, one round only)

v1 selector: 50.1% (n=216,494); sideways was top regime in 56% of windows
and weak_bull/bear in ~0% (broken labeler); no-trade conflict gate
(0.45) sat out the best best-lean bucket (52.1%). Fixes, each justified
without hit-rate tuning: (a) regime base offsets recalibrated for label
*prevalence*; (b) strategy priors from pre-existing documented evidence;
(c) conflict weight 0.45 → 0.25 (fade-vs-momentum conflict historically
resolves to the fade; selector should resolve, not abstain). v2: 50.9%.
No further iteration — more would be fitting this backtest.

## 4. Cross-asset (`cross_asset_features`, `cross_series`)

Leader = BTC (ETH for BTC itself; ETH also included as second leader,
BTC weighted 2:1). Timestamp-aligned completed candles: rolling corr96 /
corr32, beta96, lead-lag corr (leader t−1 → coin t) and reverse, leader
ret1/ret4 z, relative momentum16 z (coin − leader), spillover score =
beta × tanh(leader ret1 z / 2) shrunk by lag-corr lead weight and corr96.

Backtest incremental value (497k windows): **following spillover loses**:
|s| > 0.05 follow = 48.0% (n=370,301); buckets worsen with strength
(0.05–0.15: 48.9%, 0.15–0.30: 47.5%, ≥0.30: 47.1%). Selector calls that
*agree* with spillover: 47.9% (71,202); *disagree*: 52.9% (112,489).
Following relative momentum16: 48.9% (268,194). Interpretation: by the
time a 15m BTC move is complete, alts have already moved with it and the
next candle mean-reverts — spillover is a **contrarian** indicator at
this horizon (consistent with existing `btc_spillover` shadow fading,
47.6% following). It is therefore **logged only, zero selector
influence**; flipping its sign in the selector would be backtest-derived
and the existing shadow already tests the fade. Paper fields logged:
`spillover, corr_btc, beta_btc, lag_corr, rel_mom16_z` (leader = BTC, or
ETH for BTC).

## Paper logging (compact fields)

`shadow.regime_selector` = selected direction × strength (0 = SIT OUT),
plus `regime_selector.{regime, regime_p, regime_runner, transitioning,
strategy, p_up, flagged, mom_prob, mom_p_up, mr_prob, mr_p_up, bo_prob,
bo_p_up, bo_triggered, no_trade_p, spillover, corr_btc, beta_btc,
lag_corr, rel_mom16_z, adx, atr_ratio, autocorr, strength}`.
Strategy-level paper grading can be derived from the `*_prob`/`*_p_up`
fields; the grader auto-grades the selector voice itself.

## Caveats

- Direction hit-rate only — no fees, spread, or market price. A 53.7%
  fade voice can still lose to the mid; beat-the-mid paper grading decides.
- Binance USDT candles vs Kalshi BRTI settlement basis; overlapping
  windows across coins are correlated, pooled n overstates independence.
- Backtest has no buzz/funding/spread/stale inputs, so news-proxy,
  funding, and no-trade market components are untested there.
- `setup_prob`/`p_up`/regime probs are rule-share heuristics, not
  calibrated probabilities. Do not display them as win %.

## Recommendation

Keep all of Part B shadow-logging. Judge in paper, in order: (1) does
exhaustion-count mean reversion beat `meanrev_fade`/`regime_fade_v2`
head-to-head and vs mid; (2) does spillover-disagreement sort selector
calls in paper as it did in backtest; (3) kill momentum/breakout selector
eligibility if paper confirms <50% (they remain logged voices). Do not
promote the selector on backtest evidence — 50.9% direction-only, before
fees/mid, is not an edge.
