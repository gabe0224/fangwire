# Crypto Signal Algo — Phase 1 Prototype

Read-only 15-minute / 1-hour momentum signals for **BTC, ETH, SOL, HYPE, XRP, NEAR, BNB, ZEC**,
combining chart fundamentals with social-media keyword convergence. Built for the maintainer's
Kalshi 15-min/hourly focus. **It places no orders, ever.** the maintainer taps every trade himself.

## Run it
```bash
cd ~/workspace/crypto-signal-algo
python3 signal_engine.py            # one scan: prints BUY UP / BUY DOWN / SIT OUT per coin + reasons, logs to paper_log.jsonl
python3 signal_engine.py --no-log   # scan only, don't log
python3 signal_engine.py --score    # grade real paper-log calls vs their 15m window close
python3 signal_engine.py --social my_posts.json   # use a different social posts file
python3 signal_engine.py --no-log --no-baseline   # test run (sample feed): don't pollute paper log/baseline
python3 signal_engine.py --no-buzz                # skip engine-direct buzz sources
python3 signal_engine.py --compact                # biggest disagreement + signal cards + MISMATCHES (quick read)
python3 buzz_sources.py                           # test buzz sources standalone
python3 buzz.py                                   # unusual-buzz self-tests (synthetic)
python3 backtest.py --offline                     # rerun indicator backtest from cached klines
python3 make_sample_feed.py                       # regenerate the labeled SAMPLE feed with fresh timestamps
python3 free_feeds.py                             # check the free context feeds (Fear & Greed, CoinGecko trending)
```
Needs Python 3.8+; uses `requests` if installed, else stdlib. No API keys. $0.

## What it does
- **Prices/fundamentals:** live 15m + 1h klines from Binance's free public data host.
  EMA9/21 trend, MACD histogram + slope, RSI(14), VWAP position, volume z-score,
  last-4-candle return, taker-buy flow → per-timeframe score in [−1, +1].
- **Derivatives:** funding rate + open interest from Hyperliquid's free public API
  (Binance futures is geo-blocked from this host). Crowded funding tilts the score.
- **Social keyword convergence (`keywords.py`):** the maintainer's design — automatically
  check each coin against a fixed keyword set and count hits. Per coin: identifier
  terms (name/ticker/cashtag; bare "near"/"hype"/"sol" need crypto context) plus
  three buckets — bullish (breakout, moon, accumulation, ETF inflow, short squeeze…),
  bearish (dump, crash, rug, liquidation, capitulation, exit scam…), high-arousal
  neutral (whale alert, unlock, listing, upgrade…; amplifies, never directs).
  Negation flips hits ("not bullish" counts bearish at 70%). Every hit is weighted
  by term strength × recency decay (45-min half-life) × log engagement × author
  reach, with copy-paste dedupe and repeat-author dampening — convergence means
  *independent authors* (strength saturates ~25). Mention velocity vs a rolling
  baseline (`social_baseline.json`) boosts/dampens. Output shows raw hit counts
  per bucket so the evidence is visible, not a black box.
- **Social input pipeline:** the engine cannot call Muse's social search itself.
  Muse searches the maintainer's connected Instagram/Facebook/Threads **read-only**
  (viewing only — no posting/liking/messaging) plus forums/web, and writes
  `social_feed.json` following `SCAN_PLAYBOOK.md`. Schema:
  `{"generated_at": epoch, "source": "...", "posts": [{"author", "platform",
  "ts" (epoch s), "text", "likes", "comments", "followers", "url"}]}`
  (likes/comments/followers/url optional). Default feed is `social_feed.json`
  if present, else the labeled sample. Search results are a ranked *sample*
  of conversation, not a firehose.
- **Free context feeds (`free_feeds.py`, verified working 2026-12-26):**
  Alternative.me Fear & Greed + CoinGecko trending, plus (second hunt)
  OKX long/short account ratio per coin (also paper-logged), Deribit
  BTC/ETH DVOL + BTC put/call, DeFiLlama stablecoin totals/flows,
  mempool.space BTC fees, and a CoinCodex BTC price cross-check
  (CoinCodex is price-only, no sentiment). All printed as context, not
  scored. Unusual Whales ($375/mo for crypto endpoints) and Whale Alert
  (no free API) were evaluated and rejected — see SOURCE_SHOOTOUT.md.
- **Unusual buzz (`buzz_sources.py` + `buzz.py`, SOURCE_SHOOTOUT.md):** every scan
  the engine auto-pulls Stocktwits (posts join the keyword scorer), 4chan /biz/,
  and Hacker News keyword volumes — the sources that actually worked keyless in
  live testing. Google Trends (429), DuckDuckGo (CAPTCHA), Bing counts (useless),
  and every keyless Reddit route (404/login wall/403; archives down or
  agent-blocked) were tested and rejected — see SOURCE_SHOOTOUT.md, including
  the one Reddit decision for the maintainer. Per coin, volume vs rolling baseline
  robust z-score: watch z≥2, spike z≥3. Spike with a directional crowd split
  amplifies the social score (cap ×1.30); spike with no split is a volatility
  warning that widens the SIT OUT zone (threshold 0.22→up to 0.35). Cold start:
  <3 scans no flag, 3–7 velocity-ratio watch, ≥8 full z.
- **Chart backtest (`backtest.py`, BACKTEST.md):** 90 days, 8 coins, out-of-sample
  test set. Honest result: the momentum composite is ~49% (coin flip); only
  mean-reversion fades at extremes (Bollinger %B, RSI) beat 52–53%, and even
  those straddle Kalshi breakeven after fees/spread. Fundamentals weights were
  therefore left unchanged; a v2 hypothesis is registered in BACKTEST.md for
  multi-regime + paper A/B validation before any change.
- **Combine:** 35% fundamentals-15m + 25% fundamentals-1h + 25% social + 15% derivatives;
  ×1.15 if social and chart agree, ×0.80 if they disagree. Score ≥ +0.22 → `BUY UP — COIN`,
  ≤ −0.22 → `BUY DOWN — COIN`, else `SIT OUT`.
- **Kalshi context:** shows the live Kalshi 15-min market YES bid/ask/mid per coin
  (public API, no key) so a call can be judged against what's already priced in.
- **Model vs market + reliability:** every scan ranks all 9 coins by
  disagreement pts = model probability % (logistic calibration, score 0.22 → ~55%, **unproven**)
  minus Kalshi mid %; **MODEL≠MARKET** flagged at ≥ +3pts.
  Same-window Polymarket 15m mids shown as context (keyless Gamma API). Every
  signal carries a **reliability score 0–10** (strength, social/chart agreement,
  buzz status, data completeness, market quality) **full 0–10** until the
  accuracy bar clears. Output leads with compact
  3-line signal cards (`--compact` for biggest disagreement + cards +
  MISMATCHES); the card is the
  future app component spec — no app built yet, hosting needs the maintainer's approval.
  Paper log records model_prob/disagreement/reliability (legacy field names); `--score` grades by
  reliability tier and model-vs-market disagreement flag. Accuracy first: hit rate/Brier/calibration lead the readout.
- **Biggest disagreement + mismatches:** single biggest model-vs-market
  disagreement each 15m gets a popup in the app / headline block in engine
  output (sane, non-expiring books only); MISMATCHES board/list shows every
  disagreement biggest-first
  (model vs market all 9 ranked, Kalshi vs Polymarket, social vs chart,
  momentum vs call, shadow vs call, settlement vs price, crowding/funding).
  Paper log rows carry a `best_edge` flag.
- **Rollover listing delay (2026-12-26):** Kalshi takes ~1 min after each 15m
  boundary to list new contracts. First 90s (`ROLLOVER_GRACE_SEC`): missing/thin
  books are a calm "listing…" state — no disagreement flags/ranking until a
  sane two-sided book exists (spread ≤20¢), reliability not dragged, app re-polls
  every 12s. Reads in the first 2 minutes are tagged "(early window)" and
  paper-logged separately (`window_age_sec`/`early_window`/`kalshi_status`);
  `--score` splits early vs mid-window disagreement flags.
- **Paper log:** every real scan appends to `paper_log.jsonl`; `--score` grades each
  decided call against its own Kalshi 15m window close (Coinbase candle
  open→close since the maintainer's 2026-12-28 switch, Binance fallback only and
  labeled; direction only, not 60s BRTI settlement — neither source exact),
  leading with accuracy (hit rate/Brier/calibration) and
  reliability/disagreement/shadow splits. No fee/P&L readout. Sample/quarantined rows never count toward
  grading or the 200-call proof: the 2026-12-26 sample-test rows are preserved in
  `paper_log_sample_quarantine.jsonl`, sample feeds force `--no-log --no-baseline`,
  and the grader skips any tagged/sample-source row. Unclosed windows = pending,
  missing candles = ungraded. Grader dedupes by coin+window at grade time only
  (log untouched; most complete row wins, earliest breaks ties) and splits
  BUY UP vs BUY DOWN for core + shadow voices (fade, trade model, AllAboutAI,
  AI-enhanced, shift_watch). ⚡ `shift_watch` shadow flag (2026-12-28): UP-only
  against-crowd momentum-shift setup — core not BUY UP + (AI-enhanced correction
  ≥+2¢ & fade>0) and/or (fade>0 & negative funding); both = strong. Zero scoring
  weight, paper-logged, accuracy bar ≥200 flagged, significantly >50% (DESIGN.md).
  Grader fetches are bulk + cached (`grader_cache.json`: closed-window candles
  bulk-fetched per coin, Coinbase→Binance fallback with the 418/429 breaker), so
  `--score` runs in ~27s cold / <1s warm at ~770 log rows instead of stalling
  on sequential per-window fetches. Grading logic unchanged; synthetic tests
  in `test_grader_cache.py`.

## What it does NOT do / limitations (plainly)
- **No live social firehose.** There is no free real-time social API. The feed is
  Muse searching the maintainer's connected accounts read-only + forums/web per
  `SCAN_PLAYBOOK.md` and writing `social_feed.json` — a ranked sample, refreshed
  per scan, not a stream. `sample_social_feed.json` is fabricated, labeled test
  data. Coins with no posts show "social: NO DATA" and their social weight moves
  to fundamentals. Paid options if ever wanted: X filtered stream $0.005/post
  (est. $45–150/mo), LunarCrush $90/mo, Santiment live $249/mo. See RESEARCH.md.
- **No proven edge.** Research finds social sentiment's predictive effect at ≤15m is
  small and was not profitable after costs in published tests. Our past mismatch scans
  won 26.1%/18.2%. This prototype exists to paper-test honestly — see the success bar
  and kill criterion in DESIGN.md. Do not bet real money on its calls until the paper
  log clears the accuracy bar (≥200 decided, hit rate significantly >50%,
  beating the market mid directionally). the maintainer 2026-12-29: accuracy of
  UP/DOWN resolution only — no fee/P&L framing in grader/app/docs.
- **Direction ≠ Kalshi settlement.** Kalshi 15m settles on a 60-second CF Benchmarks
  index average vs window open. The objective is calling that resolution UP/DOWN
  accurately (hit rate, Brier, calibration).
- **Keyword counting is crude** vs true sentiment: basic negation is handled
  ("not bullish" flips), sarcasm is not ("sure, moon 🙄" scores bullish).
  Bots that vary text and author names can still inflate counts; dampening
  helps, doesn't solve.
- REST polling, not streaming: data is seconds old, which is fine for 15m candles.
  Order-book imbalance and tape signals need websockets (Phase 2, DESIGN.md).
- `--score` grades vs Coinbase window open→close (2026-12-28 switch;
  Binance fallback only, labeled), not Kalshi's 60s BRTI settlement —
  neither exchange candle is the CF Benchmarks settlement; CLV remains
  entry ask vs Kalshi's own T-60s mid. Compare readouts like-with-like
  from 2026-12-28 (Coinbase basis).

## Files
- `signal_engine.py` — the engine (fundamentals, composite, Kalshi context, paper log)
- `keywords.py` — keyword sets, hit counter, convergence scoring, velocity baseline
- `buzz_sources.py` — engine-direct buzz sources that verified working (Stocktwits, /biz/, HN, Wikipedia)
- `buzz.py` — unusual-buzz anomaly detection (robust z vs baseline, spike handling)
- `SOURCE_SHOOTOUT.md` — every candidate source tested live, ranked, Reddit deep-dive + decision
- `backtest.py` + `BACKTEST.md` + `kline_cache/` — indicator backtest, results, cached klines
- `free_feeds.py` — verified-free context feeds (Fear & Greed, CoinGecko trending)
- `SCAN_PLAYBOOK.md` — exact repeatable scan procedure Muse follows
- `social_feed.json` — written by Muse per scan (read-only account search + web)
- `sample_social_feed.json` + `make_sample_feed.py` — labeled SAMPLE test feed
- `social_baseline.json` — rolling mention-velocity baseline (created on first real scan)
- `paper_log.jsonl` — logged real signals (created on first run)
- `grader_cache.json` — grader cache (closed-window candles + CLV mids; safe to delete, refetches)
- `test_grader_cache.py` — synthetic grader bulk/cache tests (no network)
- `paper_log_sample_quarantine.jsonl` — quarantined sample-test rows, never graded
- `RESEARCH.md` — similar products, accuracy ideas, architecture/costs, sources
- `DESIGN.md` — scoring model, thresholds, paper-test plan, phased build, kill criterion


## Shadow signals (experimental, 2026-12-26)
`shadow.py` computes theorized accuracy improvements every scan —
settlement fair-value model (distance-to-strike/vol/time vs Kalshi
ask), mean-reversion + prior-candle fades, vol-regime gate, crowding
extremes, BTC spillover, Kalshi-vs-Polymarket gap, Coinbase book
imbalance, OKX liquidation cascades, VWAP reversion, exhaustion flag,
funding extremes, longshot veto, session label. **None of it changes
the live score/reliability/edge.** Shown in verbose output and the
app's tap-to-expand detail (🧪 Experimental), logged to
`paper_log.jsonl`, graded by `--score`. Registry, evidence, and
promotion criteria (accuracy bar: ≥200 decided, significantly >50% + beat-the-mid):
DESIGN.md. Backtest: `shadow_backtest.py` / SHADOW_BACKTEST.md.


## Cross-venue prices + mismatch value (2026-12-26)
Every tile/card shows a venue strip: Kalshi BUY YES/NO ask vs
Polymarket / Polymarket US / Limitless UP prices for the same 15m
window, Δ gap vs venue consensus, and the 🧪 cross-venue mismatch
value (`xvenue_mismatch_v2`, shadow/paper-tested, not in score or
reliability). App data: `/api/venues` (separate request to respect the
50-subrequest free cap). Venue hunt verdicts: SOURCE_SHOOTOUT.md.

## AI second voices (2026-12-27)
the maintainer: AI complements our algo. CryptoBERT social scorer
(`ai_sentiment.py`, ONNX INT8 local, MIT model) + LightGBM past-5
challenger (`lgbm_5w`) run as shadow second voices: agreement =
confidence display, disagreement = caution, zero score weight,
paper-logged head-to-head vs keyword/ridge. One command:
`./run_scan.sh` (setup: venv + `requirements-ai.txt` +
`ai_setup.py`; `--no-ai` = keyword only). Research, evidence,
rejects: AI_PROJECTS_RESEARCH.md.
