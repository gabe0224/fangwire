# Design — Crypto Signal Engine (15m/1h, Kalshi focus)
*Draft for the maintainer's approval. Nothing here is deployed, nothing costs money, no orders are placed. the maintainer taps every trade himself.*

## Ground rules (non-negotiable)
1. **Read-only signals.** No order placement on Kalshi/Polymarket/anywhere, ever, in this design. Output is a call + reasons; the maintainer decides and taps.
2. **Alert format:** first line `BUY UP — <COIN>` or `BUY DOWN — <COIN>` (the maintainer's format), plus `SIT OUT — <COIN>` when there's no edge. Sitting out is a valid, frequent answer.
3. **Drafts first:** hosting/deploy and any paid data need the maintainer's explicit approval with costs shown first. Phase 1 is $0.
4. **Paper before money.** Every signal is logged and scored. We do not trust it until the log says so (see kill criterion).
5. Context: the maintainer stopped automated market scans 2026-11-24 ("unless i ask"). This build is his explicit 2026-12-26 request. It does not restart any old scan/alert cron; if he wants recurring alerts, that's a separate yes.

## Wording convention (the maintainer, 2026-12-26)

Contract side is always verb-first **BUY YES / BUY NO** ("BUY NO at 49¢") in every user-visible string — app ACTION lines/cards/BEST EDGE/focus/mismatches and engine scan output. Never "NO buy", "buying NO", or bare "NO at 49¢". Direction headlines stay BUY UP / BUY DOWN. The no-call state is **SIT OUT** (the maintainer, 2026-12-26: "sit it out is clearer"; renamed from the old label). New paper-log rows record `call: "SIT OUT"`; the grader also accepts legacy rows with the old value so history stays gradeable.

## Coins
BTC, ETH, SOL, XRP, DOGE, HYPE, NEAR, BNB, ZEC — 9 coins (DOGE added 2026-12-27 at the maintainer's request; KXDOGE15M verified live, quadratic fee ×1, plus Coinbase DOGE-USD, Stocktwits DOGE.X, Hyperliquid/OKX DOGE perps, Polymarket global + US DOGE 15m). Original 8 verified 2026-12-26.

## Data sources actually accessible to us
| Feed | Source | Cost | Status |
|---|---|---|---|
| 15m/1h klines, volume, taker-buy flow | Binance `data-api.binance.vision` REST (websocket later) | $0, no key | ✅ Working in prototype |
| Funding rate + open interest | Hyperliquid public info API | $0, no key | ✅ Working (Binance futures is geo-blocked from our host) |
| Kalshi 15m odds/orderbook | Kalshi public REST | $0, no key | ✅ Working. Websocket needs the maintainer's own API key (free; he creates it, never shares private key in chat) |
| Social keyword convergence | Muse searches the maintainer's connected Instagram/Facebook/Threads **read-only** (viewing only, no posting/liking/messaging) + forums/web, writes `social_feed.json` per SCAN_PLAYBOOK.md; `keywords.py` counts/scores | $0 | ✅ Built 2026-12-26 (the maintainer's direction). Ranked search sample, not a firehose; refreshed per scan |
| Fear & Greed / CoinGecko trending | Alternative.me + CoinGecko keyless APIs | $0, no key | ✅ Verified working 2026-12-26; context only, not scored |
| OKX long/short ratio, Deribit DVOL+put/call, DeFiLlama stablecoins, mempool.space, CoinCodex BTC cross-check | Keyless public APIs via free_feeds.py (cached, failure-isolated) | $0, no key | ✅ Verified live 2026-12-26 (second hunt, SOURCE_SHOOTOUT.md). Context only, weights unchanged; OKX L/S paper-logged (`okx_ls_ratio`) for v2 crowding evaluation. CoinCodex has no sentiment/prediction fields — price cross-check only |
| Unusual Whales / Whale Alert | — | $375/mo / $29.95/mo | ❌ Rejected 2026-12-26: UW is US options flow, crypto endpoints gated to API Advanced $375/mo, no free API; Whale Alert has no free API tier (Alerts API $29.95/mo). Not signed up |
| Buzz volumes + Stocktwits posts | Engine-direct: Stocktwits (all 8 coins, newest ~1m old for BTC; thin for HYPE/BNB/NEAR/ZEC), 4chan /biz/ catalog, HN Algolia counts, Wikipedia pageviews (daily, context) via `buzz_sources.collect_buzz()` | $0, no key | ✅ Tested live 2026-12-26, ranked in SOURCE_SHOOTOUT.md. Stocktwits posts join the keyword scorer; volumes feed unusual-buzz detection (`buzz.py`). Cached, failure-isolated, ≤~17 req/scan |
| Google Trends / DuckDuckGo / Bing counts | — | — | ❌ Tested 2026-12-26: Trends HTTP 429 on first request (also relative 0–100, hourly only on short ranges, unofficial); DDG bot CAPTCHA; Bing counts identical with/without time filter (useless). Not used |
| Reddit | Official API only, if the maintainer already has an approved app | $0 if approved | ❌ No keyless route works (RSS 404, old.reddit login wall, .json 403); Arctic Shift down since 2026-12-17, PullPush 429s agents; secondary sources say new public API requests stopped 2026-10-31. **Decision for the maintainer:** check reddit.com/prefs/apps for an existing approved app (creds via secure vault only) or skip Reddit — stack works without it. Feed design ready in SOURCE_SHOOTOUT.md. CryptoPanic also 403. Not used |
| Paid social firehose (optional) | X stream $0.005/post (~$45–150/mo); LunarCrush $90/mo; Santiment live $249/mo | paid | Only if the maintainer approves; not needed for paper test |
| TradingView | Charts/ideas/forums = keyword & idea source via search results into `social_feed.json` | $0 | No public API exists. Engine replicates TradingView-style indicators (EMA/RSI/MACD/VWAP) from Binance klines |

## Scoring model
Per coin, per scan, score ∈ [−1, +1]:

```
score = 0.35·fundamentals_15m + 0.25·fundamentals_1h
      + 0.25·social_convergence + 0.15·derivatives
then ×1.15 if social & 15m chart agree, ×0.80 if they disagree
```
If social data is absent, its 0.25 is redistributed to fundamentals (0.15→15m, 0.10→1h) and the output says "NO DATA" — never silently faked.

**Fundamentals sub-score** (each timeframe): EMA9/21 trend 30% · MACD histogram sign+slope 20% · RSI(14) momentum-zone/exhaustion 15% · VWAP position 15% · last-4-candle return × volume-z confirmation 10% · taker-buy flow 10%.

**Social keyword-convergence sub-score** (`keywords.py`, the maintainer's 2026-12-26 design: automatically check each coin against a fixed keyword set, count hits, weight into the algo):
- Per coin, identifier terms (name/ticker/cashtag/nicknames; ambiguous bare words "near"/"hype"/"sol" require crypto context in the post) gate three buckets: **bullish** (~55 terms: breakout, moon, pump, accumulation, buy the dip, ATH, ETF inflow, short squeeze…), **bearish** (~55: dump, crash, rug, liquidation, breakdown, capitulation, exit scam…), **high-arousal neutral** (~30: whale alert, unlock, listing, upgrade, hack… — amplifies magnitude, never direction).
- Term weights: 1.0 strong ("breakout", "capitulation"), 0.6–0.9 medium, 0.3–0.5 weak/slang ("green", "buy", "lfg"). Longest-match wins ("rug pull" ≠ "rug"+"pull").
- Negation: a negation word within 3 tokens before a term in the same clause flips it to the opposite bucket at 0.7× weight ("not bullish", "no breakout"). Sarcasm is not handled — stated limitation.
- Per-hit weight = term weight × recency decay (45-min half-life) × engagement (1 + log10(1+likes+comments)/3, capped ×2) × reach (0.7 + log10(followers)/10, capped 1.3) × author dampening (1/√n for an author's nth post on that coin, hard cap 5). Copy-paste duplicates dropped. Convergence = independent authors, not one spammer.
- Formula: `direction = (bull_w − bear_w)/(bull_w + bear_w)`; `strength = log1p(unique_authors)/log1p(25)`; `confidence = min(1, (bull_w+bear_w)/3)` (thin evidence → near 0); `arousal_f = 1 + min(0.30, arousal_w/10)`; `velocity_f = clamp(0.7 + 0.3·mentions/baseline_ema, 0.7, 1.3)` with the baseline EMA (α=0.2/scan) stored in `social_baseline.json`; `social = clamp(direction · (0.35 + 0.65·strength) · confidence · arousal_f · velocity_f)`.
- Raw hit counts per bucket, unique bull/bear authors, top terms, and velocity ratio are printed with every call — the evidence is auditable, not a black box.
- Why these weights: direction dominates; author diversity and evidence volume gate how much we trust it; arousal/velocity are capped ±30% amplifiers because attention spikes precede moves in both directions. All are starting guesses to be judged only by the paper log (one pre-registered retune, per kill criterion).

**Unusual-buzz anomaly layer** (`buzz.py`, the maintainer's 2026-12-26 focus): per coin × per source (Stocktwits, /biz/, HN, social mentions), volume vs rolling baseline history in `buzz_baseline.json` via robust z-score (median/MAD, Poisson-scale fallback); coin z = max source z. **Watch z≥2, spike z≥3**, with absolute floors (volume ≥5 and ≥median+3) so tiny counts can't fake spikes. Spike + directional crowd split ≥0.34 (~2:1 bull/bear weighted hits) → social score amplified ×(1+min(0.30, 0.05+0.10(z−2))), cap ×1.30, sign-preserving. Spike with no directional split → volatility warning: call threshold widens 0.22→up to 0.35 (bigger SIT OUT zone — attention without direction precedes moves both ways). Cold start: <3 scans no flag, 3–7 scans velocity-ratio watch only (labeled), ≥8 scans full z. Buzz level/z/top source logged to paper log every scan.

**Derivatives sub-score:** funding-rate crowding fade (very positive funding → bearish tilt, negative → squeeze fuel), OI shown for context.

**Call thresholds:** score ≥ +0.22 → `BUY UP`; ≤ −0.22 → `BUY DOWN`; else `SIT OUT`. Threshold is a starting guess to be tuned *only* on paper-log evidence, not vibes.

**Model-vs-market check + reliability score (built 2026-12-26; reframed accuracy-only 2026-12-29):** every scan ends with a MODEL vs MARKET section and every signal carries a reliability score 0–10.
- *Model probability:* logistic map score → P(UP), slope k=0.95 (score 0 → 50%, |score| 0.22 → ~55%, |score| 0.5 → ~62%). **Calibration is unproven** — a conservative starting guess the paper log must validate; the momentum composite graded 49.1% out-of-sample, so an "edge" number is a hypothesis, not a fact.
- *Model-vs-market disagreement (the maintainer, 2026-12-29):* disagreement pts = 100·model_prob − 100·Kalshi mid for the model-favored side. **MODEL≠MARKET flag at ≥ +3pts**; all coins ranked by disagreement. No fee/price-advantage framing anywhere — accuracy of UP/DOWN resolution is the objective. Late-window caveat when <10m to close: contract mostly decided vs window open, disagreement read not comparable.
- *Polymarket comparison:* public Gamma API is keyless and reachable (verified 2026-12-26); same-window 15m Up/Down mids shown as context only (different venue/settlement, not the maintainer's market). Window-mismatched odds are suppressed.
- *Reliability 0–10:* base 1 + strength min(3, |score|·6) + agreement (+1.5/−1.0) + buzz (spike/watch directional +1.5/+0.75, undecided −1.0/−0.5, cold-start −0.25) + social sample size (+1.0/+0.5/+0.25, −1.0 no data) + Kalshi market quality (live/spread) − source errors. **Full 0–10 scale** — the old hard cap at 6 was removed per the maintainer 2026-12-29. Reliability is a display rating of signal strength/cleanliness, not a proven win rate; accuracy is tracked separately in the paper log/grader. Components printed in verbose mode.
- *Signal cards:* compact 3-line card per coin (direction icon + call + reliability + disagreement flag; contract/ask/model %/close time CT; plain-words why) — `--compact` for cards + MODEL vs MARKET only, default adds verbose detail. The card is the future app component spec (see Phase 2); no app built/deployed yet, hosting still needs the maintainer's approval.
- *Paper log* now records model_prob_up, edge_cents, edge_side, mispriced, reliability (+raw), polymarket_up_mid; `--score` grades accuracy by reliability tier and disagreement-flag splits (no fee/P&L readout since 2026-12-29). **Grader integrity (fixed 2026-12-26, the maintainer approved):** sample/quarantined rows are excluded from every stat incl. the 200-call proof count — the 2026-12-26 3:21am sample-feed rows live in `paper_log_sample_quarantine.jsonl` (preserved, tagged `sample`/`quarantined`), the grader also skips any in-log sample-source/tagged row, sample feeds force `--no-log --no-baseline` at runtime, and `log_paper` tags sample rows at write time. Each call grades against its own Kalshi 15m window close (Coinbase candle open→close for that window since the maintainer's 2026-12-28 switch; Binance fallback only, labeled in the readout; direction only, not 60s BRTI settlement — Kalshi settles on the CF Benchmarks BRTI 60s average vs strike, which neither exchange candle reproduces exactly), never current price; unclosed windows are pending, missing candles ungraded, exact ties pushes. **Grader dedupe (the maintainer, 2026-12-28):** rows are deduped by coin + window close at grade time only (paper log untouched) — a window scanned twice (2026-12-28 3:04am CT cron + fix-test scan, 9 duplicate rows) counts once in every stat incl. the 200-call proof; the most complete row wins (Kalshi book/reliability/shadow fields), earliest scan breaks ties, and the readout reports duplicates removed + unique windows per coin toward 200. Readout also splits BUY UP vs BUY DOWN (decided, accuracy) for the core call and shadow voices (fade, trade model selective, AllAboutAI selective, AI-enhanced selective, shift_watch flagged), because a bearish stretch can make the proof one-sided (first 231 directional calls were all BUY DOWN). Scoring/logic unchanged. **Grader speed (fixed 2026-12-28):** default `--score` bulk-fetches 15m window candles per coin over only the uncached windows' range (Coinbase first since 2026-12-28, Binance fallback only for windows Coinbase fails/misses, existing 418/429 circuit breaker respected; candle cache keys namespaced `coinbase-primary|…` so pre-switch Binance cache entries are never reused as Coinbase-basis grading, and a cached Binance-fallback candle expires after 6h so Coinbase is retried) and caches closed-window candles + CLV T-60s mids in `grader_cache.json` (both immutable once a window closes; negative results TTL-cached 6h/24h, fetch errors never cached, freshly closed windows not persisted); uncached CLV mids fetch via an 8-worker pool that stops on Kalshi 418/429. Cold run at 773 log rows: 27s (was killed ~5min, CLV stale); warm re-run 0.4s, identical output. Note the 2026-12-28 18:13 CT snapshot (167/318 = 52.5%) was graded on bulk Coinbase candles via the injectable hook while default `--score` stalled; the default Binance-sourced grading of the same 764 rows reads 172/318 = 54.1% — direction grading is source-sensitive at this sample size, so compare like-with-like. **Grader source (the maintainer, 2026-12-28): Coinbase candles are the primary basis from that date** (Binance fallback only, labeled + counted in the readout note); readouts before the switch that were Binance-graded are not directly comparable. Tests: `test_grader_cache.py` (synthetic, no network).
- *Window-rollover listing delay (the maintainer, 2026-12-26: "after the hours it's like a minute delay"):* Kalshi takes ~1 min after each 15m boundary to list new contracts. Constants (engine + app, same names): `ROLLOVER_GRACE_SEC=90`, `EARLY_WINDOW_SEC=120`, `MAX_SANE_SPREAD_CENTS=20`. In the grace period a missing/thin book is a calm **"listing…"** state, not "no market": disagreement flags/ranking stay off until a coin has a sane two-sided book (bid>0, ask<100¢, uncrossed, spread ≤20¢), missing books don't drag reliability (market component 0 instead of −0.5), and the app re-polls every 12s (Worker caches expire in 8–10s for missing/thin books) until all 8 markets are live or grace ends. After grace, missing/thin books are labeled honestly and reliability takes the usual hit. Reads computed in the first 2 minutes carry an **"early window"** tag (fresh strike, book still forming, model-vs-strike roughest then; flag still allowed once the book is sane, visually distinguished in app + cards). Paper log records `window_age_sec`, `early_window`, `kalshi_status`, `book_sane`; `--score` splits early-window vs mid-window disagreement flags.

- *Biggest-disagreement popup + mismatches board (the maintainer, 2026-12-26 tile; 2026-12-27 converted to a dismissible real-time popup — auto-show once per window, ✕/swipe-down exits for that window, 🏆 pill reopens, early reopen only for a different/≥+2pt-bigger disagreement, 15s signals + 30s venues polling while open, Prediction-only, HUD-toggle-respecting):* the single biggest model-vs-market disagreement each 15m window gets the popup in the app (max disagreement among sane, non-expiring books; under +3pts labeled market broadly agrees; early-window tag and listing/expiring states preserved) and a headline block in engine output; paper log rows carry a `best_edge` flag. A MISMATCHES board (app, below SIT OUT, filterable) + engine MISMATCHES list show **every** disagreement biggest-first: model vs Kalshi price (all 8 ranked incl. negative/can't-judge), Kalshi vs Polymarket gap, social vs chart, momentum vs call (app momentum score; engine 8h price-move proxy), shadow consensus vs call, settlement-model vs price, crowding/funding extremes vs direction. Significance = cents for price gaps, scaled units otherwise. Display only — no scoring/reliability change.

- *Stocktwits chatter one-word verdict (the maintainer, 2026-12-26):* per coin + overall **UP / DOWN / FLAT** summarizing Stocktwits keyword majority — split=(bull_w−bear_w)/(bull_w+bear_w) beyond ±0.15 = UP/DOWN else FLAT; thin (<3 keyword authors or <1.0 weighted hits) = FLAT labeled thin. Leading keywords (majority side, top 5 with counts) shown in app feed header/cards/focus/detail and engine cards/verbose/overall line; paper log records `stocktwits_word`, `stocktwits_top_keywords`, `stocktwits_split`, `stocktwits_thin`. Engine computes it Stocktwits-only (`keywords.stocktwits_chatter`, per-symbol stream posts, no cashtag requirement); app mirrors in Worker (`chatterVerdict`). Display only — crowd skews permabull, social score/weights/reliability unchanged.

## Paper-test plan & honest success bar
- Every scan logs to `paper_log.jsonl`: timestamp, coin, price, score, call, sub-scores, agreement, Kalshi odds, social source.
- `signal_engine.py --score` grades each decided call against its own 15m window close (see grader-integrity note above), leading with directional accuracy (hit rate by voice/side/tier, Brier, calibration), reliability-tier/disagreement/early-window splits, and shadow-signal grading vs window direction. No fee/P&L readout (the maintainer 2026-12-29). Phase 2 grading: actual Kalshi settlement (60s BRTI average).
- **Sample size:** minimum 200 decided (non-SIT-OUT) calls per horizon before judging. At ~2–4 calls/scan and scans every 15 min, that's roughly 1–3 weeks.
- **Objective (the maintainer, 2026-12-29): accuracy of UP/DOWN resolution only.** "Don't worry about the fee — ultimately that doesn't have anything to do with how the market resolves." Fee/P&L framing is deleted from grader, app cards/alerts/accuracy monitor, promotion bars, and this objective. Raw asks remain in the paper log as data only. Model-vs-market disagreement (model % − market mid %, MODEL≠MARKET flag ≥+3pts) replaces the old mispriced/edge-after-fees badge; entry timing conditions are setup-strength based (ChartScanAI ENTER 2–5 strength ≥55, LATE 6–9 ≥75; trade model selective |P−50|≥5pts).
- **Success / promotion bar:** ≥200 decided, hit rate significantly >50% (cluster-aware — correlated coins shrink effective n) *and* beating the Kalshi mid directionally (beat-the-mid z over the Bonferroni bar), with Brier/calibration reported. (Supersedes the accuracy bar.)
- **Kill criterion:** if after 200+ decided calls accuracy is not significantly above 50% / does not beat the mid, we stop, publish the numbers to the maintainer, and do not "tune until it works" on the same data (that's overfitting). One pre-registered retune is allowed; a second failure kills it.
- Backtest note: fundamentals can be backtested on free Binance history (data.binance.vision dumps). Social cannot be honestly backtested without paid historical data — anyone claiming a social backtest on free data is curve-fitting. Paper-forward is the honest test.

## Backtest results (2026-12-26, BACKTEST.md) — weights before/after
90 days Binance 15m/1h, all 8 coins, thresholds fixed a priori, headline = last-30% test set only. **Before:** fundamentals weights EMA trend 30 / MACD 20 / RSI 15 / VWAP 15 / return×vol 10 / taker flow 10. **After: unchanged** — evidence does not justify a retune. The momentum-style composite scored **49.1% (15m, n=14,714) / 48.9% (1h, n=3,848)** out-of-sample, slightly worse than a coin flip; raising the call threshold made it worse (extreme scores mark exhaustion). Every component alone: 49–50.3%. The only pattern that held up is **mean reversion at extremes** (opposite sign): fading Bollinger %B beyond the band 54.7% 15m (n=2,401) / 52.6% 1h; fading RSI >70/<30 53.3% / 52.6% — top on train and test, but one bear regime, correlated coins (CIs ~2.1× wider than naive), tiny win magnitude (+0.41 bps mean), and Kalshi breakeven is ~52.3–56.7% depending on spread/ask — so even the best signal straddles breakeven and nothing clears the accuracy bar with evidence to spare. Registered v2 hypothesis (mean-reversion-extreme sub-score + exhaustion cap + high-ATR gate, formula in BACKTEST.md) to validate via multi-regime `--days 730` backtest and paper A/B on actual Kalshi settlement before any weight change. Fitting weights to one bear regime would be overfitting; the paper log + kill criterion above remain the judge.

## Phased build plan
**Phase 1 — local prototype ($0, DONE, this folder):** Python, REST polling, sample social file, paper logger + scorer. Run manually or on a schedule the maintainer approves.

**Phase 2 — hosted app (needs the maintainer's approval + cost decision):**
- Option A **Cloudflare** (his suggestion): Worker + Cron (1 scan/min) + Durable Object (state, dashboard websocket with hibernation) + D1 (paper log). Free tier likely covers it; Workers Paid $5/mo if limits bite. Dashboard page showing live scores/calls/log. Avoid always-on outbound websockets in a Durable Object (duration billing ~$13/mo/object); poll on cron instead.
- Option B **small VPS** (~$5–6/mo): true websockets (Binance tape, Kalshi book, X stream), order-book imbalance, sub-second. More power, more maintenance.
- Social feed decision (the real cost): $0 sample/manual · ~$29/mo Adanos/SentiStream scores · $90/mo LunarCrush · X raw stream pay-per-use (tight cashtag rules, est. $45–150/mo, we build convergence ourselves — closest to the maintainer's original idea).
- Alerts: only if the maintainer asks — e.g. message on BUY UP/DOWN calls above a higher threshold. Not on by default.

**Phase 3 — only if paper log clears the bar:** recalibrated probabilities from paper data, order-book imbalance, ML sentiment classifier. Still read-only. Still the maintainer taps. App UI (when the maintainer approves building it): signal card = component — direction color/icon, reliability meter 0–10, disagreement pts + MODEL≠MARKET badge, ask/model %/countdown to close, why-line; MODEL vs MARKET section = ranked list view. No app exists yet.

## What would have to be true for an edge
1. Social convergence must *lead* price by minutes, not just react to it (research says the effect is real but tiny and decays by ~15m).
2. Our score must beat the Kalshi market's implied probability after 1.75¢-ish fees + spread — the market already aggregates a lot of this.
3. We must mostly sit out (SIT OUT) and only fire on agreement + velocity spikes, where the effect concentrates.
If those aren't true in the paper log, the honest answer is it doesn't work, and we say so with numbers.

## Shadow-signal registry (2026-12-26, the maintainer: "add whatever you can find theorized to make our algo more accurate")
Theory does **not** change live scoring/weights/reliability. Each idea below is computed every scan (`shadow.py`, mirrored in the app Worker), shown in verbose output + app tap-to-expand detail labeled **EXPERIMENTAL**, logged to `paper_log.jsonl` (`shadow` field + HL OI/funding snapshots for ΔOI grading), and graded by `signal_engine.py --score` (directional accuracy at |value|≥0.3; settlement model Brier score). **Promotion criteria (all required):** backtest support out-of-sample (multi-regime where possible, SHADOW_BACKTEST.md) **and/or** ≥200 decided, accuracy significantly >50% + beat-the-mid, then one pre-registered retune. Shadow consensus (mean of meanrev_fade, prior_candle_fade, btc_spillover, xvenue_mismatch_v2 superseding xvenue_gap when present, book_imbalance) is a muted chip on call cards only when |consensus|≥0.25; it never alters the call.

| Shadow signal | Hypothesis / evidence | Data (free) | Status |
|---|---|---|---|
| `settlement_prob` | **Contract pricing, not direction:** P(settle ≥ strike)=Φ(ln(S/K)/(σ√T)), strike=`floor_strike` (opening 60s BRTI avg), σ=realized vol/min, final-minute lock-in variance shrink (~T/3), 3bp basis floor. Detects stale quotes; stops "edge" that's just distance-to-strike already priced. Biggest weird-angle candidate | Kalshi REST + Coinbase USD mid (Python) / candle close + live-tick adjust (app) | Shadow; grade calibration (Brier) by minute-of-window |
| `meanrev_fade` | Bollinger %B beyond band + RSI extremes faded. Our backtest: 54.7%/53.3% 15m OOS; arXiv 2026, 183 pairs: 15m reversal OOS, gross ~1.3bp (binary payout fits sign-only effect if ask hasn't leaned) | Binance/Coinbase 15m | Shadow (v2 hypothesis) |
| `prior_candle_fade` | Fade prior 15m candle sign × taker-flow intensity (reversal concentrates after aggressive flow, arXiv 2026) | Klines taker-buy (app: neutral 50% on Coinbase, labeled) | Shadow |
| `vol_regime` | ATR% vs 200-candle mean gate: fade collapsed in high-ATR tape (48.6% vs 54.6% low-ATR, small n); vol is genuinely forecastable (HAR literature), direction by session is not | Klines | Shadow gate label |
| `crowding_extreme` | OKX L/S ≥2.5 fade / ≤0.67 squeeze. Evidence daily-horizon, next-hour wrong-signed — logged, **excluded from consensus** | OKX public | Shadow log only |
| `btc_spillover` | Alts lag BTC last-15m move. Contemporaneous corr ~0.77, hourly lead ≈0 — conditioning/veto, not standalone | BTC klines | Shadow |
| `xvenue_gap` | Kalshi vs Polymarket same-window mid gap; median fresh gap 0.78¢; part of any gap is strike/settlement basis | Gamma API | Shadow log |
| `xvenue_mismatch_v2` | Cross-venue mismatch VALUE: consensus (median UP mid of sane same-window Polymarket global + Polymarket US + Limitless) vs Kalshi YES mid; gap discounted by quality (venue count/spreads/dispersion/window timing) = mismatch_cents; value=clamp(mismatch_cents/10). Prominent venue strip on every app tile. Gap≠arb: settlement/strike/fees differ per venue | Gamma + gateway.polymarket.us BBO + Limitless orderbook, all keyless; `/api/venues` | Shadow log |
| `book_imbalance` | Coinbase depth imbalance within 0.1%. Strong at seconds–5m, decays by 15m; snapshot polling is noisy | Coinbase L2 (app: /api/shadow-books) | Shadow |
| `liquidation_event` | OKX filled liquidations 15m cascade flag + fade forced flow. Coincident, not leading; vol/SIT-OUT flag candidate | OKX public REST | Shadow event log |
| `vwap_reversion` | Fade >0.3% VWAP stretch. Mechanical VWAP tests lose; **excluded from consensus** | Klines | Shadow log only |
| `exhaustion` | \|composite\|≥0.35 marks exhaustion (backtest buckets invert) | Engine score | Shadow flag/flip |
| `funding_extreme` | \|funding\|≥0.01%/h faded. Daily-horizon, sign-unstable — **excluded from consensus** | Hyperliquid | Shadow log only |
| `longshot_veto` | Favorite–longshot bias: <20¢ contracts historically overpriced (GWU 2026, 300k+ contracts). Veto flag on favored-side ask | Kalshi odds | Shadow veto |
| `session` | UTC session block, descriptive only (direction-by-hour = noise) | Clock | Label |
| Maker economics (not a signal) | Resting maker orders free/quarter-fee on most Kalshi series vs 1.75¢ taker at 50¢ — breakeven 52.75%→~50.5% if fills aren't adversely selected. Verify `fee_type` per KX*15M series; shadow-log hypothetical maker fills before believing | Kalshi fee schedule | Documented; the maintainer taps orders himself |
| `settlement_prob_har` | HAR15+Parkinson vol + TWAP variance σ²(τ−40s); Brier test min5 0.1966 vs v1 0.1991 (deep_backtest.py) | 15m OHLC | Shadow v2 (2026-12-26 deep dive) |
| `calibration_shrink` | Model p shrunk w=0.5 toward Kalshi mid; crypto slope ~1.0 <1h, models lose to naive mid | Own log + Kalshi mid | Shadow; Brier vs market |
| `fade_clv` | %B fade gated by close-location alignment; 56.2/56.5 train/test | 15m OHLC | Shadow |
| `rti_dispersion` | Synthetic RTI median Coinbase/Kraken/Bitstamp(/Gemini), gate >3.5bp; Binance not BRTI constituent | Public tickers keyless | Shadow gate |
| `tie_rounding` / `spread_lifecycle` | Tie-YES rounding bias (XRP largest); spread widens min1/final min | Kalshi book/rules | Shadow log/gate |
| Beat-the-mid test | Does each voice add directional information beyond the Kalshi mid? Cluster-robust z vs Bonferroni bar | Paper log | Measurement (accuracy bar) |
| Fee authority | All 8 KX*15M verified `quadratic` mult 1 2026-12-26: maker free, taker 0.07p(1−p) | Kalshi series API | Verified; re-check periodically |
| `ai_sentiment` | CryptoBERT (MIT) AI second voice on social text; agreement=confidence display, disagreement=caution. Stance F1 ~58.8%, sentiment->15m returns sub-cost in literature. Python scan only (Worker can't run transformer), app renders when present else labels | Stocktwits + social_feed posts, local ONNX INT8 | Shadow (2026-12-27); Brier + head-to-head vs keyword, deduped windows |
| `lgbm_5w` | LightGBM past-5 challenger to ridge trade model; OOS Brier 0.24915 vs 0.24923, selective 56.1% vs 56.0%, blend 56.4% — marginal. Agreement=confidence, disagreement=caution | Same past-5 features; exported trees, Python+Worker parity | Shadow (2026-12-27) |
| ΔOI (logging) | Hourly %ΔOI → lower returns (t=−8.7, vendor-conflicted). OI/funding snapshots now paper-logged for later grading | Hyperliquid | Logging |

Rejected/document-only after research sweep (RESEARCH.md): VWAP reversion standalone, Coinbase premium (98% USDT-peg noise), stablecoin flows (no free real-time route, post-ETF decay), generic whale transfers (intent unknowable; paid feeds already rejected), news-headline direction, options skew intraday, VPIN direction, perp-spot basis at 15m, session direction bias.

### Shadow backtest results (2026-12-26, SHADOW_BACKTEST.md — 730 days, test = last 30%)
- **Fade alone survives multi-regime:** `fade_binary` 15m TEST **54.4%** (n=25,323, cluster CI [53.4,55.3]), train 54.6%, all 5 walk-forward folds 53.8–55.3%, bull/bear regime split 54.6/54.2, every coin ≥52.4%. BB fade 54.7%, RSI fade 54.2%. Mean signed bps ≈0 (small wins, larger losses — binary payout is the right instrument *if* ask hasn't leaned).
- **Vol gate helps:** fade only in quiet tape (ATR<0.8× mean) **56.5%** (n=5,102, CI [54.7,58.4]); gate out storm tape 54.8%; fade in storm tape alone 53.6%. 1h fade 52.9%, gated 53.6%.
- **v2 blend FAILS:** 0.55·composite+0.45·fade = 47.5% — the momentum composite (47.6% alone on 730d, worse than the 90d read) drags the fade down. Blending is the wrong architecture; if fade is ever promoted it should gate/replace, not average with momentum. Registered v2 formula is hereby **rejected by backtest**; fade+vol-gate is the live shadow candidate.
- **Exhaustion:** flipping |composite|≥0.35 calls → 51.9% overall; extreme-only flip 52.8%. Suppress-only 49.0%. Extremes are actively wrong-signed.
- **VWAP fade** 51.5% (n=125k) — real but below Kalshi breakeven band alone; same overextension phenomenon as %B.
- **BTC spillover wrong-signed:** following BTC last-15m = 47.6% conditional (lag-1 corr −0.0097); shadow flipped to fade form 2026-12-26 (new hypothesis, needs fresh paper validation).
- **Session:** fade 54.1/54.3/54.8% Asia/EU/US — no session gate justified.
- **Settlement model calibration (BTC 1m, 17,259 windows):** Brier 0.1997 @min5 / 0.1384 @min10 test vs 0.25 naive, buckets track diagonal (ECE ~0.033). Calibration ≠ edge — profitability depends on ask vs P at entry; paper log grades exactly that.
- Caveats: candidate ideas generated from 90d sample inside test span (folds 1–4/train are fresh evidence — fade holds there); Binance next-close ≠ BRTI settlement; ask-at-entry not in backtest. **No live weight change.** Promotion path unchanged: paper-forward vs real Kalshi asks/settlement, ≥200 decided, accuracy significantly >50% + beat-the-mid.

## HUD modes (2026-12-27)
Prediction Mode = Kalshi 15m system above, unchanged. Perp Mode adds
a LONG/SHORT/SIT OUT bias per coin on an editable timeframe
(15m/1h/4h/1d, default 1h): bias = 0.50·fund_tf + 0.20·momentum/100
+ 0.15·social + 0.15·derivs(funding crowding); |bias|≥0.22 calls,
confidence full 0–10 (not a proven win rate). Unproven — no backtest claim; promotion to
any scored use needs the same paper proof bar (≥200 decided, accuracy significantly >50% + beat-the-mid). Educational only: no order placement, no exchange
connection. US perps availability is informational only (Coinbase CFM
futures vs offshore perps); no workaround guidance. Control-center
group toggles are display-only and never change scoring.

### Recommended HUD defaults + combos (2026-12-27)
the maintainer: "start it with a recommended group of settings turned on at
default, based on our algo… as you turn settings on off explain what
the function does and what indicators are recommended to use together."
First visit (no saved `fangwire-hud-v1`) starts on ★ Recommended;
saved prefs are respected thereafter. ★ badges mark recommended
groups per mode; "★ Reset to recommended" restores them.
- **Prediction ★ (15m): Signals, Venues/Mismatches, Momentum,
  Chatter, Shadow ON**; Chart/Crowding/Feed/Context/Risk OFF.
  Rationale: scored call + venue price-edge + momentum divergence
  context + social (25% of composite) + shadow settlement/fade
  (fade 54.4% 730d, 56.5% quiet tape — best evidence). Chart and
  crowding panels duplicate card previews / the derivs term;
  feed/context are glance clutter.
- **Perp ★ (1h): Signals, Momentum, Chart, Crowding/Funding, Risk
  ON**; Venues/Chatter/Shadow/Feed/Context OFF. Rationale: bias +
  trend shape + liquidation context + sizing math.
- Toggling any group (or its ⓘ button) shows a dismissible
  explanation: what it does, data used, scored/context/shadow
  weight with honest backtest numbers, and what to pair it with.
- Preset combos (mode+timeframe+groups together, each with why +
  evidence note; HUD shows current match or "Custom"): ★ Recommended,
  🎯 Kalshi Edge (Prediction 15m: Signals+Venues+Shadow),
  🌊 Trend + Crowding (Perp 1h: Signals+Momentum+Chart+Chatter+
  Crowding+Risk), 🧪 Fade Watch (Prediction 15m:
  Signals+Momentum+Shadow), 💬 Crowd Check (Prediction 15m:
  Signals+Chatter+Crowding), 🧘 Minimal (Signals only).
  Display-only: combos/toggles never change scoring.

- *Fear & Greed collapsible (the maintainer, 2026-12-27):* top-strip chip shows contrarian color+arrow (extreme fear green ▲ buy-the-fear, neutral gray —, extreme greed red ▼ sell/caution); tap expands explainer (gauge, plain read, yesterday/week/month via `fng/?limit=31`, composition, honest limits). Context only — never scored into calls/reliability/perp bias.
- *THE CALL explainer popup (the maintainer, 2026-12-27):* legend/decision table in a closable sheet via ⓘ pill by THE CALL; first-visit auto-show once, dismissal remembered, glance starts with calls.

### Trade model simulator (2026-12-27, the maintainer)
Past-5-window ridge-logistic + Monte Carlo fan + entry timer, shadow
only (`trade_model_5w`; TRADE_MODEL.md). Walk-forward 730d OOS:
52.2% all windows, AUC 0.531, Brier 0.2492; selective |P−50%|≥5pts
56.0% (9.4% of windows); fade alone still stronger per call (54.6%).
Entry sim (BTC 1m vs calibrated fair proxy): selective edge≥3¢ EV
decays after minute 3, forced entry loses, naive maker fills
adversely selected. Shipped rule: plan entry ~minute 3, ENTER only
minutes 2–5 on selective setups (|P−50|≥5pts), else WAIT /
SIT OUT (always after minute 10). App: 🎮 Trade Model HUD group
(default OFF) + 🎮 combo; paper-logged and graded (Brier, selective
accuracy, ENTER NOW rate). Promotion accuracy bar (2026-12-29).

### AI second voices (2026-12-27, the maintainer: "ai to compliment our algo")
AI complements, never replaces: composite/fade/ridge stay core.
`ai_sentiment` (CryptoBERT ONNX INT8, `ai_sentiment.py`, Python scan
via `./run_scan.sh`, `--no-ai` to skip, graceful keyword fallback)
and `lgbm_5w` (LightGBM past-5, exported trees in `shadow.py` +
Worker) are shadow-only, excluded from consensus/score/reliability/
edge, paper-logged with agreement flags, graded deduped per
coin-window (Brier, selective, AI-vs-keyword head-to-head,
agree/disagree splits). Research + rejects (chart CNNs, YOLO
patterns, vision LLMs, Kronos/TSFMs, TradingAgents/FinGPT):
AI_PROJECTS_RESEARCH.md. Promotion bar unchanged (≥200 decided,
accuracy significantly >50% + beat-the-mid). Recurring paper-forward scans NOT approved yet —
`run_scan.sh` is the one command ready for a future schedule.

### AllAboutAI correction + AI-ENHANCED blend + paper-forward (2026-12-27)
the maintainer: "integrate the all about ai prediction into our algo" +
educated-guess blend + "log results what works and doesn't" +
approved paper-forward scans every 15m logging only.
- `allaboutai_correction`: clean-room market-anchored offset ridge
  (AllAboutAI-YT/kalshi-btc15-ml-experiment, MIT, credited),
  pooled 8 coins, minute-3 features (past-5 + dist_z/volreg),
  50% shrink to Kalshi mid. Backtest vs PROXY mid (no historical
  Kalshi book; allaboutai_backtest.py, 180d 1m, walk-forward purge
  1d): OOS n=73,624 logloss 0.6174 vs proxy 0.6200, day-clustered
  improvement +0.00264 CI95 [+0.00177,+0.00347]; lockbox 7d
  +0.00294 CI [+0.00159,+0.00447]; |corr|>=3c dir 56.2% EVproxy
  +2.07c. HYPE exception (CI crosses zero, EV negative). Caveat:
  proxy mid is our fair value, real Kalshi mid already prices much
  of this — paper-forward vs real mid is the honest test.
- `ai_enhanced` educated blend: logit(mid)+AllAboutAI correction
  +0.20*logit(ridge+LGBM blend)+0.15*CryptoBERT tilt (buzz/
  agreement multipliers, cap +-1.2 logit). Price-parts backtest
  (ai_enhanced_backtest.py): blend term neutral-to-slightly-
  negative vs AllAboutAI alone (w=0.2 best logloss 0.61733 vs
  0.61736 w=0; w=0.35 worse) — the maintainer's guess NOT supported yet
  on price parts; social tilt unbacktestable (no archive),
  paper-forward only. Core call/reliability unchanged; app shows
  ✨ AI-ENHANCED line with agreement/caution; grader deduped
  Brier vs mid, selective |corr|>=2c, agree/disagree-core splits.
  Promotion accuracy bar >=200 decided, significantly >50% + beat-the-mid.
- Paper-forward cron `fangwire-paper-forward`: every 15m at
  ~:03/:18/:33/:48 America/Chicago (window+3m entry point),
  runs ./run_scan.sh logging only — no alerts, no trades. Nov 24
  scan stop superseded ONLY for this job. Stop: "stop paper scans".
  200 windows/coin ≈ 50 hours.
- `shift_watch` ⚡ (the maintainer, 2026-12-28: "catch the calls that go
  against the crowd when momentum temporarily shifts" — his priority
  signal type): UP-only against-crowd reversal flag, shadow, zero
  scoring weight. Fires when core is NOT BUY UP and (AI-enhanced
  correction >=+2c with fade>0) and/or (fade>0 with negative HL
  funding); both = "strong" (value 1.0), either = "watch" (0.6).
  Evidence: missed-UP investigation 2026-12-28, 731 graded windows
  (51.4% settled UP; core BUY UP recall only 31/376, 131 missed UPs
  were BUY DOWN calls, 214 SIT OUT). On core-not-UP rows:
  enh>=+2c & fade>0 = 42/70 UP (60.0%, +14.45c/ct at logged
  ask+fee); fade>0 & funding<0 = 28/45 (62.2%, +8.60c/ct); both =
  19/27 (70.4%, +20.40c/ct). Down-mirror FAILED same sample
  (42.0%/35.3%), hence UP-only. Fade alone flagged UP at only
  43.4% accuracy but +4.03c/ct (YES cheap when oversold — price,
  not accuracy, is the edge); chatter-UP/social>0 were anti-signals
  (35.8%/48.1%, negative P&L); crowding/funding extremes too rare
  to judge (6/0 flags); quiet-tape fade cell empty in this sample
  (730d backtest fade quiet 56.5% stands). In-sample candidate from
  one bearish stretch — paper-forward judges; promotion bar >=200
  flagged windows, accuracy significantly >50%. Grader prints shift_watch
  flagged split.
- Ask FANGWIRE AI chat: 💬 dock button, Workers AI free tier
  (@cf/meta/llama-3.1-8b-instruct-fast, env.AI binding, 10k
  neurons/day free, rate-limited 15/min/IP, history in-session
  only, counts-only logging). Conversational personality (the maintainer
  2026-12-27: "able to chat to users too") — friendly multi-turn,
  small talk, remembers context, steers to FANGWIRE help naturally.
  Grounded in live signal summary + backtest facts/glossary;
  educational, no trades/advice. Rule-based fallback labeled
  not-an-LLM if quota/binding out. Error fix 2026-12-27:
  intermittent connection drops reproduced (~2/14 rapid POSTs);
  front end auto-retries once (25s timeout, safe JSON parse),
  then plain-English local explainer + ↻ Retry; Worker retries
  AI run once, accepts {message} shape, always returns reply.
  HUD control via chat: allowlisted structured actions (toggle
  groups, mode, timeframe, combos, reset, popups, coin focus)
  parsed rule-based in front end (works without LLM), executed
  via existing HUD functions, confirmed in chat. No arbitrary code.

### Prediction-algos research + beat-the-mid test (2026-12-28, the maintainer)
Sweep of quant firms (RenTech/Two Sigma/Jane Street/Citadel Sec/D.E. Shaw),
stock products (Zacks/Danelfin/TipRanks/Holly/Kavout/Tickeron/TrendSpider/
AltIndex/Quiver/Unusual Whales/Stock Rover, Kronos/Chronos/TimesFM/Moirai),
crypto/prediction operators (Polymarket census, lock-in makers, Wintermute/
GSR, FreqAI, Stoic, retail bots) in PREDICTION_ALGOS_RESEARCH.md. Verdict:
nobody verifiably profits from taker directional prediction at minute 3 of
a 15m binary; proven money = maker execution/inventory, arb speed,
late-window lock-in queue position, vol pricing, abstention/sizing.
Implemented: beat-the-mid null test (beat_the_mid.py, grader hook,
test_beat_the_mid.py) — logit(y)=a+b*logit(mid)+c*voice, cluster-robust
SE by window, Bonferroni bar across voices; acceptance test alongside
>=200 decided, accuracy significantly >50% + beat-the-mid. First read 665 rows/85 windows: no voice
clears z>2.73; settlement_har z=+1.71 closest, allaboutai +1.32,
ai_enhanced +1.24, core -0.09, ai_sentiment -0.58. Ranked adaptation
plan (maker-entry twin, lock-in logger, Kronos shadow, audit readout,
trial registry, cluster Kelly) in the research doc. Live scoring unchanged.

## ChartScanAI (2026-12-28)
Separate ⚡ Scan tab, live Coinbase public WS shift alerts; combo
scoring and honesty rules in CHARTSCANAI.md. Exact entry timing:
WAIT 0–1, ENTER NOW 2–5 (planned minute 3, strength ≥55), LATE 6–9 (strength ≥75)
only edge ≥+6¢, TOO LATE 10–14; live window clock + countdown on
alerts/toast/push, entry_minute/state logged in shadow. Zero weight
in core scoring.
