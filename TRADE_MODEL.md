# Trade model — past-5-window simulator + entry timer (2026-12-27)
*the maintainer: "making a model of the trade and having a algorithm game out
the 15 min window using the past 5 windows to predict the future
15mins and have a time or a set time to enter the market, look up the
best most accurate way we could do that." Shadow/experimental only —
live scoring, reliability and edge are unchanged. Code:
`trade_model_backtest.py` (reproduce + coefficients in
`trade_model_coef.json`), `shadow.py: trade_model_signal`, Worker
mirror `tradeModelSignal`, app 🎮 Trade Model group (default OFF,
🎮 combo in control center).*

## Research verdict
- **Direction is thin; sign reversal is the real effect.** 15m crypto
  mean reversion is pervasive out-of-sample (90% of 183 Binance pairs;
  AUC +0.011..0.031) but gross edge peaks ~1.3bp vs ~5bp spot costs —
  a fixed-payout binary fits a sign-only effect *if* the ask hasn't
  leaned. Our own 730d work agrees: fade 54.4%, composite 47.6%.
- **Sequence models don't rescue it.** G-Research's 15m crypto
  forecasting competition (1,946 teams, LightGBM winners) topped out
  at correlation 0.0326 (~0.1% variance). A small regularized logistic
  on engineered past-5 features beats Markov tables and hand kernels
  on calibration (Brier/logloss) at similar accuracy — variance
  control matters more than model class at this signal size.
- **Volatility is forecastable; direction mostly isn't.** HAR-style
  multi-horizon realized-vol persistence is the standard benchmark;
  settlement pricing (distance-to-strike / HAR vol / TWAP time) is
  the lever, per RESEARCH_DEEP_DIVE.md.
- **Entry timing is a cost/edge-decay tradeoff.** Kalshi spreads are
  widest at listing (~2.2¢ min1) and final minute (~6.3¢), tightest
  minutes 2–9 (~1.7¢); taker fee 0.07p(1−p) peaks at 50¢; maker
  orders are free on KX*15M (quadratic series, verified) but fills
  are adversely selected — conditional on filling, edge shrinks or
  inverts in practitioner replays.

## Model
Ridge-logistic (λ=300, frozen coefficients refit on all 730d after
walk-forward evaluation) on the **past 5 completed windows**: lag
returns ×5 (vol-normalized, tanh), cum5, weighted close-location,
CLV×return interaction, last range, volume-z last/mean5, up-count,
streak, flips, vol-regime × fade, vol regime, Bollinger %B, RSI,
VWAP5 deviation, return×volume interaction. Trailing-96 windows
normalise vol/volume (disclosed). Output P(up) for this window;
drift = σ15·Φ⁻¹(P). Settlement fair = Φ((ln(price/strike) +
drift·mins_left/15) / √(HAR vol²·TWAP t_eff + 3bp basis²)).
Monte Carlo fan in-app: 42 seeded GBM paths, HAR vol + model drift,
strike line. Largest coefficients are all reversal-signed
(clv_x_ret1 −0.120, rsi_c −0.083, ret_lag2 −0.067, pctb_c −0.052,
volreg_x_fade −0.053) — the model learned to fade, not chase.

## Backtest (730d, expanding walk-forward, folds 2–5 pooled OOS)
Outcome = next 15m close>open (Binance proxy, not BRTI settlement).
n=393,457 coin-windows (correlated across coins — effective n far
smaller; HYPE short history).

| Model | Acc | Brier | AUC |
|---|---:|---:|---:|
| **Ridge-logistic past-5** | **52.17%** | **0.2492** | 0.531 |
| Hand reversal kernel | 52.16% | 0.2564 | 0.532 |
| Markov state table | 51.70% | 0.2495 | 0.524 |
| Prior-candle fade sign | 51.97% | — | — |
| Naive 50% | 50.25%* | 0.2500 | 0.496 |
| Fade %B/RSI (calls only, 16.4% rate) | **54.61%** | — | — |

*naive acc = majority-direction rate. Selective ridge:
|P−50%|≥2pts 53.6% (48.7% of windows), ≥3pts 54.4% (30.4%),
**≥5pts 56.0% (9.4%)**, ≥8pts 55.4% (0.8%, noisy). Calibration is
good (predicted 43.9%→observed 44.4%; 56.3%→56.4%). Per coin
51.7–53.2% except HYPE 50.5% (n=8,655, Brier worse than naive —
treat HYPE output as weakest). Regimes: quiet 51.9%, normal 52.3%,
storm 52.6% (selective ≥3pts ~54–55% in all). λ sensitivity
30/300/1000 barely moves OOS — not a tuning artifact. Honest read:
**real, small, and still below the fade per call**; at a 50¢ ask +
fees, all-window accuracy does not clear breakeven — selectivity
and price are everything.

## Entry-minute simulation (BTC 1m, 180d, 14,383 windows after
30d calibration burn-in; coefficients trained pre-sample)
Market proxy = Platt-calibrated zero-drift settlement fair
(walk-forward monthly refit) + half typical spread (min1 2.2¢,
min3/5/7 1.7¢, min10 2.0¢ assumed). **No historical Kalshi book in
cache — this is EV vs a fair-market proxy, not measured edge.**

| Minute | Taker forced | Taker edge≥3¢ | Maker optimistic† | Maker pessimistic‡ |
|---:|---:|---:|---:|---:|
| 0 | −1.06¢ | +3.41¢ (5.7%) | +3.12¢ | −7.86¢ |
| 1 | −0.91¢ | +2.86¢ (2.8%) | +3.01¢ | −7.84¢ |
| 3 | −0.84¢ | **+1.96¢ (1.3%)** | +2.22¢ | −7.81¢ |
| 5 | −0.49¢ | −3.16¢ (0.5%) | +3.64¢ | −7.63¢ |
| 7 | +0.12¢ | −4.74¢ (0.1%) | +3.69¢ | −7.73¢ |
| 10 | −0.17¢ | — (none) | +4.02¢ | −14.19¢ |

†fill at mid whenever model edge≥2¢ (unrealistic ceiling).
‡resting bid mid−0.5¢ fills only on 1¢ trade-through in 2m
(adverse-selection floor). Truth is between, unknowable without
book data — which is why the app recommends taker-style entry only
on a shown edge, and paper-logs everything.

**Entry rule shipped:** plan **~minute 3** (book formed, spread
tight, drift edge not yet decayed); **ENTER NOW** minutes 2–5 only
if edge ≥+3¢ after est. fees on a sane book (minute <2 only if
edge ≥6¢ and spread ≤2¢); **WAIT** before that; **SIT OUT** after
minute 5 without edge, and always after minute 10. Forced entry
loses at (almost) every minute — sitting out is the default.

## Paper grading
`trade_model_5w` logged every scan (P(up), fair/ask/edge¢, entry
action/minute). `signal_engine.py --score` reports Brier, selective
|P−50%|≥5pts accuracy, ENTER NOW direction rate. Promotion bar
unchanged: ≥200 decided, accuracy significantly >50% + beat-the-mid.
Until then: shadow chip/panel only, no live weight.

## Limitations
Binance close≠BRTI settlement; entry EV vs proxy market, not real
asks/fills; coefficients refit on the evaluation span (future paper
is the honest test); cross-coin correlation inflates pooled n;
Coinbase app candles vs Binance backtest candles (volume definition
differs slightly); HYPE weak. Nothing places orders — the maintainer taps.
