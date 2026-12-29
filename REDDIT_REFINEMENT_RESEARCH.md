# Reddit + sources refinement research — 2026-12-29

the maintainer: "look on Reddit and through sources to try to refine and make
our models more accurate."

## Access honesty

Reddit API remains skipped (2026-12-26 decision; new public API closed,
no systematic polling via logged-in account). Public web search returned
**no direct citable Reddit thread URLs** for r/Kalshi, r/Polymarket,
r/predictionmarkets, r/algotrading, r/quant, r/Daytrading in this run
(`site:reddit.com` queries empty). Nothing was logged into, posted, or
voted on. Findings below are (1) secondary research quoting/summarizing
Reddit/community discussion and (2) community bot/backtest literature of
the type circulated there, used to test whether community claims survive
numbers. **Do not treat as verified Reddit consensus.** Reddit origin =
Grade C anecdote by default; grades given are for corroborating evidence
(A audited/large-n, B backtested w/ numbers, C anecdote, D marketing).

**Survivorship, whole-angle:** Reddit over-represents survivors —
profitable posters post screenshots, blown accounts vanish, upvotes reward
confident indicator stacks, vendors seed "what Reddit uses" content. Any
win rate without n, average ask paid, fees, coverage, and a held-out
period is assumed selected. That is FANGWIRE's own trap too: AI-enhanced
UP and ChartScanAI strong tiers mean something only with n/coverage/
beat-the-mid attached.

## Headline

External evidence converges with our audit: **minute-3 taker direction
prediction is near-fair; the fee is the edge-killer.** Large-n studies:
favorite-buying loses after fees in most cells; momentum adds ~0.6pp vs
~1.4¢ fee; 478k resolved paper entries averaged −2.1%/$10, model claimed
76.8% realized 55.3% vs market-implied 57.0%; ML bot 71.1% win rate,
−1.5% ROI live. What survives scrutiny is **filtration, calibration,
pricing-the-lead vs volatility, abstention, and execution** — not new
directional indicators. Indicator stacking (RSI+MACD+EMA+VWAP transforms
of the same closes) adds no information in large-n tests.

## Implemented this run (shadow, zero scoring weight)

Pre-registered rules; promotion bar for each: ≥200 decided **in-subset**,
≥55% **and** positive ¢/contract after fees, beat-the-mid, both temporal
halves. No threshold tuning on the paper rows used for promotion.

### 1. `sign_gate` + grader sign-agree/sign-flip split
Community claim (B−): stale-quote favorite-side buys 50–80¢ won (+15%/$,
307 paper fills); model sign-flip underdog buys won 18% and made the
drawdown; edge >15¢ = winner's curse (0-for-5); longshots ≤15¢ lose
30¢/$; spread >3¢ = maker-only.
- Shadow `sign_gate` (shadow.py): logs sign-agree/flip vs market
  favorite, ask bucket, edge, spread, vig; flagged = |score|≥0.22 AND
  sign-agree AND ask 50–80¢ AND edge ≤15¢ AND spread ≤3¢.
- Grader now splits AI-enhanced selective by sign-agree/flip
  **retroactively** from logged book. First read (2026-12-29, in-sample,
  correction-side hypothetical P&L at ask+fee):
  - sign-agree UP 84/109 = 77.1%, **+5.61¢/ct**; sign-agree DOWN
    74/118 = 62.7%, **−5.29¢/ct**
  - sign-flip UP 36/93 = 38.7%, **+3.32¢/ct**; sign-flip DOWN
    51/126 = 40.5%, **+9.13¢/ct**
  - Read: in *our* log the money is the cheap underdog correction side,
    opposite the community stale-quote claim — direction % is misleading,
    ¢/ct is the metric. DOWN weakness is concentrated in sign-agree
    (paying favorite prices for DOWN), not sign-flip. In-sample,
    clustered (~116 windows); paper-forward judges. This is now the
    sharpest UP/DOWN-asymmetry hypothesis we have.

### 2. `shrink_to_mid` (w=0.5)
Forecast-combination discipline (A/B): models are overconfident vs mid;
shrink `p_final = sigmoid(logit(mid) + 0.5·(logit(p_enh) − logit(mid)))`.
Grader Briers it vs raw AI-enhanced and vs mid; edge≥3¢ subset graded
¢/ct. If optimal w≈0, AI-enhanced adds nothing beyond mid. Platt (not
isotonic) is the calibration method at our sample size (<1,000/voice);
separate UP/DOWN intercepts shrunk to pooled — not yet implemented,
needs walk-forward fit on paper rows only.

### 3. `regime_fade_v2`
Completed-candle fade (target-aligned: last completed extreme predicts
current window; existing meanrev_fade uses in-progress candle — audit
target mismatch). Regime gate from community/academic claims, tested on
730d cached Binance 15m, 8 coins (DOGE no 730d cache), next-candle
grading, direction only:
- fade extreme (%B outside bands): **55.2%**, n=59,715
  (UP 55.7 / DOWN 54.6)
- quiet ATR (<0.8× 200-mean): **55.7%**, n=18,558
- quiet + ADX<25: **55.6%**, n=13,334
- first extreme 55.5% vs 2nd+ consecutive 54.8%
- ADX alone weak: ranging <20 55.3%, trending ≥25 54.9%
- variance-ratio did **not** sort (VR<0.9 54.8% < VR>1.1 55.5%) — dropped
- efficiency-ratio mid-band best (55.6%); volume-climax no sort;
  close-at-extreme 56.2% vs rejection-close 53.3% (counterintuitive,
  logged as feature, not gated — multiple-trials caution)
- Pre-registered flag: extreme AND first-extreme AND (quiet OR ADX<25).
  Value ±0.9 flagged / ±0.2 ungated extreme (comparison cohort logged).

## Ranked refinement list (not yet implemented)

1. **Settlement fair value v2** (A theory/B): `p = Φ(ln(S_micro/K_floor)
   /(σ_HAR·√τ_eff))`, τ_eff = τ−40s at minute 3 (60s averaging),
   floor_strike always, cross-venue microprice spot. Already partly in
   settlement_har (closest beat-the-mid voice, z=+2.24 suggestive
   2026-12-29); add microprice input + vol_ratio (implied σ inversion)
   logging. Late lock-in only in narrow form: final 90s, fair ≥99.5%,
   ask ≤99¢ — generic 90¢+ favorite is fair-to-losing (B).
2. **Meta-label filter, UP/DOWN separate** (B): primary picks side,
   meta predicts take/skip from orthogonal features (regime, funding
   percentile + ΔOI, ask bucket, vig, session). Report accuracy-at-
   coverage. DOWN meta learning to skip almost everything is a valid
   outcome. Needs ≥200 decided in filtered subset — accumulate first.
3. **Funding/OI crowding as asymmetry gate** (C mechanism): bottom-decile
   funding + rising OI = squeeze fuel; raise DOWN threshold there.
   Split existing paper EV by funding decile before building.
4. **Stale-quote gap / revision velocity + vig gate** (B/C): only
   microstructure mechanism plausible at minute-3 cadence; spot
   lead-lag is milliseconds, untradeable for us. Log
   `gap × (1 − Δmid/Δfair)`, book age, `vig_burden = (ask−mid)+fee`;
   abstain vig >2.5¢.
5. **Maker twin, honestly** (B): resting fills are adversely selected —
   missed orders won 98.4% vs filled 68.4% in one study; naive bid-price
   backtests invalid. Any maker shadow needs through-price fill model,
   filled/missed cohorts, markouts. Possible pockets: thin alts,
   selling longshots as maker, minutes 7.5–13.5 — per-coin, ≥200 fills.
   Verify live maker-fee status per series before assuming free.
6. **Trials ledger + deflated bar** (B process): dozens of implicit
   trials already; best-looking voice is expected to look good by
   selection. Pre-register every shadow (done for the 3 above); purged
   CV + embargo in backtests; cluster by window.
7. **Absorption flow feature** (C/D): delta% vs return disagreement
   quadrants, not raw taker sign (collinear with candle). OFI/microprice
   are seconds-horizon (A contemporaneous, C predictive at 12m) —
   stacker inputs only, expect ~zero residual.
8. **ChartScanAI de-duplication test** (B): strength with orthogonal
   votes only (price z, flow, crowding, regime) vs current combo at
   equal coverage. If equal, combo is one signal in four costumes.
9. **Sizing last** (B/C): quarter-Kelly on calibrated p minus 2pp
   haircut, window-level cap across 9 correlated coins (~2–3 effective
   bets), only after calibration beats mid Brier.
10. **Explicitly rejected**: both-sides pair arb at phone latency,
    stop-loss/take-profit exits (worse in tests, B), streak/time-of-day
    direction, BTC-decided alt-lag (lost 6–19¢, B), hour-of-day bias
    (vol seasonality yes, direction no), Hurst on short samples,
    marketing win-rates (D).

## Sources (selected)
- pondletter.com/kalshi-15-minute-strategies — 167k markets, 2,912 rules (B)
- botforkalshi.com/blog/kalshi-15-minute-bitcoin-markets (B)
- github.com/junegun/polymarket-strategy-lab FINDINGS — 478k entries (A−)
- github.com/wwwlqh/cryptobot — 5,384 live trades, −1.5% ROI (A−)
- github.com/LukasNSteel/polybtc — stale-quote/sign-flip (B−)
- github.com/aaryann123/kalshi-bot RESEARCH — maker/longshot (B−)
- suhjy1.github.io/posts/survivorship-in-the-order-book (B+)
- agiphi.com/research/momentum-no-edge (B)
- daru.finance research reviews (Kalshi bias, meta-labeling/CV) (B)
- Niculescu-Mizil & Caruana calibration (A); Corsi HAR (A);
  Cont OFI (A contemporaneous); Stoikov microprice (A)
- josecarlosrivas.com/how-i-lost-299-on-kalshi; puzzledquant.com
  prediction-markets guide; github.com/brandononchain/kalshibot
  (settlement τ_eff, AS quoting, no live PnL)

## Verification
- shadow.py: `regime_fade_v2`, `sign_gate`, `shrink_to_mid` added;
  wired in compute_shadow + _shadow_pass; compact log whitelist +adx.
- signal_engine.py grader: sign-agree/flip split, shrink Brier,
  gated-voice direction splits. Ran `--score` clean 2026-12-29;
  synthetic unit checks pass. Core scoring/logging/grading unchanged;
  new fields accumulate from next paper scan.
