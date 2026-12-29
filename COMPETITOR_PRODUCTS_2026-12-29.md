# Competitor products — borrowable mechanisms (2026-12-29)

Accuracy-only objective (the maintainer 2026-12-29): did it resolve UP/DOWN.
All records self-reported; none comparable without call minute + price at call.
Verified from product pages/search 2026-12-29.

## StrikeLine — strikelinebot.com
- BTC (ETH/XRP members) Kalshi 15m. Live view updates every second.
- States: **LOCKED / LEANING / SIT OUT** (+ WINDOW CLOSING, UNDER PRESSURE).
  Lock = price on side, odds high, signals agree, held steady.
- **Flip meter**: chance leading side overturned (price/time/vol); flip
  warnings when BTC crosses strike; whale/liquidation flags agree/disagree.
- Record: 2,315/2,888 = 80.2% locked, as of Dec 8 2026, **updated by hand**,
  direction only, only locks count. Confidence calibration buckets
  60/70/80/90%+ vs realized. Call minute/price distribution not published →
  late-window inflation unquantifiable. Evidence: C+ (large n, hand-updated,
  no per-call public log found).
- Pricing: free guide + 4h live view; passes from $15/day.
- **Borrow**: lock/lean/sit-out state language, flip meter, confidence
  calibration buckets, "only locks count" record discipline.

## DegenHedge — degenhedge.com
- BTC KXBTC15M Telegram alerts **~2 minutes before close** (minute ~13).
- Record: live 90.5% / 16,894 graded at **91.0¢ avg entry**; frozen sample
  91.18% / 11,803 at 91.72¢. Public results log + CSV + API, ticker per
  call, graded on Kalshi official result, losses included. Admits below
  breakeven. Evidence: A- for record honesty; accuracy is near-settlement
  triviality (minute 13, 91¢ favorite).
- Pricing: 30d free w/ card, then $4.99/mo.
- **Borrow**: four-check record standard (pre-close record, ticker, avg
  price beside win rate, losses in log) — adopt as our registry format.
  Their timing is the cautionary tale, not a model.

## QuarterLine — relayed as kalshicompass.app; verified site quaterlinesignals.com
- kalshicompass.app did not load / no indexed content; the QuarterLine
  signal product found is quaterlinesignals.com (BTC now, ETH/SOL later).
  Relayed "22 markets, headlines after open" NOT verified — treat as wrong.
- Mechanism: **cushion** = distance from target scaled by vol + seconds
  left → model probability; tiered gates (cushion required falls as window
  runs down); price cap 85¢; **one lock per window, frozen, append-only**,
  graded vs official settlement; most windows sit out.
- Record: 402 graded locks, 82.8% (333/69) as of 2026-11-15 on homepage
  (another page: 282, 83.7% as of Nov 13 — pages disagree, stale copies).
  Lock minute/avg price not in snippets → inflation unquantifiable.
  Evidence: B- (append-only claim, official grading; inconsistent figures).
- Pricing: $45/mo founding, $60/mo standard, day/week/quarter/lifetime.
- **Borrow**: cushion formulation (= our settlement model), tiered
  time-decaying gates, one-lock-frozen append-only registry.

## PolyPulse — Chrome extension, Polymarket 15m
- Free, ~145 users, v1.0.0 Feb 2026. Every 1.5s: VWAP slope/distance,
  RSI14, MACD histogram delta, Heiken Ashi, 1m/3m price delta → BUY UP/DOWN
  STRONG/MEDIUM/WEAK + probability estimate. Binance + Polymarket CLOB/RTDS
  + Chainlink. No published record. Evidence: D (no record; indicator stack
  our backtests show adds no information).
- **Borrow**: nothing predictive. 1.5s refresh cadence only (settle logger
  already polls faster late-window).

## Crypticorn — crypticorn.com
- BTC/ETH/SOL/XRP score −10..+10 (explicitly NOT probability), 15m scores
  every 5 min, analogue-pattern histograms ("similar patterns ended up X%").
  No published live record, claims no win rate. $59/mo.
  Evidence: D+ (honest about no record).
- **Borrow**: analogue base-rate display idea only (already in roadmap);
  score-not-probability labeling discipline.

## btcpredict — github.com/braxforsyth-netizen/polymarketbitcoinpredictor
- **No LICENSE file in repo root** (files: src, tests, .env.example,
  README, pyproject) → do NOT copy code; ideas only.
- P(UP)=Φ(ln(price/open)/(σ√t)), σ EWMA from trades seeded 3h 1m candles;
  Chainlink settlement feed; gates: edge, ±25% vol robustness, min seconds
  left, headline veto + σ widening, >25pt model-vs-market disagreement =
  bad data veto. Daily calibration: fit vol multiplier on 7d, miscalibrated
  bin >6pts → NO BET. Paper gate: 300 windows + beat market Brier + 30
  profitable paper bets. Snapshot log every 5s; review = Brier by time-left.
- **Borrow**: vol-multiplier auto-calibration, disagreement-as-bad-data
  veto, calibration-bin kill switch, Brier-by-time-left readout.

## Adopted now
1. `locked_calls.py` — locked-call registry over settle_log.jsonl:
   first ≥65% crossing = frozen lock, LEANING/SIT OUT states, flip
   counting after lock, confidence buckets 60/70/80/90%+, accuracy
   **by lock minute** (same-minute comparison), official-result grading.
   Synthetic tests pass; registry fills as settle logger runs.
2. Record standard: every lock carries ticker, minute, p_up, market mid
   at lock (DegenHedge four checks, accuracy-only version).

## Queued (shadow, evidence-gated)
- Flip meter in app (1 − settle p of leading side) + UNDER PRESSURE state.
- Vol-multiplier daily calibration + >6pt bin kill switch for settle model.
- Model-vs-market >25pt disagreement veto (data-quality gate).
- Tiered cushion gates as alternative lock rule, graded head-to-head.

## Not adopting
Indicator stacking (PolyPulse), ML score without record (Crypticorn),
minute-13 favorite calling as "accuracy" (DegenHedge timing), any code
copying from btcpredict (no license).
