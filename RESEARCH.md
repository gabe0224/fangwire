# Research — Crypto Social-Convergence + Fundamentals Signal Engine
*Compiled 2026-12-26. Prices checked against vendor pages as reported in Dec 2026 roundups; re-verify before paying anyone.*

## The honest headline first
- Peer-reviewed work finds social sentiment has a **statistically significant but tiny** relationship with BTC returns at frequencies **up to 15 minutes**, concentrated around bubble periods, and that after transaction costs it was **not economically profitable** to trade on (StockTwits, ~1M messages, 2017–2019). At lower frequencies the relation disappears.
- A larger study (~90M mentions, 267 coins) finds social-media sentiment predicts individual coin returns and leads news sentiment; the predictive part is "exuberance" — sentiment not explained by fundamental events. That's mostly a daily-horizon result, not a 15-minute one.
- Twitter-sentiment studies find predictive power for some coins (BTC, BCH, LTC via polarity; EOS/TRON via bullishness ratio; tweet *volume* only for LTC/XRP), and 1–14% of crypto tweets were bots.
- **Translation for us:** an edge, if it exists, is small, fast-decaying, and easily eaten by Kalshi's spread + fees (taker fee ≈ 0.07 × P × (1−P) per contract = 1.75¢ at 50¢). Our own history says the same: past mismatch scans won 26.1% (Kalshi) / 18.2% (Polymarket) of decided flags vs a >70% bar. This algo is a hypothesis to paper-test, not a money printer. No win rate is promised.

## (a) Similar products — what they do, what to borrow, what they cost

| Product | What it does | Borrow this idea | Access reality (Dec 2026) |
|---|---|---|---|
| **LunarCrush** | Per-coin Galaxy Score + AltRank blending social volume, engagement, sentiment, price across X/Reddit/TikTok/YouTube/IG/news; creator tracking | Composite score design; **social dominance** (coin's share of all crypto chatter) and mention-velocity vs baseline; weighting by creator reach | API: docs list a free row (10 req/min) but pricing page starts at **$90/mo** Light (2,000 req/day), $300 Medium, $900 Heavy; $5/day passes exist |
| **Santiment** | Social volume/dominance + weighted sentiment by platform (X, Reddit, Telegram, 4chan, BTCtalk, YouTube) joined with on-chain + dev activity | **Weighted sentiment** (volume × tone), per-platform series, checking chatter against wallet activity; divergence alerts (price up, social down) | Free 1,000 calls/mo but sentiment **30 days late**; Pro $49/mo still lagged; **live data starts $249/mo** (Max) |
| **The Tie** | Institutional sentiment/attention data from X + news, event detection | Event/keyword clustering; separating "attention spike" from "sentiment shift" | Enterprise/custom pricing; not retail-accessible |
| **Augmento** | Bullish/bearish sentiment indices from X/Reddit/Bitcointalk with topic breakdowns | Topic-level sentiment (e.g. "ETF", "hack", "listing") instead of one blob score | Historically API-key tiers; verify current status before relying on it |
| **Adanos / SentiStream** | Cheaper sentiment-score APIs | Proof a score feed can be had for ~$29/mo | $29/mo hobby (non-commercial); commercial ~$299/mo |
| **TradingView Ideas / social** | Human chart ideas, follower counts, "mind" streams; Pine Script indicators + alerts | Indicator combos (below); ideas as a *slow* sentiment check — **no public API** for ideas/social feed, so it's manual-only | No API; scraping violates ToS. Use for research, not as a data pipe |
| **X (Twitter) cashtag stream** | Raw posts matching $BTC etc. via Filtered Stream | Raw-post access = we control keyword convergence, bot filtering, author weighting ourselves | **Pay-per-use: $0.005/post read**, no free tier, 3M reads/mo cap, ~4–5s P99 latency. 1,000 posts/day ≈ $150/mo; tight rules (cashtags + finance terms, min followers) can cut volume a lot. $20 starter credits after adding a card |
| **Kalshi / Polymarket odds** | Market-implied probability for the exact 15m/1h window | **The most important signal of all: the price we'd have to beat.** Edge = our model probability − market probability − fees. Also order-book imbalance/tape as microstructure signal | Kalshi market data REST is **public, no key** (verified live in prototype). WebSocket needs a signed API key (free to create in account settings; the maintainer would create it — never share the private key in chat). Polymarket has public APIs too |

**Key borrowings baked into the design:** Galaxy-Score-style composite; social dominance + velocity-vs-baseline (not raw counts); weighted sentiment; divergence detection (social vs chart disagreement = dampen, agreement = boost); Kalshi odds as the benchmark to beat, not just a place to bet.

## (b) Accuracy ideas — indicators & sentiment methods for 15m/1h

**Chart fundamentals (TradingView/community consensus):**
- Working principle: **one trend + one oscillator + volume**. More indicators ≠ more accuracy; they mostly re-measure the same candles.
- Trend: **EMA 9/21** (scalping/day-trading standard); EMA20/50 on 15m as slower filter; price above EMA9 > EMA21 = long-only bias.
- Momentum: **RSI(14)** on 15m (9–14 period range cited; >70/<30 = exhaustion filter, not auto-reverse); **MACD histogram sign + slope** (standard 12/26/9 is slow; faster 5/13/8 used for scalping).
- Session context: **VWAP** (resets 00:00 UTC in crypto) — above/below VWAP is an institutional bias line; break + retest is a classic entry.
- Volume: **volume z-score / relative volume** confirms moves; volume is the one non-lagging input. Taker-buy ratio (aggressive buyers' share) from Binance klines is a free order-flow proxy.
- Derivatives: **funding rate** (crowded-long fade / negative-funding squeeze fuel), **open interest change** (new money vs short covering), long/short ratios, liquidation cascades. Binance futures API is **geo-blocked from our host** (verified); Hyperliquid's public info API gives funding + OI free, no key (verified, used in prototype).
- Order-book imbalance (bid vs ask depth near touch) — real but needs websocket streaming to matter at 15m; Phase 2.
- ATR for volatility regime: in dead holiday tape, widen thresholds / sit out. Most 15m windows are noise; **NO TRADE is a feature**.

**Social convergence methods:**
- **Keyword co-occurrence:** coin term + directional term in same post (what the maintainer asked for); count *independent authors*, not posts — 30 accounts saying "breakout" ≠ 1 account posting 30 times.
- **Velocity vs baseline:** mentions in last 15m vs trailing 24h average for that coin (LunarCrush/Santiment style). A spike matters; a constant hum doesn't.
- **Author weighting:** log(followers), dampened; known-quality accounts upweighted, new/low-follower accounts downweighted.
- **Bot filtering:** duplicate-text removal, repeat-author caps, (1–14% of crypto tweets are bots per research). Paid feeds do some of this; raw X stream leaves it to us.
- **Time decay:** half-life ~30–60 min for 15m/1h horizons; yesterday's hype is worthless.
- **Sentiment scoring:** lexicon (fast, transparent, what prototype uses) → later, a small ML/LLM classifier for sarcasm/context if paper results justify cost. Lexicon misses negation ("not bullish") — known limitation.
- **Agreement logic:** social + chart aligned = stronger signal; social euphoric while chart rolls over = distribution warning, dampen or fade. This comparison is the core of the maintainer's idea and the least-crowded part.

## (c) Speed / real-time architecture

**Data latency reality:** price data can be sub-second free (Binance websocket, no key, up to 1,024 streams/connection). Social data is the bottleneck: X filtered stream ~4–5s P99 even when paid; LunarCrush/Santiment are REST polling (seconds-to-minutes). For 15m windows, polling every 30–60s loses almost nothing vs streaming — the candle is 900 seconds long. **Speed is not our constraint; signal quality is.**

| Option | How it works | Latency | Cost | Verdict |
|---|---|---|---|---|
| **Phase 1: local/VM Python, REST polling** (built) | Poll Binance klines + Hyperliquid + Kalshi every 30–60s; social from file/feed | ~1–5s data age | **$0** | Right for paper-testing |
| **Cloudflare Workers + Cron + Durable Objects** | Cron trigger (min 1/min) runs scan; Durable Object holds state/websocket to dashboard; D1/KV for paper log | 1-min scan cadence; dashboard push via hibernating websockets | Free tier: 100k req/day, 13k GB-s/day, 5 cron triggers — enough for 1 scan/min. Paid $5/mo removes ceilings. **Caveat:** a Durable Object holding an *outbound* websocket awake bills duration 24/7 (~$13/mo per always-on object at 128MB); use cron polling + hibernation API instead | Best Phase 2 if the maintainer wants an always-on app/dashboard |
| **Small VPS** (e.g. $5–6/mo) | Python service, true websockets to Binance/Kalshi/X, SQLite log | Sub-second | ~$5–6/mo + maintenance | Best if we ever need real streaming (order-book imbalance, tape) |
| This VM + cron | Same as Phase 1, scheduled | 1-min cadence | $0 | Fine for paper log; not a public app |

**Kalshi specifics that shape the design:**
- 15m markets (KXBTC15M, KXETH15M, … all 8 of our coins verified live) settle on the **60-second average of CF Benchmarks index before close vs before open** — not Binance spot. Near window-end, distance-from-target dominates; a momentum signal at minute 12 is mostly measuring what's already priced in. Best entry zone is early in the window or on mispricing vs our model.
- Public REST (no key) gives markets/orderbook; websocket (ticker/trade/orderbook_delta/cfbenchmarks_value ~1/sec) needs the maintainer's own signed API key.
- Thursday 3–5am ET maintenance: no 15m windows.

## Sources (selected)
- LunarCrush pricing: https://lunarcrush.com/pricing ; sentiment API comparisons (Dec 2026): https://weirapp.io/blog/crypto-sentiment-api , https://adanos.com/insights/blog/best-crypto-sentiment-apis-2026/
- X API pricing: https://weirapp.io/blog/x-api-pricing-2026 (pay-per-use $0.005/post, checked 18 Dec 2026)
- Kalshi API/websocket docs: https://docs.kalshi.com/websockets/websocket-connection ; 15m market mechanics: https://blog.predictefy.com/kalshi-15-minute-bitcoin-bot
- Binance public data: https://cryptomarkets.tools/tools/binance-api (free, unkeyed; data-api.binance.vision)
- Cloudflare Durable Objects pricing: https://developers.cloudflare.com/durable-objects/platform/pricing/
- Sentiment research: https://www.sciencedirect.com/science/article/abs/pii/S1544612319314199 (StockTwits, ≤15m, not profitable after costs); https://westernfinance-portal.org/viewpaper?n=942144 (90M mentions, social > news); https://www.sciencedirect.com/science/article/abs/pii/S104244312030072X (Twitter polarity, bot share)
- Indicator combos: https://tradegid.com/en/tradingview/indicators/ ; https://secret-terminal.com/en/blog/scalping-indicators-top-7-that-work-en ; https://blog.scalping-algo.com/blog/15-minute-scalping

## (d) Shadow-signal research sweep (2026-12-26)
Full ranked sweep behind DESIGN.md's shadow registry. Brutal headline: almost nothing predicts 15m direction enough to clear Kalshi's toll (breakeven 52.75% at a 51¢ ask; best-documented effects ~51–54% favourable). The two things that change the math aren't direction signals: **(1) pricing the contract correctly** (distance-to-strike/vol/time + final-60s averaging lock-in + tie/rounding tilt on low-priced coins) to detect stale quotes, and **(2) maker-vs-taker economics** (resting maker orders free/quarter-fee on most series; takers lost −28.7% avg in GWU 2026 rebuild vs makers −5.6%; adverse selection is the catch — shadow-log hypothetical fills first).
- **Mean reversion:** arXiv Aug 2026 (183 Binance pairs, OOS, stable since 2021): 15m reversal significant in 90% of pairs, gross edge peaks 1.3bp vs ~5bp spot costs — untradable in spot, but Kalshi binary fixed payout fits a sign-only effect *if* the ask at window open hasn't leaned against the prior candle. Concentrates after aggressive taker flow.
- **Volatility gating:** HAR/realized-vol clustering is peer-reviewed and forecastable; time-of-day vol is a 2× effect (14:00 UTC ~0.65% vs 04:00 ~0.32% hourly BTC move) while direction-by-hour is noise (0/144 hour-years positive after costs). Macro calendar = vol gate, not direction.
- **Favorite–longshot:** GWU WP 2026-001 (300k+ Kalshi contracts): <10¢ contracts lose >60% after fees; favorites' edge mostly closing-day artifact, −1.86% after fees 24h out in rebuild. Use as longshot veto + ask-bucket calibration log.
- **Kalshi vs Polymarket:** median fresh gap 0.78¢; pair-arb after fees in 2% of readings, 78% vanish before execution; settlements disagree 0.94% of windows (24.7% when move <1bp; BRTI ≠ Chainlink; XRP ties notable). Independent fair-value witness only.
- **Order-book imbalance:** t=21.4 next-5m in vendor-conflicted perp study; rank-IC decays +0.113 (1m) → +0.024 (15m) → +0.011 (60m). Needs websocket averaging to matter; snapshot = shadow only.
- **ΔOI:** hourly %ΔOI → lower returns t=−8.7 (same vendor paper; classic price×OI boxes are coin flips). Cheap to log from Hyperliquid.
- **Liquidations:** OKX public filled-liquidation REST/WS is free; Hyperliquid positions are public on-chain (real liq prices vs modelled heatmaps). Cascades are coincident forced flow — vol/NO-TRADE flag + post-cascade fade conditioner, shadow only.
- **BTC spillover:** contemporaneous corr ~0.77, 1h lead corr ~0.006, no robust Granger lead for liquid coins. Conditioning/veto form only.
- **Document/reject:** funding extremes (daily, sign flips), L/S crowding (24h effect, next-hour wrong sign), perp-spot basis (1–5s only), VPIN (jump magnitude, not direction), VWAP reversion (mechanical tests lose), options skew (daily, attenuating post-ETF), Coinbase premium (98% USDT noise), stablecoin flows (2017–23 result, decayed, no free real-time), whale transfers (intent unknowable), news headlines (single headline → nothing; daily index → next day).

## (e) Deep sweep 2026-12-26 (RESEARCH_DEEP_DIVE.md)
Academic + practitioner/quant/GitHub + Telegram/Discord/X public sweep: no directional 15m signal plausibly clears Kalshi fees; practitioner edge dies on fill selection/staleness; models lose to naive mid; paid communities disclose no verifiable method (paywalled/invite-only, not accessed); whale copying contradicted. Implemented shadow: settlement_prob_har (HAR/Parkinson+TWAP), calibration_shrink toward mid, fade_clv, rti_dispersion, tie_rounding, spread_lifecycle, CLV grader. All 8 series fee_type=quadratic mult 1 verified live (maker free). Next decisive test: paper-forward Brier/CLV vs Kalshi mid.


## Cross-venue mismatch value (2026-12-26)
the maintainer asked to feature Polymarket price diff on every tile, compare
other top prediction markets, and add a mismatch value to the algo.
Integrated keyless same-window 15m venues: Polymarket global (8/8),
Polymarket US BBO (7/8, no NEAR), Limitless orderbook (BTC/ETH, crossed
books gated out). Rejected/incomparable: Myriad/Manifold (no 15m series;
Manifold play money), Predict.fun (API key), Opinion (hourly shortest),
Azuro/Overtime/SX (sports), PredictIt (politics), Robinhood/Coinbase
(route to Kalshi, no public API). Full table: SOURCE_SHOOTOUT.md.
`xvenue_mismatch_v2` is shadow-only; promotion needs ≥200 paper calls
≥55% after fees. Prior evidence: median fresh Kalshi-Polymarket gap
0.78¢, arb ~0 after fees at human latency — expect the value to mostly
measure basis/noise until paper grading proves otherwise.
