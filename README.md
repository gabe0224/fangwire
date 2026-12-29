# FANGWIRE — Signals With Teeth

**Live app:** https://fangwire.batchandbuild.workers.dev/

FANGWIRE is a read-only crypto market-intelligence PWA focused on one
question: **will this 15-minute window resolve UP or DOWN?** It combines
technical analysis, prediction-market prices (Kalshi, Polymarket,
Polymarket US, Limitless), social sentiment, funding/open interest, and
settlement mechanics across 9 coins (BTC, ETH, SOL, XRP, DOGE, HYPE,
NEAR, BNB, ZEC), then grades every call it makes in public.

## What it does

- **THE CALL** — BUY UP / BUY DOWN / SIT OUT per coin, with model
  probability vs. market price disagreement, plain-English reasoning,
  and contradictory evidence shown, not hidden.
- **StrikeLine lock system** — calls lock at 65% settlement probability,
  unlock/reverse on a strong opposite move, with a public locked-call
  record graded on official Kalshi results.
- **ChartScanAI** — live indicator-combo scanner with a realtime
  strategy plan (entry minute, target, invalidation, time exit).
- **Chart intelligence** — deterministic pattern/structure detection and
  multi-timeframe confluence, annotated on clean, readable charts.
- **Regime + strategies** — 11-regime classifier; momentum, mean
  reversion, breakout, and no-trade strategies shadow-logged and graded
  before any of them can influence the call.
- **Accuracy monitor + Past Score** — directional accuracy, calibration,
  Brier score, and day-by-day history by voice, coin, strategy, regime.
- **Ask FANGWIRE AI** — grounded assistant; deterministic code does the
  math, the LLM only interprets verified numbers.

## Accuracy honesty

We publish our numbers, including the bad ones. As of 2026-12-29
(126 graded windows): core call ~50.3%, AI-enhanced selective ~55.9%,
trade model selective ~63.1% (small sample), sign-agree cell ~70.1%,
locked calls 88.9% original / 100% after the unlock rule (27 locks,
late-window — near-settlement, not minute-3 prediction). Backtests:
momentum 49.1% (90d), exhaustion mean-reversion/fade 54.4% (730d).
Nothing is promoted to production weight without 200+ decided
paper-forward windows beating both 50% and the market's own price.
See `FANGWIRE_2_0_REPORT.md` and `AUDIT_2_1_2026-12-29.md`.

## Not financial advice

FANGWIRE is an educational research tool. It places no orders, holds no
funds, and has no accounts. Nothing here is financial, investment, or
trading advice, and no accuracy figure is a promise of future results.
Prediction markets and crypto are risky; you can lose money. Do your
own research.

## Tech

Cloudflare Worker (free tier) + vanilla JS PWA frontend; Python research
engine (signal scoring, backtests, grader, settle logger). Public data
only: Coinbase, Binance, Kalshi, Hyperliquid, Stocktwits. No API keys
required to run the app; optional push notifications use your own
VAPID keys (see `.gitignore` — secrets are never committed).

## Running your own copy

1. Set `ACCOUNT` and the KV namespace id in `app/deploy.py` to your own
   Cloudflare values, and provide your own `.push_secret` / VAPID keys
   locally (never commit them).
2. `cd app && python3 deploy.py --build` builds `worker.js`;
   `python3 deploy.py` deploys to your Workers account.

## License

All rights reserved — see `LICENSE`. (License choice pending maintainer
decision: MIT vs. proprietary.)
