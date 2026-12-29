# FANGWIRE — signals with teeth

Rebranded 2026-12-26 (the maintainer: "take the batch and build out of it… make it look mean colored and black and glossy… cycle between all the cryptos"). Name checked against known trading products: BLACKEDGE, VOIDEDGE, SIGNALFANG and Obsidian Edge all collide; FANGWIRE was clean. Black glossy redesign (deep black, glass/metal panels, acid-green #c8ff00 + violet accents, electric green/red, gold mispriced) + coin cycler: ‹ › arrows, coin pills, swipe on momentum/chart panels, keyboard arrows, ▶ auto-cycle every 6s. Old `bb-crypto-signals` worker deleted after the new URL verified live. Note: `batchandbuild.workers.dev` is the account-level workers.dev subdomain — it stays in the URL unless the maintainer changes it in Cloudflare account settings (or attaches a custom domain); no Batch & Build branding remains in the app itself.

**Live:** https://fangwire.batchandbuild.workers.dev/
**Wording convention (the maintainer, 2026-12-26):** contract side is always verb-first **BUY YES / BUY NO** ("BUY NO at 49¢") in ACTION lines, cards, BEST EDGE popup, focus view, mismatches and engine scan output — never "NO buy" / "buying NO" / bare "NO at 49¢". Direction headlines stay BUY UP / BUY DOWN; the no-call state is **SIT OUT** (renamed 2026-12-26, the maintainer: "sit it out is clearer").

Deployed 2026-12-26 on the maintainer's Cloudflare account (Worker `fangwire`,
workers.dev subdomain `batchandbuild`). **Cost: $0** — Cloudflare Workers free
tier (100k requests/day, 50 subrequests/request; this app uses ~41 subrequests
per signal computation and caches aggressively). No paid APIs, no keys, no login,
no personal/account data, no order placement — Kalshi links open the market for
the maintainer to decide and tap himself.

**Privacy:** the URL is public — anyone with the link can view the signals.
There is nothing personal in it. If the maintainer wants it locked down later,
Cloudflare Access (free for small teams) can gate it by email, or the Worker
can check a shared-secret query param; neither is enabled so he can't get
locked out of his own dashboard.

**iPhone:** open the link in Safari → Share → "Add to Home Screen" for an
app-like icon (standalone display + safe-area padding are set up).
Neon fang icon (2026-12-26, named version `?v=neon2`): home-screen/manifest
icons `assets/icon-{180,192,512}.png` carry the FANGWIRE wordmark +
"SIGNALS WITH TEETH — 15M CRYPTO EDGE"; `icon-32.png` is a center-crop of
the fang (text illegible at 32px) and `icon-header.png` keeps the previous
no-text art for the 26px header logo. Embedded base64 into the Worker by
`deploy.py`, served at `/icon-<size>.png` (plus `/apple-touch-icon.png`,
`/favicon.ico`, `/manifest.webmanifest`; manifest description
"Signals with teeth — 15m crypto edge").
iOS caches home-screen icons — after an icon change, delete the old
home-screen shortcut and re-add it to see the new art.

## What it shows (glance-and-go redesign, 2026-12-26)
- **Plain-English clarity layer** (the maintainer, 2026-12-26: BUY UP/DOWN vs
  SIT OUT was confusing): every call card and SIT OUT row carries an
  **ACTION line** directly under the headline — CONSIDER (call + mispriced),
  SKIP (call but priced in / thin / expiring), DO NOTHING (weak/mixed score),
  WAIT (Kalshi listing), CAUTION (sit-out but mispriced) — stating what the
  data says and what to do. A "How to read this" legend under THE CALL header
  (3 always-visible lines + tap-to-expand decision table) separates the four
  concepts: direction call, SIT OUT, price advantage (edge, renamed from
  "EDGE"), confidence/reliability (full 0–10, not a proven win rate). "Pay X¢ for
  YES/NO" → "Buy YES/NO for X¢ (pays $1 if it settles up/down)". Detail view
  now opens with generated "What the data says" + "Suggested action" +
  risks (fees, early/late window, reliability cap, maker-vs-taker note).
  Wording/clarity only — scoring, thresholds, edge and reliability math
  unchanged.
- **Stocktwits chatter one-word verdict** (the maintainer, 2026-12-26:
  "summarize all of the chatter for a one word direction with the
  majority of key words leading it in up/down/flat"): per coin and
  overall, **UP / DOWN / FLAT** from majority keyword weight —
  split=(bull_w−bear_w)/(bull_w+bear_w) beyond ±0.15 = UP/DOWN, else
  FLAT; thin sample (<3 keyword authors or <1.0 weighted hits) is
  always FLAT, labeled thin. Leading keywords (top 3–5 with counts in
  detail) shown wherever it appears: feed tab header (overall word +
  majority keywords + per-coin chips, tap → focus), every call card /
  SIT OUT row / BEST EDGE popup / focus hero ("Stocktwits: ▲ UP ·
  keywords: breakout, moon, buy the dip"), and detail Buzz & social
  section (split %, bull/bear keyword lists, author counts, newest
  post). `/api/signals` carries per-coin `stocktwits_chatter` +
  top-level `chatter_summary`; `/api/feed` carries the summary too.
  Crowd chatter only — Stocktwits skews permabull, labeled as such;
  display summary, social score/weights/reliability unchanged.
- **BEST EDGE popup + MISMATCHES board** (the maintainer, 2026-12-26 tile;
  2026-12-27: "make the best edge ticker a pop up instead that can be
  exited, and update best edge real time as info comes in"): the
  single biggest price advantage each 15m window (max edge among
  sane, non-expiring books; listing/thin coins can never win by
  inventing a price; under +3¢ labeled "best available — no
  mispricing, disciplined move is skip"; early-window tag and
  listing/expiring states preserved) is now a floating glass popup
  above the dock instead of a hero tile. Prediction-only (hidden in
  Perp Mode, pill too); respects HUD toggles (Signals off = no
  popup/pill; venue strip/chatter/previews inside follow their
  groups). Auto-shows once per window with the honest state; ✕ or
  swipe-down exits it for that window (remembered on-device) and it
  reopens early only for a materially better/different MISPRICED
  edge (different coin, ≥+2¢ jump, or first mispricing after a
  listing/no-edge dismissal); the 🏆 pill bottom-right (live coin +
  edge¢) reopens it anytime. While open it updates real-time:
  signals poll 15s (12s listing), venues 30s, countdown + "updated
  Xs ago" tick every second, edge/ask/model flash green/red on
  improvement/decay with a delta line. Worker caches tightened to
  match (signals TTL 20s, Kalshi book 15s, Polymarket 30s;
  sub-caches still govern upstream rates). Tap → coin focus view.
  MISMATCHES section below SIT OUT lists **every** disagreement,
  biggest first, filterable by type: model vs Kalshi price (all 8
  ranked incl. negative/can't-judge), Kalshi vs Polymarket gap,
  social vs chart, momentum vs call (app momentum score; engine 8h
  price-move proxy), shadow consensus vs call, settlement-model vs
  price, crowding/funding extremes vs direction. Significance =
  cents for price gaps, scaled units otherwise. Tap a mismatch to
  open that coin. Computed client-side from existing API fields.
- **THE CALL explainer popup** (the maintainer, 2026-12-27): the how-to-read
  legend + decision table moved out of the glance layer into a closable
  glass sheet (✕ / swipe-down / tap-outside / Esc). Trigger: **ⓘ How to
  read** pill next to THE CALL (also in the control sheet). Auto-shows
  once on first visit, dismissal remembered on-device
  (`fangwire-guide-seen-v1`), never nags after. Glance layer starts
  directly with the calls.
- **Market momentum gauge + Settings/Notifications** (the maintainer,
  2026-12-29): centered header gauge blends 9-coin momentum
  composite 45% + breadth 20% + call/settle lean 20% + Fear &
  Greed contrarian 15% (missing parts re-normalize; display
  context, not scored). Fear & Greed top chip retired; tap the
  gauge for the breakdown + full Fear & Greed explainer. More
  sheet has dedicated **Settings** (market, timeframe, clean
  screen, tutorial restart) and **Notifications** (phone push +
  test, ChartScanAI sensitivity/push threshold, 2-min end-call
  push, lock alarm, quiet hours, in-app banner/sound/vibrate)
  sections mirroring Scan controls, persisted on-device.
- **Fear & Greed collapsible** (superseded at top by gauge above) (the maintainer, 2026-12-27; clickability fix
  same day): chip is an obvious pill button (42px tap target, border,
  "TAP" label, circled ▾/▴ chevron, pressed/open states; top strip
  wraps instead of clipping). ⚙ Control sheet has a **Menu** section
  with big **😱 Fear & Greed** and **ⓘ How to read THE CALL** buttons
  (both reopen anytime, guide pill by THE CALL kept). HTML now served
  `no-cache` — was `max-age=300`, leaving phones on the old build for
  5 min after deploys. Top-strip chip
  always shows arrow + value + label, color-coded by CONTRARIAN lean
  (extreme fear green ▲ buy-the-fear zone, fear pale-green ▲,
  neutral gray —, greed pale-red ▼, extreme greed red ▼ sell/caution
  zone; Alternative.me zones 0–24/25–46/47–54/55–75/76–100). Tap the
  chip to expand/collapse an explainer: big verdict, zone gauge with
  needle, plain-English read for the current value, yesterday / last
  week / last month (`/api/context` now fetches `fng/?limit=31`),
  why the colors look backwards, what it measures (volatility 25%,
  momentum/volume 25%, social 15%, surveys 15% paused, BTC dominance
  10%, Google trends 10%; daily), and how FANGWIRE uses it —
  **context only, not scored** into calls/reliability/perp bias
  (verified in Worker code).
- **Coin-select menu** (the maintainer, 2026-12-27: "make a menu so the user
  can select whatever coin they want to look at but also keep your
  recommendations as the main menu"): landing/main view unchanged
  (THE CALL / SIT OUT / Best Edge). **🪙 Coins** dock button (also
  ⚙ Control → Menu → 🪙 Pick a coin) opens a slide-up sheet listing
  all 9 coins with live price, 1h %, mode badge (BUY UP/DOWN/SIT OUT
  or LONG/SHORT/SIT OUT), edge + confidence mini (🏆 on the best-edge
  coin, 💰 MISPRICED when flagged), and a search filter. Tap a coin →
  its focus view, recommended action pinned. ✕ Close / scrim / Esc
  dismiss; rows live-update with each signals refresh while open;
  dock button hides with the 👁 hide-buttons chrome. Chat: "show
  coins" / "open coin menu" / "look at SOL".
- **Per-coin focus view** (the maintainer, 2026-12-26: "click each coin on my
  own and still have your recommended action"): tapping any coin
  anywhere — call card, SIT OUT row, mismatch row, cycler pill,
  price/momentum sparkline preview, momentum mini, BEST EDGE popup —
  opens a full-screen focus sheet for that coin. The **RECOMMENDED
  ACTION** banner (same CONSIDER/SKIP/DO NOTHING/WAIT/CAUTION logic
  as the cards) is pinned in the sticky header with coin, live price,
  15m countdown, ‹ › arrows and coin pills, so it stays visible while
  scrolling: headline call + confidence + price advantage, what the
  data says, big candle chart (EMA/VWAP, 15m/1h), momentum chart
  (4h/8h/24h, context not scored), that coin's mismatches, then full
  deep data (score, indicators, edge math, 🧪 shadow, crowding,
  buzz, Polymarket, freshness) and a Kalshi link-out. Swipe (outside
  the chart), arrows, pills or keyboard move coin-to-coin; ← All
  coins / Esc closes. Cycler selection and focus coin stay in sync;
  auto-refresh re-renders focus live and preserves scroll position.
  Inline tap-to-expand detail is retired — deep data lives in focus.
- Sticky top strip: market momentum gauge (Fear & Greed inside), BTC price/move, best edge right now,
  "updated Xs ago", live-price dot, manual refresh.
- **THE CALL** first: only coins with a BUY UP/BUY DOWN call and/or a
  MISPRICED edge (≥ +3¢ vs Kalshi ask + estimated fees; suppressed in a
  contract's last 6 minutes), as big cards — huge direction + coin,
  reliability 0–10 with dot meter (full 0–10 pre-validation, cap
  marked), edge in cents huge, "Pay X¢ for YES/NO", closes-in countdown,
  one-line why. If nothing qualifies: a plain "SIT OUT RIGHT NOW" hero.
- **In-card previews** (the maintainer, 2026-12-26: "small chart preview with our
  momentum preview in with each card"): every THE CALL card carries two
  mini panels side by side (stacked under 420px) — PRICE 2h (last 8×15m
  candlesticks + EMA9 overlay, live price, 1h % change; tap → full chart)
  and MOMENTUM 8h (sparkline with zero line + green/red fill, current
  score/label, accelerating/fading; tap → momentum panel; header labeled
  "context" — not scored). SIT OUT rows get compact 64×24 price +
  momentum sparklines with score numbers so one-glance compactness holds.
  Data rides `/api/momentum` (`preview_candles` added per coin: last
  8×15m OHLC + EMA9 from the full series) — zero extra subrequests;
  stale/failed labeled per coin, never faked; previews redraw on the
  normal refresh cadence and on resize, expanded detail state preserved.
- **Deep data (in the focus view)**: full score breakdown
  with weights, indicator table 15m/1h (EMA9/21, trend, RSI, MACD hist/slope,
  VWAP deviation, volume z, taker flow), reliability components, edge math
  (model prob vs ask + fees, both sides), Polymarket 15m cross-check
  (keyless Gamma API, one multi-slug subrequest for all 8 coins; wide-spread
  and window-mismatch warnings), OKX long/short + funding + open interest,
  buzz status/baseline + social sample counts, per-source freshness.
- **Rollover listing state** (the maintainer, 2026-12-26): Kalshi takes ~1 min after
  each 15m boundary to list new contracts. For the first 90s
  (`ROLLOVER_GRACE_SEC`) missing/thin books show a calm pulsing "LISTING…"
  state (top strip: "⏳ New window — Kalshi listing (~1 min) · X/8 markets
  live"; SIT OUT hero becomes "NEW WINDOW — KALSHI LISTING"), MISPRICED
  flags/edge ranking stay off until a sane two-sided book exists (bid>0,
  ask<100¢, spread ≤20¢), reliability isn't dragged, and the front end
  re-polls every 12s (plus a wake-up ~3s after each boundary) until all 8
  markets are live or grace ends, then back to 45s. Worker caches expire
  fast for missing/thin books (Kalshi 8s, signals 10s) so recovery is seen
  within the grace period. Edges in the first 2 minutes
  (`EARLY_WINDOW_SEC=120`) are tagged "early window" (dashed badge) —
  fresh strike/book, model-vs-strike roughest then. `/api/signals` carries
  a top-level `rollover` summary + per-coin `kalshi_status`
  (live/listing/thin/missing), `window_age_sec`, `early_window`, `book_sane`.
- **Momentum graph** (the maintainer, 2026-12-26) below SIT OUT, above the candle
  chart: −100…+100 trend score every 15m, 4h/8h/24h toggle (8h default),
  green area above zero / red below, dashed price overlay (scaled) for
  divergence reading, big current score + label (≥+50 Strong Up, ≥+20 Up,
  −20…+20 Flat, ≤−20 Down, ≤−50 Strong Down) + accelerating/fading (score
  change over the last hour), divergence warnings (vs 4h price move, vs the
  signal call, extreme ±70 exhaustion note), and a small-multiples strip of
  all 8 coins sorted by current momentum — tap a mini (or any card) to load
  that coin. Formula: hourly closes are the backbone (derived from 15m
  candles), 15m closes give resolution; ROC 1h/4h/8h 50%, EMA9–EMA21 spread
  + EMA9 slope (hourly) 20%, hourly RSI position 10%, price vs rolling 8h
  VWAP 10%, HH/HL structure 10% — each tanh-squashed and normalized by the
  coin's own hourly volatility (trailing-24h σ of hourly log returns,
  floored) so scores compare across coins. **Context only, NOT scored**:
  momentum composites backtested 49.1% out-of-sample and fading extremes
  tested better (../BACKTEST.md); the panel and detail view say so, and
  signal scoring/reliability are untouched. Component breakdown also shows
  in each coin's tap-to-expand detail. Served by `GET /api/momentum`
  (one 288-candle 15m fetch per coin, cached 5m; endpoint cached 4m).
- Chart below the calls (defaults to best-edge/call coin, tap to switch):
  candlesticks + EMA9/EMA21/VWAP, 15m/1h. Live ticks via Binance websocket.
- Feed / Context / Sources demoted to tabs below the fold. Honesty banner is
  a compact one-liner with expandable detail. Stale/failed sources labeled,
  never faked; missing social shows NO DATA.

## Architecture
Single Cloudflare Worker `fangwire` (`worker.js`, built from `worker.template.js` +
`index.html` by `deploy.py`):
- `GET /` — dashboard HTML (embedded)
- `GET /api/signals` — computed signals (cached 45s in-isolate, stale-on-error)
- `GET /api/klines?coin=BTC&interval=15m|1h` — candles for the chart
- `GET /api/momentum` — −100…+100 momentum series (24h, 15m points) for all
  8 coins, plus per-coin `preview_candles` (last 8×15m OHLC + EMA9) for
  the in-card price previews; trend context only, never scored. v2 paper-test idea: log the
  momentum value + label alongside each paper call in the Python engine and
  grade whether extreme readings (±70) fade (as the backtest suggests)
  before ever letting it touch scoring.
- `GET /api/shadow-books` — experimental book-imbalance (Coinbase L2)
  + liquidation-cascade (OKX) shadow inputs, all 8 coins, cached;
  separate endpoint so `/api/signals` stays under the 50-subrequest cap
- `GET /api/feed` — Stocktwits posts
- `GET /api/context` — Fear & Greed / Deribit / stablecoins / mempool / trending
- `GET /api/health`

Scoring mirrors `../signal_engine.py`: fundamentals (EMA trend 30 / MACD 20 /
RSI 15 / VWAP 15 / return×volume 10 / taker flow 10) per timeframe, composite
0.35·15m + 0.25·1h + 0.25·social + 0.15·derivatives, ×1.15 agree / ×0.80
disagree, call threshold |score| ≥ 0.22 (widened on undecided buzz spikes).
Social = Stocktwits keyword convergence (subset of `../keywords.py` buckets,
same formula; no velocity baseline in-app, buzz is app-local msgs/15m vs the
coin's own 6h rate and labeled cold-start). Mispricing/reliability mirror the
Python engine (logistic calibration k=0.95, fee ≈ 0.07·p·(1−p), reliability
full 0–10). the maintainer's Instagram/Facebook/Threads social feed is **not** in the
app — that runs in the Python scan playbook only; the UI says so.

### Source quirks found at deploy (2026-12-26)
- **Binance blocks Cloudflare Worker egress** → candles come from Coinbase
  Exchange public API (all 8 coins verified; no taker-buy split, so flow is
  neutral 50% and labeled). Binance remains the browser-side live-tick
  websocket and the Worker's candle fallback.
- **Deribit unreachable from Worker egress** at deploy → DVOL/put-call chips
  omit until it works; everything else in context is live.
- Free-plan 50-subrequest cap shaped the design (Coinbase-first candles,
  per-source caching TTLs: signals 45s, Stocktwits 3m, OKX 5m, context 5m).

## Redeploy
```
cd ~/workspace/crypto-signal-algo/app
python3 deploy.py          # build worker.js + deploy + enable workers.dev
python3 deploy.py --build  # build only
```
Uses the `custom.cloudflare` connector credential surrogate — no key is read
or printed. Edit `index.html` / `worker.template.js`, never `worker.js`
directly (it's generated).

## Limitations
- Signals are unproven: 90-day backtest graded the momentum composite 49.1%
  out-of-sample (../BACKTEST.md). Reliability is full 0–10 (6/10 cap removed 2026-12-29) but is not a proven win rate, and model
  probabilities are uncalibrated until the paper log (Python engine) validates.
- Kalshi edge compares next-15m direction probability to the current
  window's finish-above-strike contract; suppressed near expiry and until
  a sane book lists after rollover (~1-min listing delay, 90s grace),
  tagged "early window" in the first 2 minutes, still an approximation
  early in the window.
- Stocktwits social is a thin, bullish-skewed sample (HYPE/BNB/NEAR/ZEC
  often near-zero); keyword counting misses sarcasm.
- In-isolate cache only (no KV/D1): cold isolates recompute; paper logging
  stays in the Python engine, not the app.

- **Shadow signals** (2026-12-26): `/api/signals` carries a per-coin
  `shadow` object (settlement fair-value P + settle-model edge,
  mean-reversion/prior-candle fades, vol regime, crowding, BTC
  spillover, xvenue gap, VWAP reversion, exhaustion, funding extreme,
  longshot veto) computed in-Worker at zero extra subrequests;
  book imbalance + liquidations merge in from `/api/shadow-books`.
  Detail view shows a 🧪 Experimental section; call cards get a muted
  `🧪 shadow ▲/▼` chip only when |consensus| ≥ 0.25. Nothing shadow
  touches score/reliability/edge. Settlement P in detail is also
  recomputed at the live websocket tick (worker candle price can lag
  ~90s through caches, which matters late-window). Mirrors
  `../shadow.py`; registry in `../DESIGN.md`.


## Cross-venue prices + mismatch value (2026-12-26)
Every tile/card shows a venue strip: Kalshi BUY YES/NO ask vs
Polymarket / Polymarket US / Limitless UP prices for the same 15m
window, Δ gap vs venue consensus, and the 🧪 cross-venue mismatch
value (`xvenue_mismatch_v2`, shadow/paper-tested, not in score or
reliability). App data: `/api/venues` (separate request to respect the
50-subrequest free cap). Venue hunt verdicts: SOURCE_SHOOTOUT.md.

## HUD: Prediction Mode + Perp Mode + control center (2026-12-27)
the maintainer: "a user like HUD, so I can edit the timeframe to an hour for
normal investing with crypto and perps… control center with buttons
with each group of info… a prediction mode and a perp mode."
- **Mode switch** at top: 🎯 PREDICTION MODE (existing Kalshi 15m app,
  logic/honesty untouched) vs ⚡ PERP MODE (LONG / SHORT / SIT OUT
  bias per coin for normal crypto/perps investing). Choice + timeframe
  + group toggles persist in localStorage (`fangwire-hud-v1`).
- **Timeframe control** 15m / 1h / 4h / 1d. Perp Mode defaults to 1h;
  timeframe drives bias fundamentals, chart candles (4h aggregated
  from Coinbase 1h — Coinbase has no 4h granularity), momentum window,
  ATR and risk math. In Prediction Mode Kalshi contracts stay 15m;
  timeframe only sets chart/momentum context (labeled in HUD).
- **Perp bias formula** (documented, unproven): `bias = 0.50·fund_tf
  + 0.20·momentum/100 + 0.15·social + 0.15·derivs`, where fund_tf is
  the existing fundamentals composite on the chosen timeframe and
  derivs is the existing funding-crowding term. |bias| ≥ 0.22 =
  LONG/SHORT else SIT OUT; confidence = min(10, 1+round(|bias|·9))/10,
  capped like prediction reliability. Plain-English ACTION line per
  coin; focus view shows the perp recommended action pinned in Perp
  Mode. Educational/paper only — no orders, no exchange connection,
  not financial advice; leverage/liquidation warnings in UI.
- **Perps data**: funding, open interest ($ + contracts), mark/index
  + basis, 24h change/volume from Hyperliquid `metaAndAssetCtxs`
  (already integrated, fields now exposed on `/api/signals`); OKX
  long/short crowding; ATR(14) per timeframe from new `GET
  /api/perp?tf=15m|1h|4h|1d` (8 cached candle fetches, separate
  request to respect the 50-subrequest cap). OI *change* is not
  shown — no free historical OI series integrated; current OI +
  OKX ratio 1h-ago are shown instead, labeled. Stale/failed labeled.
- **Risk calculator**: account $, risk %/trade, leverage → ATR-based
  invalidation (1.5×ATR), units, notional, margin, liquidation-distance
  note. Educational sizing math only.
- **Control center**: toggle buttons for Signals, Venues/Mismatches,
  Momentum, Chart, Chatter, Crowding/Funding, Shadow, Feed, Context,
  Risk — per-mode defaults, smooth show/hide, persisted. Prediction
  glance layer (BEST EDGE popup → THE CALL → SIT OUT) unchanged by default.
- **★ Recommended defaults + combos + toggle explanations
  (2026-12-27)**: first visit starts on the algo-recommended groups
  (Prediction 15m: Signals, Venues/Mismatches, Momentum, Chatter,
  Shadow; Perp 1h: Signals, Momentum, Chart, Crowding/Funding,
  Risk), ★ badges mark recommended toggles, "★ Reset to
  recommended" restores them, saved prefs respected. Toggling a
  group or tapping its ⓘ explains what it does, its data,
  scored/context/shadow weight with backtest numbers, and what to
  pair it with. Preset combos: ★ Recommended, 🎯 Kalshi Edge,
  🌊 Trend + Crowding, 🧪 Fade Watch, 💬 Crowd Check, 🧘 Minimal —
  each applies mode+timeframe+groups with a why/evidence note;
  HUD header shows current combo match or "Custom".
- **Floating bottom dock + control sheet (2026-12-27)**: the maintainer:
  "Make the buttons float at the bottom or just make it look sleek
  and futuristic while simple to use." Frosted-glass pill dock fixed
  at bottom (safe-area aware): 🎯 Prediction / ⚡ Perp mode switch,
  ⏱ timeframe cycler, ⚙ Control. Control opens a spring slide-up
  sheet (grab handle, scrim tap to close) holding timeframe buttons,
  ★ recommended combos, group toggles with ★ badges + ⓘ info,
  reset-to-recommended, and toggle explanations. Body bottom
  padding keeps the glance layer unobstructed; acid-green/violet
  neon active states, big one-thumb targets.

## Trade Model simulator (2026-12-27)
the maintainer: "model of the trade... game out the 15 min window using the
past 5 windows to predict the future 15mins and have a set time to
enter." 🎮 Trade Model HUD group (default OFF; 🎮 Trade Model combo
turns it on with Signals+Venues+Shadow): per coin, past-5 completed
window strip, Monte Carlo fan (42 seeded paths, HAR vol + model
drift, strike line), P(up), fair¢ vs BUY YES/NO ask, edge¢ after
est. fees, ENTER NOW / WAIT / SIT OUT with planned entry ~minute 3.
Ridge-logistic shadow signal `trade_model_5w` computed in-Worker
(mirrors `../shadow.py`), zero extra subrequests. Evidence
(../TRADE_MODEL.md): walk-forward 730d 52.2% OOS, 56.0% selective;
entry edge decays after minute ~3, forced entry loses, maker fills
adversely selected in pessimistic sim. Shadow only — never changes
call/reliability/edge; Python paper log grades it.

## AI second voices (2026-12-27)
🤖 AI 2nd voice line on Prediction cards/focus: LightGBM past-5
P(up) + blend + agreement with ridge trade model (computed
in-Worker from exported trees, mirrors `../shadow.py`), and
CryptoBERT sentiment when present in the payload — otherwise
labeled as running in the Python scan/paper log (a free-tier
Worker cannot run a transformer; never faked). Shadow detail shows
`lgbm_5w` + `ai_sentiment` rows. AI complements the algo:
agreement = confidence display, disagreement = caution flag, zero
score weight until 200-call paper proof. Research:
../AI_PROJECTS_RESEARCH.md.

## AllAboutAI + AI-ENHANCED + Ask AI chat (2026-12-27)
✨ AI-ENHANCED line on cards: AllAboutAI market-anchored correction
(clean-room, MIT-credited) + 0.20 ridge/LightGBM blend term +
CryptoBERT social tilt in Python scan (0 in-app, labeled).
Educated-guess blend; core call unchanged; paper-logged
head-to-head. Backtest vs proxy mid in ../DESIGN.md — blend term
neutral so far, social tilt paper-forward only.
💬 Ask AI dock button: conversational chat sheet (Workers AI free
tier Llama 3.1 8B via /api/chat — friendly multi-turn, small talk
welcome, remembers in-session context, grounded in live signals +
backtest facts, rate-limited 15/min/IP, rule-based fallback
labeled). Chat errors auto-retry once, then show plain-English
local explainer + ↻ Retry button (2026-12-27 fix for intermittent
connection drops showing raw "Chat request failed").
Chat controls the HUD: "turn on momentum and chatter, hide
venues", "switch to perp mode 1h", "apply Fade Watch combo",
"reset to recommended", "open best edge", "show fear and greed",
"explain the call", "open BTC" — allowlisted actions only,
parsed in front end, confirmed in chat.

### Chat fix 2026-12-27 (enhSignalOf)
Root cause: AI-2nd-voice JS helpers (`aiSignalOf`/`lgbmSignalOf`/`aaSignalOf`/`enhSignalOf`/`aiLineHTML`) had been inserted inside the CSS `<style>` block, so they never defined — free chat crashed building context (commands worked, they don't build context) and card AI lines would throw. Moved into main script; `chatContext()` now per-section/per-coin try/catch, never throws, includes momentum summary; raw JS errors never shown to user. Chat now handles "make/show momentum chart for BTC today" (incl. "momentium"), "show BTC chart", "momentum for ETH": enables Momentum+Chart groups, selects coin, scrolls to panel, confirms, and AI answers with grounded momentum read (prompt forbids invented indicators).

### In-chat charts + hideable buttons (2026-12-27)
Chat generates real charts inside the bubble (SVG, neon, labeled
axes, tap = coin focus): price candles 15m/1h/4h/1d, momentum
(~24h, two-coin compare), volume bars, funding-by-coin bars,
two-coin normalized price compare. Data: /api/klines,
/api/momentum, /api/signals funding — never invented; grounded
read under each chart, LLM comments from CHART SHOWN summary.
Examples: "BTC momentum chart today", "ETH 4h price chart",
"compare BTC vs SOL momentum", "funding chart".
Chat sheet has a big red ✕ close top-right. Main-screen buttons
hideable: 👁 Hide/Show buttons pill collapses dock + Best Edge
pill (persisted on-device, also ⚙ Control menu + chat "hide
buttons"/"show buttons").

## ChartScanAI ⚡ Scan tab (2026-12-28)
Separate live shift-alert feature: Coinbase Advanced Trade public
WebSocket (no key; Alpaca needs account keys) streaming ticker +
market_trades for watched coins, REST candle seed, client-side
1m/5m/15m candle building, indicator combo (Bollinger %B, RSI +
divergence, VWAP, EMA 9/21, MACD flip, volume z, S/R, taker flow,
against-momentum ⚡ SHIFT bonus) scored −100…+100. Notification-style
alert cards/toasts with BUY UP/BUY DOWN, exact entry minute/clock
time/live countdown (WAIT 0–1, ENTER NOW 2–5 planned minute 3,
LATE 6–9 only edge ≥+6¢, TOO LATE 10–14) plus a 15-cell window
clock in the tab, invalidation, why bullets; sensitivity slider, sound/vibrate/browser
notifications, cooldown, on-device history. Setup strength ≠ proven
win %; see ../CHARTSCANAI.md for research + combo backtest. Core app,
logging and grading untouched.

## Market selector (2026-12-28)

Settings (⚙️ More / ⚡ Scan) → Market you are using: Kalshi 15m
(default), Polymarket (global), Polymarket US (8/9, no NEAR), Limitless
(BTC/ETH only), Spot/Perp (LONG/SHORT, continuous). Persisted
on-device, shown in header + Scan, chat-settable ("use Polymarket").
Cards/focus/ChartScanAI alerts show the selected market's ask, edge
after its estimated taker fee, market-named action wording, coverage
warnings with fallback, and a venue link-out. Fee models and honesty
notes: see CHARTSCANAI.md "Market selector". Core scoring + Kalshi
paper-forward logging/grading unchanged.

## Decluttered coin card + Total Confidence (2026-12-29)

Coin cards collapse to: call, coin, price, last-hour change, closes-in,
lock pill, one plain-English summary line, and a **Total Confidence
1-10** score. Tap **Details** to expand organized sections (What to do /
Why / Market prices / Social and AI / Charts / score breakdown).
Expand state is remembered per coin on-device; default collapsed.

Total Confidence = weighted display score from the whole box:
settle probability 30%, core model chance 20%, signal strength
(reliability, full 0–10) 15%, trend-strength alignment 10%, social
alignment 10%, other-market agreement 5%, lock state 10%. Missing
inputs drop out and weights re-normalize. SIT OUT and listing are
capped at 5.9. Bands: Weak <4, Mixed 4-5.9, Strong 6-7.4, Very
strong 7.5+. It is a display score, **not a proven win rate**, and
does not change the call or scoring.

Indicator names stay visible (VWAP, EMA9/EMA21, RSI, MACD, momentum,
support/resistance, funding, ATR, strike, ask/bid/mid, buzz,
divergence, Bollinger, Fear & Greed, perp/spot, shadow/test signals,
taker flow, volume, basis, crowding, calibration, ChartScanAI, and
the score parts) with a dotted underline + info mark. Tapping one
opens a definition sheet: plain-English meaning, what it is, how
FANGWIRE uses it, what to look for, plus an Ask AI explain button
grounded in the current chart. Glossary: `FW_TERMS` in index.html,
consistent with the Explain-this-chart mode.

Emojis removed app-wide; tab bar uses clean SVG icons. Market prices
are table rows (market, ask, difference in plain words vs your
selected market, lowest-price pill) — no delta symbol, no all-in.

## In-chat chart accuracy (2026-12-29)

Ask AI chart requests render an actual SVG chart in the chat bubble
(price candles, momentum, volume, funding, two-coin comparison,
picks-vs-resolution accuracy) with a short grounded caption. If the
chart data fails to load, the chat says so plainly with a Retry
button — it never substitutes a text description pretending to be a
chart. Unparseable chart requests ask which chart type instead of
defaulting to a coin.

Accuracy rules: all chart times Central Time (labeled CT, dates on
long spans); % change is first candle open to latest close and says
so; source is labeled from the actual candle source (Coinbase,
Coinbase-aggregated 4h aligned to UTC buckets, or Binance USDT
fallback); volume bars sum buckets including the latest forming
candle (Coinbase quote volume is estimated base x close and labeled);
comparisons align on common candle timestamps; funding/momentum
show as-of times and refetch when stale. The LLM caption is
server-verified: any number not in the chart summary/live context/
facts replaces the caption with the grounded summary.

The accuracy chart + best-numbers facts refresh from the grader via
`update_accuracy_snapshot.py` (deploy.py runs it fail-soft before
every build); the snapshot as-of (CT) and grading basis are printed
on the chart. Tests: `test_chat_charts.py` (known-data math, labels,
the maintainer's exact phrasings, caption verifier).

## Tutorial mode + 2-minute pressure alarm (2026-12-29)

First visit offers a guided tutorial (remembered on-device under the
v2 key, so the 2.0 tour re-offers once; restart anytime from
More -> Tutorial). The 22-step spotlight tour navigates to each
feature in place: premium terminal layout, market momentum gauge,
Home call card, Total Confidence, LOCKED/LEANING/flip meter,
Quantitative regime section, four strategies + selector, 2-minute
end call and pressure bar, Prediction/Perp swipe, Coins, Chart
support/resistance + calls on chart + Expand + Explain, chart
intelligence patterns/annotations, ChartScanAI entry minutes and
phone push, Ask AI charts/best numbers, market selector, collapsible
sections/clickable definitions, locked-call calibration, accuracy
by coin/strategy/regime, and Settings/Notifications.
Next/Back/Skip, progress dots, keyboard arrows/Escape, plain English,
no emojis. Ending the tour restores the prior mode, timeframe,
groups, card/collapse state, chart indicator toggles, chrome
visibility, and scroll position.

The 2-minute end-call banner now shows building picks as well as
locked picks. Each row has a pressure bar: confidence progress from
50% toward the 65% lock, intensified as time runs down, with pulse,
glow, flow, and steam increasing with pressure. At 65% the bar is
full, the row flashes, and an alarm-clock sound plus vibration fire
once per ticker+direction (persisted across reloads). Alarm defaults
on; mute in the banner or Scan alert settings. Browser autoplay
rules mean sound arms after the first user interaction; vibration and
the lock flash still fire if audio is not armed yet.

Premium 2.0 icon (2026-12-29): chrome fang retained on deep
navy/graphite glass with cyan/purple neon rim light, no text.
Preview `assets/fangwire-icon-2-0-1024.png`; installed at
512/192/180/32 + header, manifest updated, cache-busted `?v=fw20`.
iOS caches Home Screen icons: delete the old shortcut and re-add
from Safari -> Share -> Add to Home Screen to see the new icon.

Unlock/reverse (2026-12-29): a 65% lock unlocks only on a strong
opposite move — opposite side >=65% on two consecutive checks, or
>=75% once — then re-locks opposite once (one reversal max, no
flip-flopping). State reads UNLOCKED — REVERSED, flip meter marks
original lock + unlock points, distinct descending alarm, tutorial
explains it. Server settle logger appends `unlock` rows;
locked_calls.py grades original lock, unlock subset, and final call.
Settle-log backtest at implementation: 27 graded locks, 3 unlocks,
original 24/27 (88.9%) -> final 27/27; unlocked originals 0/3,
reversed finals 3/3. Tiny late-window sample, not proof.

## FANGWIRE 2.0 Part C (2026-12-29)

Quantitative section on THE CALL tap-to-expand and coin focus:
worker-computed simplified regime, selected vs competing strategy
support shares (relative support, not win probabilities),
multi-timeframe agreement, cross-asset confirmation, model-vs-market,
uncertainty/sample size, why + contradictory evidence. Display only,
zero scoring weight; full Part B engine is paper-logged as the
regime_selector shadow. Ask AI chip/button: "Why is this prediction
better than alternatives?" grounded in the quant fields. ChartScanAI
alerts carry regime/strategy tags; accuracy monitor splits by
coin/strategy/regime with calibration, coverage, and drift flag.
Experiment registry: ../EXPERIMENTS.md + ../experiments.json.
Detail: ../FANGWIRE_2_0_PART_C.md. Tests: ../test_part_c.py.
