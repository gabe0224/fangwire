# FANGWIRE Chart Intelligence Engine (2026-12-29)

Deterministic chart reading, separate from any LLM. Accuracy only,
no fee framing, no emojis, professional neon, plain English.

**Honest headline:** the detectors reliably *describe* shapes
(synthetic known-shape tests all pass, JS/Python parity exact), but
on 730 days of cached candles the patterns are **roughly coin-flip
directionally** at a 16-bar horizon, and they fire often on pure
random-walk noise (74% of noise windows show some pattern, 30% a
"confirmed" one). That is why chart intelligence is a **shadow
read with zero scoring weight** until paper-forward graded proof
earns more. It never changes the core call, score, reliability, or
entry timing.

## Rules that are never broken

- A **developing** pattern is never labeled confirmed. Confirmed
  requires a close through the trigger; a close back through makes
  it **failed**; crossing invalidation first makes it
  **invalidated** (dropped from the read).
- **Confidence = geometry fit** (how cleanly the shape matches its
  definition), explicitly labeled "not a win rate" everywhere.
- **Targets are labeled estimates** (pattern height projected).
  Neutral shapes (symmetrical triangle, range) show both up/down
  estimates and no single target until a boundary breaks.
- **Ask AI cannot invent patterns.** The deterministic reader text
  is injected into chart facts and chat context with the instruction
  that listed patterns are the only ones that may be claimed; the
  worker system prompt (`CHAT_FACTS`) carries the same rule. If no
  pattern is detected, the reader says so and the AI must say so.

## What it detects (`chart_intelligence.py`, mirrored in app JS)

1. **Patterns** (swing-point based, fractal swings k=2, alternating,
   HH/HL/LH/LL/EH/EL labels): bull/bear flags, ascending /
   descending / symmetrical triangles, head and shoulders and
   inverse, double top/bottom, rising/falling wedges, ascending /
   descending / range channels, breakouts and failed breakouts
   (prior 20-candle range). Each carries state
   (developing/confirmed/failed), geometry-fit confidence, trigger,
   invalidation, target estimate, and annotation lines/zones.
   Triangle/wedge/channel boundaries are least-squares fits to the
   last swing highs/lows; slopes are in ATR/bar.
2. **Candlestick formations**: bullish/bearish engulfing, hammer,
   shooting star, doji, morning/evening star, bullish/bearish
   harami. Context-aware: confidence rises at support/resistance
   and in reversal trend context, falls mid-range. The reader notes
   the last candle may still be forming.
3. **Market structure**: swing sequence, BOS (break of structure),
   CHoCH (change of character), unfilled fair value gaps,
   supply/demand zones (tight base before a >=2 ATR impulse;
   fresh vs tested).
4. **Multi-timeframe confluence** 5m/15m/1h/4h/1d: per-timeframe
   trend, top pattern + state, structure, vote; weighted confluence
   score -100..100 (weights 1/2/3/4/5), agreement share, and
   conflicts listed in plain English. Worker `/api/klines` now
   serves 5m (Coinbase granularity 300) for this.
5. **Chart reader**: structured sections — Trend, Structure,
   Patterns, Candlesticks, Support/Resistance, Volume, Confluence,
   What To Watch — generated only from deterministic outputs, plus
   invalidation and the honesty footer. This is the text Ask AI is
   grounded in (Explain button, indicator info, and general chat
   context for the selected coin).
6. **Annotations**: toggleable **Patterns** indicator on the main
   chart, coin focus chart, and fullscreen chart. Solid neon lines
   = confirmed, dashed amber = developing; dotted price lines for
   trigger (acid), invalidation (orange), target estimate (blue);
   supply/demand and FVG zone edges; markers for candlestick
   formations and BOS/CHoCH. Readout panel under each chart shows
   pattern chips with state, confluence score, per-timeframe rows,
   conflicts, volume read, watch levels, and the full reader in a
   collapsible section. Toggle state persists with the other chart
   indicators.
7. **Historical performance + paper logging** (below).
8. **Tests**: `test_chart_intelligence.py` — 15 synthetic known
   shapes detected with correct state, confirmed/failed/invalidated
   transitions, 6 formations, BOS/FVG/demand zone, swing labels,
   confluence + conflicts, reader grounding wording, shadow shape,
   pattern monitor, random-walk false-positive rate, backtest
   smoke, and JS/Python parity (pattern names, states, formations,
   trend, vote, confluence) on 16 fixtures including cached BTC.

## Backtest: detector accuracy on cached candles

Walk-forward: analyze the trailing 120 candles every 8 bars, record
each pattern (deduped per pattern+state within the horizon), grade
direction 16 bars later (15m: 4 hours; 1h: 16 hours) and whether
the target estimate was reached before invalidation. Developing
patterns are graded on their expected direction even though they
never triggered — reported separately from confirmed, because
anticipation is not confirmation. Overlapping windows and shared
market regime mean effective sample size is smaller than n.
Full table: `chart_intelligence_backtest.json`.

15m, 8 coins (BTC ETH SOL XRP HYPE NEAR BNB ZEC; DOGE has no 730d
cache, HYPE cache is shorter), 62,301 windows, baseline up 49.8%:

| Pattern | State | n | Hit % | Avg move (ATR) |
|---|---|---:|---:|---:|
| Rising wedge | developing | 1,911 | 53.4 | -0.08 |
| Falling wedge | failed | 660 | 53.6 | -0.54 |
| Double top | developing | 8,423 | 51.5 | +0.25 |
| Falling wedge | developing | 4,199 | 51.5 | -0.23 |
| Double top | failed | 1,933 | 51.6 | +0.22 |
| Head and shoulders | confirmed | 1,195 | 50.1 | +0.09 |
| Rising wedge | confirmed | 2,612 | 50.1 | +0.09 |
| Head and shoulders | developing | 2,066 | 50.0 | +0.10 |
| Bull flag | developing | 3,927 | 49.5 | -0.06 |
| Bear flag | developing | 3,618 | 49.4 | +0.22 |
| Double bottom | developing | 8,135 | 49.4 | -0.12 |
| Falling wedge | confirmed | 1,810 | 49.2 | -0.11 |
| Double top | confirmed | 3,747 | 48.8 | +0.13 |
| Inverse H&S | developing | 2,177 | 48.5 | -0.24 |
| Breakout up | confirmed | 2,448 | 48.5 | +0.23 |
| Double bottom | confirmed | 3,777 | 48.4 | -0.06 |
| Ascending channel | developing | 2,581 | 47.7 | +0.18 |
| Inverse H&S | confirmed | 1,353 | 47.5 | -0.11 |
| Symmetrical triangle | confirmed | 869 | 47.5 | -0.40 |
| Breakout down | confirmed | 2,468 | 46.8 | +0.09 |
| Ascending triangle | confirmed | 268 | 45.9 | -0.70 |

1h, BTC/ETH/SOL, 6,519 windows, baseline up 49.9%: same story —
best large-n rows are symmetrical triangle confirmed 64.4%
(n=87, small), failed breakout down 57.2% (n=138), head and
shoulders confirmed 54.9% (n=133); breakouts confirmed are poor
(up 39.0% n=218), double top/bottom confirmed 44.8%/45.8%.

Read of the evidence, plainly:

- **No pattern clears a proof bar.** Nothing with large n is
  meaningfully above ~53%, and several confirmed patterns are
  below 50% — confirmation usually arrives after the move, so
  chasing it fades. That matches the existing fade research
  (54.4% over 730d) and the momentum composite's failure.
- **Developing beats confirmed** for double tops and wedges:
  whatever weak information exists is in the shape forming, not
  in the break. Developing is still never labeled confirmed.
- **Flags do not continue** at this horizon (49.5%/49.4% on 15m).
- Target-before-invalidation races look flattering for confirmed
  patterns only because entry is already past the trigger, so the
  target is closer than invalidation. Do not quote race rates as
  accuracy; direction hit rate is the honest number.
- Avg move is in full-series ATR units (approximation), signed so
  positive = favorable. Several >50% hit rows have negative avg
  move (small wins, larger losses).

## False positives on noise

200 random-walk windows (120 candles, 0.4% per-candle vol):
**74% show at least one pattern, 30% at least one confirmed
pattern.** Most common noise detections: double bottom developing
29/200, bull flag 20/200, bear flag 19/200, double bottom
confirmed 14/200, descending channel developing 14/200, double
top developing 14/200, breakout up confirmed 13/200. The detectors
describe geometry; geometry exists in noise. Any future promotion
must beat this base rate on paper-forward data, not on shape
recognition alone.

## Paper logging, grader, monitor

- `signal_engine.py` appends shadow signal `chart_intelligence`
  every scan (15m read blended with 5m+15m confluence when the 5m
  fetch succeeds; the app computes the full 5-timeframe version).
  Value in [-1, 1]: confirmed patterns weigh most, developing
  less, failed patterns vote against their original direction,
  plus formations, structure events, and trend. Zero scoring
  weight; not in shadow consensus.
- Paper log fields (via `shadow.compact_for_log`):
  `chart_intelligence` value plus `.pattern`, `.pattern_state`,
  `.pattern_confidence`, `.trend`, `.confluence`, `.formations`.
- Grader (`signal_engine.py --score`): `chart_intelligence |v|>=0.3`
  joins the accuracy table (deduped coin-windows, UP/DOWN split),
  and a **pattern monitor** prints hit rate by pattern and state
  (`chart_intelligence.pattern_monitor`), developing kept separate
  from confirmed.
- Promotion bar is unchanged: >=200 decided paper windows,
  significantly above 50%, beat-the-mid. Backtest alone does not
  promote; the backtest above argues against promotion today.

## Files

- `chart_intelligence.py` — engine: `analyze`, `multi_timeframe`,
  `chart_reader`, `shadow_signal`, `backtest`, `pattern_monitor`.
- `app/index.html` — JS mirror (`ciAnalyze`, `ciMultiTimeframe`,
  between `/*CI-START*/` and `/*CI-END*/`), annotations, readout,
  Patterns toggle, Ask AI grounding.
- `app/worker.template.js` — 5m klines, chat grounding rule,
  larger chat-context budget for the reader text.
- `signal_engine.py`, `shadow.py` — shadow wiring, log fields,
  grader voice + pattern monitor.
- `test_chart_intelligence.py`, `chart_intelligence_backtest.json`.
