# ChartScanAI — live shift alerts (2026-12-28)

Separate FANGWIRE feature/tab (⚡ Scan). Core app, paper logging and
grading are untouched. the maintainer's ask: trader-consensus indicator combos
for short-timeframe price shifts, notification-style alerts saying which
way and when to enter, especially 15m windows likely to go **against**
momentum. Live reading Coinbase Advanced Trade's public WebSocket.

## Data source: Coinbase public WS, not Alpaca

- `wss://advanced-trade-ws.coinbase.com`, channels `heartbeats`,
  `ticker`, `market_trades`, all 9 coins (`BTC-USD` … `ZEC-USD`).
  **No API key** — verified live 2026-12-28 from this VM: subscriptions,
  ticker snapshots and trade stream all flow unauthenticated.
- Alpaca's crypto websocket requires account API keys, so it cannot be
  a $0 public in-browser feed. Coinbase wins on that alone; it is also
  the same venue family the grader now uses (Coinbase candles).
- REST seed: Coinbase Exchange public candles (granularity 60/300/900,
  `Access-Control-Allow-Origin: *`), fallback `/api/klines` 15m.
  Live trades then build 1m/5m/15m candles client-side; reconnect with
  exponential backoff (1s → 30s cap).

## What traders agree on (evidence-graded)

Consensus across scalping/day-trading sources is consistent on
*structure*, weak on *proof*:

1. **One tool per family, 2–3 total.** Trend + oscillator, or
   volatility + momentum, plus volume. Stacking RSI + StochRSI + MACD +
   CCI is one signal repeated, not confirmation.
   (tapanmeena.com/trading/beginner/06-indicator-combinations;
   secret-terminal.com scalping indicators; mrpnl.com indicator
   combinations academy.)
2. **Named combos:** EMA 9/21 + RSI + volume (baseline);
   Bollinger Bands + RSI (mean reversion: lower-band tag + RSI < 30,
   actionable only on rejection/bounce, middle band = first target);
   VWAP + volume (intraday fair value, reclaim/loss, deviations
   correct); MACD histogram flip + RSI crossing 50 (momentum shift);
   RSI divergence (price lower low, RSI higher low) as exhaustion
   warning. (Sources above; horizontrading.ai day-trading indicators.)
3. **Honest backtests are sobering.** One 7-market, cost-inclusive test
   (websitesandsystems.com, Dec 2026): RSI divergence 4h won 52.8% but
   lost −0.04R/trade after costs; Bollinger swing ≈ random; VWAP
   pullback lost heavily on 5m/15m, mostly to costs. Our own research
   agrees: fade 54.4% over 730d, 56.5% quiet tape; no directional 15m
   signal plausibly clears Kalshi taker fees at ~50¢ (RESEARCH_DEEP_DIVE.md,
   PREDICTION_ALGOS_RESEARCH.md). ChartScanAI therefore reports
   **setup strength (confluence), never a proven win %**.

## Combo implemented (5m candles, signed −100…+100)

| Family | Component | Max |
|---|---|---|
| Volatility | Bollinger %B(20,2) exhaustion | ±26 |
| Oscillator | RSI(14) extreme + curl | ±20 |
| Oscillator | RSI divergence (10-candle) | ±14 |
| Fair value | 8h VWAP deviation stretch | ±15 |
| Trend | EMA 9/21 fresh cross (else alignment ±5) | ±18 |
| Momentum | MACD histogram flip | ±14 |
| Volume | Volume z > 1.5 on directional candle | ±10 |
| Structure | 4h support bounce / resistance rejection | ±14 |
| Order flow | Live taker buy/sell share (market_trades, ~5m decay) | ±10 |
| Shift bonus | Score against 1h momentum → ⚡ SHIFT | ±10 |

Alert at |score| ≥ sensitivity (default 55, slider 35–85), 15-min
cooldown per coin+direction. Alert card: BUY UP / BUY DOWN, ⚡ SHIFT
badge when against momentum, setup strength, exact entry timing,
invalidation (swing ∓ 0.7×ATR), plain-English why bullets.

## Exact entry minutes (the maintainer, 2026-12-28)

Minute = elapsed whole minutes in the quarter-hour window (minute 3
starts 3:00 after open). Live clock in the Scan tab (15-cell minute
track, exact minute highlighted, ★ = planned minute 3, 1s countdown)
and every alert/toast/notification/push state the exact instruction
with CT clock time:

- **WAIT minutes 0–1** — book forming. "ENTER at minute 3 (9:33 AM
  CT) — in 1m 42s."
- **ENTER NOW minutes 2–5** — planned entry minute 3, only with
  setup strength ≥55; otherwise WAIT/recheck by minute 5.
- **LATE minutes 6–9** — enter only with setup strength ≥75;
  otherwise SIT OUT and wait for next window's minute 3.
- **TOO LATE / SIT OUT minutes 10–14** — wait for next window,
  ENTER minute 3 if the setup holds.

JS `csEntryTiming` and Python `chartscanai.entry_timing` are exact
mirrors (boundary + text parity tested in test_chartscanai.py).
Paper log records `chartscanai.entry_minute` (=3),
`.entry_state`, `.entry_at`, `.window_close` alongside the shadow
signal; grader/accuracy monitor unchanged. Toast + optional sound/vibrate/browser Notification
(permission-gated), unread badge on the Scan tab, history on-device
(localStorage, last 30). Watched coins selectable (long-press);
websocket stays up while the app is open so alerts fire from any tab.

## Combo backtest (this build, honest)

Simplified points version of the combo on cached 730d 15m candles,
9 coins, next-candle direction, gross before fees/spread, overlapping
correlated windows (n inflated — treat as directional evidence only):

| Threshold | UP setups | UP right | DOWN setups | DOWN right |
|---|---|---|---|---|
| ≥3 pts | 66,552 | 52.4% | 62,707 | 54.1% |
| ≥4 pts | 39,226 | 53.2% | 36,727 | 54.2% |
| ≥5 pts | 14,226 | 52.7% | 13,756 | 53.1% |
| ≥6 pts | 1,935 | 51.6% | 1,943 | 51.4% |

Against-momentum (⚡ SHIFT) subset at ≥4: shift-up 53.2% (n=39,188),
shift-down 54.2% (n=36,700) — same as overall; the shift bonus is a
label the maintainer wants, not yet a proven filter. Fade-grade accuracy,
consistent with the 54.4% fade backtest; at 50¢ the taker fee alone
needs ~51.75%, so price/entry discipline still decides. Live 5m
scoring is not identical to this 15m backtest — paper-forward alert
logging (server-side) is the future validation step; today alerts log
on-device only.

## 200-day simulated paper trade (2026-12-28)

Full method/results: CHARTSCANAI_200DAY_SIM.md
(`chartscanai_200day_sim.py`). 200 days, 9 coins, Coinbase 5m,
enter minute 3 vs calibrated fair-proxy ask + taker fee: ≥55 alerts
5,198, **54.0% hit, −0.11¢/ct** (UP +1.51¢, DOWN −1.79¢); strong
≥65: 1,922, **55.5%, +1.74¢/ct** (strong UP 57.7%, +5.03¢).
⚡ SHIFT ≈ all alerts (combo is structurally contrarian). Fade
baseline same pricing: 54.8%, +0.88¢/ct. Proxy ask, not measured
edge; paper-forward grading remains the proof path.

## Limits

- Unproven, paper-test, not financial advice. Setup strength ≠ win %.
- Taker flow is Coinbase spot only; VWAP is rolling 8h (crypto has no
  session reset — 00:00 UTC convention varies by venue).
- Browser must stay open for alerts (no push server, $0 constraint).
- Notification API on iOS requires home-screen install + permission;
  in-app toast/badge/vibrate always work.

## Accuracy monitoring (the maintainer, 2026-12-28)

- **Server paper-logging:** the Python scan mirrors the combo
  (`chartscanai.py`, exact JS parity tested) on 5m candles every paper
  scan and logs shadow signal `chartscanai` (value = score/100,
  flagged ≥55, tier shift/with-momentum). The grader reports
  "chartscanai alert |score|>=55" and "chartscanai shift-only" BUY
  UP/DOWN hit rate by direction/tier, deduped by
  coin+window, alongside the core. Accuracy bar (the maintainer 2026-12-29): ≥200 decided, accuracy significantly >50%. Note: scan-side has no live taker flow (client
  adds ±10 flow component), so client alerts can differ slightly.
- **In-app monitor:** 🎯 Accuracy Monitor grades on-device alerts
  against price 15m later: fired / graded / hit rate / BUY UP /
  BUY DOWN / ⚡ SHIFT-only, sample size vs the 200 bar.
- **Tests:** `test_chartscanai.py` — reference math (EMA/RSI/Bollinger/
  VWAP/ATR/MACD hand-checked), synthetic shift setups both directions,
  JS↔Python parity (score 77 both, flow off), candle-building from
  trades vs expected buckets. RSI is EMA-smoothed seeded at 0 (matches
  JS), not Wilder SMA-seeded — labeled, consistent both sides.

## Audit pass (2026-12-28, mistakes found & fixed)

1. Ticker ticks didn't update forming candles (illiquid coins would
   show stale closes) — ticker now ticks candles with size 0.
2. Coin list re-rendered every 5s, killing long-press watch toggle —
   re-renders only on selection/watch signature change.
3. Alert cooldown was in-memory only; reload could re-fire — stored
   alert history now suppresses repeats inside 15m.
4. 15m-fallback seed was silently labeled as 5m indicators — now
   shown as a warning in the live status line.
5. Flow decay comment said "half-life"; it is a 5m decay constant.
6. Known limits kept honest: VWAP rolling 8h (no session), S/R from
   4h extremes incl. current candle, EMA/MACD alignment gives a small
   always-on baseline (±5/±4), sensitivity 55 is a confluence bar
   not a backtest-mapped probability.

## Phone push alerts (the maintainer, 2026-12-28)

Real Web Push, $0: service worker `/sw.js`, VAPID, subscriptions in
Cloudflare KV free tier (namespace `fangwire-push`), sender is the
paper scan (`push_alerts.py`, pywebpush, private key local only).
Anti-spam: strong setups only (push threshold default ≥65), 30-min
cooldown per coin+direction, quiet hours 11pm–7am subscriber tz
(toggleable), test-push button (local notification immediately +
real server push queued for next scan ≤15m).

**iPhone steps for the maintainer:** Safari → fangwire.batchandbuild.workers.dev
→ Share → Add to Home Screen → open FANGWIRE from the Home Screen icon
→ ⚡ Scan tab → 🔔 Phone push alerts → Allow → 🧪 Test push.
iOS 16.4+ required; push does not work from a Safari tab alone.
Android/desktop Chrome: just tap Phone push alerts and Allow.

## Market selector (the maintainer, 2026-12-28)

Settings → **Market you are using** (⚙️ More and ⚡ Scan): Kalshi 15m
(default), Polymarket (global), Polymarket US, Limitless, Spot/Perp.
Persisted on-device (`fangwire-market-v1`), shown in the header chip and
Scan tab; chat commands "use Polymarket", "set market to Kalshi",
"switch to spot/perp" work via the allowlist parser.

Display/alerts follow the selected market: venue ask from `/api/venues`
(Kalshi book from signals), edge = model prob − selected-market ask −
estimated taker fee, alert wording names the market (BUY YES/BUY NO on
Kalshi, BUY UP/BUY DOWN on Polymarket/Polymarket US/Limitless,
LONG/SHORT on Spot/Perp), link-out to the venue. Binary entry-minute
rules (WAIT 0–1, ENTER 2–5 ≥+3¢, LATE 6–9 ≥+6¢, SIT OUT 10–14) apply to
all binary markets; Spot/Perp is continuous (enter on confirmation,
invalidation is the exit, no binary edge invented).

Fee models (checked 2026-12-28): Kalshi taker 0.07·p·(1−p), maker free;
Polymarket global taker 0.05·p·(1−p) BTC 15m / 0.01 other crypto, maker
free, rebates need $200k+ 30d volume (not counted); Polymarket US taker
Θ·p·(1−p), Θ=0.11 default app tier modeled (0.10/0.09/0.0695 higher
tiers/API/new accounts), maker free; Limitless new CLOB taker
5%·(1−p) of trade value (=0.05·p·(1−p)/share), maker free, rebates/LP
rewards not counted. Coverage labeled: Polymarket US 8/9 (no NEAR),
Limitless BTC/ETH only; unavailable coins show the reason + fallback.

Core scoring and Kalshi paper-forward logging/grading are unchanged
whatever display market is selected — the proof stays Kalshi-basis.
Phone push prefs carry the selected market; push title/entry wording
follows it (logged Kalshi edge is only quoted as an edge bar for
Kalshi subscribers).

### Cross-market compatibility (the maintainer add-on, 2026-12-28)
Price differences are always relative to the **selected market**:
venue strip + focus detail + MISMATCHES board show each other venue's
Δ (UP mid − selected UP mid, same 15m window), fee-adjusted all-in
ask (ask + that market's taker fee), and 🏆 cheapest side with the
saving vs your market ("cheapest UP: Polymarket 52¢ + 1.3¢ fee =
53.3¢ vs Kalshi 55.7¢ all-in"). Coverage gaps (PM US no NEAR,
Limitless BTC/ETH only) and stale/down venue sources are labeled.
Spot/Perp reference shows binary venues as context (no ¢ Δ).
ACTION line, model-vs-price mismatch, and BEST EDGE ranking/wording/
link all use the selected market's ask/fee; Spot/Perp has no Best
Edge. The 🧪 mismatch value remains Kalshi-basis (paper-graded
shadow definition, unchanged) and is labeled as such.

## Realtime strategy builder (the maintainer 2026-12-29)

Scan tab **Live Strategy Plan** card builds a full paper strategy from
chart info + algorithm, updating every websocket tick:

- **Setup type** from regime + combo: mean reversion (snap-back,
  shift/fade), momentum continuation, breakout (volume spike + EMA
  cross or support/resistance break, with momentum), or sit out.
- **Entry plan**: exact window minute/clock (WAIT 0–1, ENTER 2–5
  planned minute 3 strength ≥55, LATE 6–9 strength ≥75, SIT OUT
  10–14; Spot/Perp continuous), entry reference price + selected
  market ask, plain-English conditions and reasons.
- **Exit plan**: target (ceiling/floor capped at 2×ATR projection),
  invalidation level, time exit at window close, reversal unlock
  (combo flips opposite at strength 65+, same rule as locked calls).
- **State machine**: WAITING → ARMED → ENTERED (paper) →
  EXITED/EXPIRED, one plan per coin per window, persisted on-device;
  watched coins show compact state rows under the selected coin.
- **Grading**: entered plans graded on-device in the accuracy
  monitor (by setup type) and server-side — `chartscanai.signal`
  logs `plan_state/setup_type/entry_ref/target_level/inval_level`
  into the paper log; grader voice "chartscanai strategy plan
  (entered)". JS/Python parity tested (`test_chartscanai.py`).

Paper only, no orders. Setup strength is confluence, not a proven
win probability; accuracy-only objective, no fee framing.
