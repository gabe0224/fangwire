# ChartScanAI 200-day simulated paper trade (2026-12-28)

the maintainer queued this after the ChartScanAI launch: simulate 200 days of
ChartScanAI alerts as paper trades — enter minute 3, pay modeled ask +
fees, grade every window. Script: `chartscanai_200day_sim.py`;
machine results: `chartscanai_200day_results.json`; alert trades:
`chartscanai_200day_trades.csv`. No live scoring changed.

## Method

- **Period:** 2026-06-11 → 2026-12-28 UTC (excl.), exactly 200 days.
  168,794 coin-windows graded (BTC 19,188; ETH 19,160; SOL 18,707;
  XRP 18,851; DOGE 18,658; HYPE 18,619; NEAR 18,767; BNB 17,696;
  ZEC 19,148 — gaps where Coinbase 5m candles are missing drop the
  window). Base rate: 49.7% of windows settled UP.
- **Data:** Coinbase Exchange public 5m candles (grader basis),
  fetched with 63 days of warmup/calibration before the period and
  cached in `kline_cache/{COIN}_5m_coinbase_263d.json`.
- **Signal:** shipped ChartScanAI combo (`chartscanai.score` parts,
  taker flow off = scan-side) evaluated on **completed 5m candles at
  each 15m window open**, vectorized replica parity-checked exact
  against `chartscanai.score` on sampled windows. Live scan-side
  scoring at minute 3 includes the forming candle and the client adds
  ±10 taker flow, so live alerts will differ somewhat. Alerts at
  |score| ≥ 55 (shipped sensitivity) and strong ≥ 65 reported
  separately; ⚡ SHIFT = against 1h momentum, as shipped. One
  evaluation per coin+window (deduped by construction); the shipped
  15-min cooldown cannot suppress across window boundaries.
- **Entry:** minute 3. Modeled ask = settlement-fair proxy mid +
  half the assumed 1.7¢ minute-3 spread. Fair proxy = zero-drift
  settlement probability from distance-to-strike (minute-3 price
  log-interpolated open→first-5m close), trailing-96-window 15m vol,
  TWAP effective time, 3bp basis — Platt-calibrated walk-forward
  (monthly refit on prior windows only), same construction as the
  trade-model entry sim. **No historical Kalshi book exists in our
  cache: P&L is vs a fair-market proxy, not measured edge.**
- **Costs:** Kalshi taker fee 0.07·p·(1−p). Maker variant: resting
  bid at ask−1¢, maker fee free, **pessimistic fill** — fills only if
  the fair proxy for our side trades through bid−1¢ at minute 4 or 5
  (adverse selection). Optimistic all-fill maker shown for contrast.
- **Grade:** window open→close on Coinbase candles (pushes excluded).
  1 contract per alert for totals/drawdown.

## Results (taker, minute 3, after fees)

| Set | Alerts | Hit rate | P&L/contract | Total (1 ct) | Max DD | Avg ask |
|---|---|---|---|---|---|---|
| **≥55 (shipped)** | 5,198 | **54.0%** | **−0.11¢** | −$5.63 | −$40.50 | 52.8¢ |
| ≥55 BUY UP | 2,650 | 55.4% | +1.51¢ | +$39.89 | −$26.02 | 52.7¢ |
| ≥55 BUY DOWN | 2,548 | 52.5% | −1.79¢ | −$45.52 | −$61.31 | 53.0¢ |
| **Strong ≥65** | 1,922 | **55.5%** | **+1.74¢** | +$33.42 | −$14.34 | 52.5¢ |
| Strong ≥65 UP | 996 | 57.7% | +5.03¢ | +$50.06 | −$14.21 | 51.5¢ |
| Strong ≥65 DOWN | 926 | 53.0% | −1.80¢ | −$16.64 | −$27.19 | 53.6¢ |
| ⚡ SHIFT ≥55 | 5,109 | 54.0% | −0.13¢ | −$6.57 | −$41.52 | 52.9¢ |
| ⚡ SHIFT ≥65 | 1,910 | 55.6% | +1.76¢ | +$33.53 | −$14.12 | 52.5¢ |
| With-momentum ≥55 | 89 | 51.7% | +1.05¢ | +$0.93 | −$4.24 | 49.3¢ |
| Fade baseline \|v\|≥0.5 | 23,595 | 54.8% | +0.88¢ | +$206.93 | −$50.95 | 52.7¢ |

Almost every ≥55 alert is a ⚡ SHIFT alert (5,109 of 5,198) — the
combo is structurally contrarian, so SHIFT is a label, not a filter,
confirming the earlier 730d backtest note.

### By strength tier (≥55 set)

| Tier | Alerts | Hit | P&L/ct |
|---|---|---|---|
| 55–64 | 3,276 | 53.1% | −1.19¢ |
| 65–74 | 1,355 | 55.1% | +1.46¢ |
| 75+ | 567 | 56.4% | +2.41¢ |

Monotonic in strength — the score ordering carries information even
though the ≥55 bar as shipped does not clear costs.

### Per coin (≥55)

| Coin | Alerts | Hit | P&L/ct |
|---|---|---|---|
| BTC | 575 | 55.1% | +1.17¢ |
| ETH | 572 | 55.1% | +0.86¢ |
| SOL | 594 | 56.7% | +1.52¢ |
| XRP | 632 | 51.0% | −2.56¢ |
| DOGE | 611 | 55.3% | +0.15¢ |
| HYPE | 669 | 51.4% | −2.62¢ |
| NEAR | 526 | 55.1% | +1.42¢ |
| BNB | 573 | 51.1% | −1.51¢ |
| ZEC | 446 | 55.8% | +1.73¢ |

### Maker variant (resting bid ask−1¢, no fee)

| Set | Fill rate | Hit on fills | P&L/ct on fills | Optimistic all-fill P&L/ct |
|---|---|---|---|---|
| ≥55 | 48.4% | 73.4% | −0.31¢ | +2.14¢ |
| Strong ≥65 | 49.1% | 76.1% | +2.51¢ | +3.99¢ |
| ⚡ SHIFT ≥65 | 49.2% | 76.1% | +2.51¢ | +4.00¢ |
| Fade baseline | 48.8% | 74.7% | +0.14¢ | +3.09¢ |

Fill hit rates look high because fills concentrate where our side was
already the expensive favorite (avg ask on fills ≈75¢ at ≥55) — price,
not accuracy. Pessimistic-fill maker ≈ taker at ≥55, better at ≥65.

## Baselines

- **Fade** (meanrev_fade |v|≥0.5, same entry/pricing): 54.8% hit,
  +0.88¢/ct over 23,595 trades — still the strongest simple signal we
  have, and it trades ~4.5× as often as ChartScanAI ≥55.
- **Core:** not reconstructable historically (social/derivs inputs
  have no archive); paper-forward core was 50.6% over the first 87
  clustered windows (AUDIT_2026-12-28.md). Not directly comparable.

## Honest read

- At shipped sensitivity ≥55, ChartScanAI is **54.0% right and
  −0.11¢/contract after fees vs the proxy** — directionally real,
  economically break-even-to-negative as a taker. The UP side carries
  it (+1.51¢); the DOWN side loses (−1.79¢), same asymmetry as the
  paper-forward voices.
- **Strong ≥65 is the interesting cell:** 55.5%, +1.74¢/ct taker,
  +2.51¢/ct pessimistic maker, driven by strong UP (57.7%, +5.03¢).
  That matches the push threshold already shipped (≥65).
- Caveats: proxy ask (real Kalshi book already prices some of this;
  spread assumed 1.7¢), minute-3 price interpolated within the first
  5m candle, signal on completed candles (live includes forming
  candle + client taker flow), thresholds in-sample (chosen before
  this sim, but combo design saw the 730d backtest), 9 correlated
  coins (effective sample far below 5,198), Coinbase close ≠ BRTI
  settlement. Paper-forward alert grading remains the proof path:
  ≥200 decided ≥55% after fees.
