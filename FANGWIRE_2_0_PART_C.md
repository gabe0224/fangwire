# FANGWIRE 2.0 Part C — App integration, ChartScanAI connection, accuracy monitor, experiment registry

Build deployed: **2026-12-29 04:08 CT** at
https://fangwire.batchandbuild.workers.dev/ (`/api/version` verified;
bare `/` briefly served the prior build from edge cache, cache-busted
fetch showed the new build — the app's own version check reloads it).

Accuracy-only throughout: no fee framing in any new string. No emojis
in new UI. Professional neon styling reuses the existing gloss/acid
system. Every new technical term is clickable plain English
(regime, strategy, fade, shift, sit out, multi-timeframe, cross-asset,
uncertainty, volatility, drift, coverage).

## Coordination with Part B

`regime_strategies.py` (Part B) landed from parallel work during this
build. It is a Python paper-log engine: 11 regimes, strategies
momentum_continuation / mean_reversion / breakout / no_trade, selector,
cross-asset features, logged as shadow signal `regime_selector`
(zero weight). The Worker cannot run that engine, so the live app
quant section is a **simplified worker-computed counterpart** from the
existing signals data, labeled as such in the UI and in
`EXPERIMENTS.md`. When a payload carries the Part B
`regime_selector` shadow, the quant section surfaces its regime,
strategy, p(up), and transitioning flag. Strategy vocabularies differ
by design: live display uses momentum / fade / shift
(against-the-crowd, the maintainer's signal) / sit_out; Part B uses
momentum_continuation / mean_reversion / breakout / no_trade. They are
registered as separate experiments (`quant_regime_display` vs
`regime_selector`) so neither inherits the other's evidence.

## 1. App quantitative section

Worker: `quantAnalysis(s, allSignals, candles15)` in
`app/worker.template.js`, computed after core + shadow, attached as
`s.quant` on `/api/signals`. It feeds nothing back: score, call,
reliability, edge, logging, and grading are untouched.

Per coin:

- **Current regime** — trending up/down, volatile trend, stretched
  up/down (range), quiet range, mixed range, or transition
  (15m vs 1h conflict), with trend, volatility (mean 15m range %),
  and stretch readings in plain English.
- **Selected strategy + competing probabilities** — momentum
  continuation, mean-reversion fade, against-the-crowd shift, sit out.
  Percentages are **relative support shares summing to 100, explicitly
  not win probabilities**, each with direction and a plain-English bar.
- **Multi-timeframe agreement** — 15m chart, 1h chart, social votes
  with scores; all-agree / majority / conflict label.
- **Cross-asset confirmation** — how many of the other 8 coins lean
  the same way, BTC direction called out.
- **Model-vs-market** — model % up vs market mid %, disagreement pts,
  or an honest no-market/listing label.
- **Uncertainty / sample size** — HIGH/MEDIUM/LOW with reasons
  (timeframe conflict, thin social sample, no live market, high
  volatility, no dominant strategy), social authors/posts, candle
  count, and core graded n from the accuracy snapshot.
- **Why + contradictory evidence** — generated from the same fields,
  including when the selected reading opposes the core call or favors
  sitting out (core call unchanged, display only).

Placement: THE CALL card tap-to-expand (call and SIT OUT rows) under
"Quantitative — why, and what argues back", and in the coin focus
detail. Client-side `fwQuantDerived` covers stale payloads without
`s.quant`.

Ask AI: suggested chip and in-section button, exact question
**"Why is this prediction better than alternatives?"** Chat context now
carries a compact `quant=[...]` line per coin; worker `CHAT_FACTS`
instructs answering only from those fields (selected vs strongest
alternative shares, regime, agreement, model-vs-market, uncertainty/
sample, contradictory evidence) and saying plainly when it is **not**
clearly better. Rule-based fallbacks (worker + app) answer from the
same fields when the LLM is unreachable. Live test 2026-12-29: BTC
shift 35% vs momentum 32% — the AI correctly concluded "not clearly
better than the alternatives" with the contradictory evidence named.

## 2. ChartScanAI connection + accuracy monitor

- Alerts now carry `regime`, `regimeLabel`, `strategy`,
  `strategyLabel` (simplified tag from the indicators already
  computed: `csRegimeStrategy` in app, `regime_strategy` mirror in
  `chartscanai.py`, so the Python paper-log shadow signal carries the
  same fields). Display/logging only; score, strength, entry timing,
  and flagged status unchanged. Alert cards show
  "Regime: … · Strategy: …" with clickable terms.
- Accuracy monitor (`csAccuracyMonitor`, pure function) now reports:
  - hit rate **by coin**, **by strategy**, **by regime**
    (pre-2.0 alerts group as "untagged (pre-2.0)", never dropped);
  - **calibration**: hit rate by setup-strength bucket
    (under 55 / 55–64 / 65–74 / 75+), with the explicit note that
    strength is confluence, not a percent chance — calibration asks
    whether stronger buckets hit more often;
  - **coverage**: graded/fired %, pending count, distinct
    coins/strategies/regimes; on-device store raised 30 → 200 alerts
    (history still renders latest 30), server paper log remains the
    full record;
  - **drift flag**: recent 20 graded vs overall hit rate; warns at
    ≥15 pts below (needs ≥10 recent graded, otherwise labeled too
    early), notes ≥15 above without encouraging sizing up.

## 3. Experiment registry

`EXPERIMENTS.md` + `experiments.json` (33 experiments: core call,
quant display, regime_selector, ChartScanAI, shift_watch, fade,
trade model, LightGBM, AI voices, settlement, locked/late calls, and
every shadow signal). Each entry: status, hypothesis, evidence,
scoring weight (0 for everything except the core call).

Promotion criteria (all required): ≥200 decided; hit rate >50% with
**cluster-aware** CI excluding 50%; **beat-the-mid** at the same
decision minute; **calibration** (bucket monotonicity + Brier no worse
than mid); paper-forward or locked out-of-sample evidence only; one
pre-registered versioned change at a time.

No silent production changes, documented in both files: core scoring/
thresholds/weights/logging/grading never change silently; every
production-affecting change is pre-registered, versioned (v2 beside
v1), announced with a build stamp; shadow/display voices stay at zero
weight until criteria are met and recorded; reverts are recorded with
reasons.

## 4. Verification

- `test_part_c.py` — registry sync (ids/statuses/weights/criteria),
  Python regime/strategy, worker+app quant via node harness (shares
  sum to 100, conflict regime, cross-asset, model-vs-market,
  uncertainty/sample, why/contradictory, HTML contents), accuracy
  monitor splits/calibration/coverage/drift, JS/Python tag parity,
  wiring + no-fee-framing checks. **All pass.**
- `test_chartscanai.py` — existing parity/timing/market tests still
  pass after the regime/strategy fields were added.
- Deploy: `app/deploy.py` status 200, build stamp 2026-12-29 04:08 CT.
  Live `/api/signals` verified: all 9 coins carry `quant` (e.g. BTC
  Trending down, shift 35/32/30/3, MEDIUM; XRP BUY DOWN momentum 52%).
  Live chat question verified grounded (above).
- Not verified: phone-size tap path on the maintainer's iPhone (no live
  browser in this subagent). Server/harness verification only — the
  quant section sits inside the existing card expansion, so the tap
  path is unchanged, but on-device confirmation is still the maintainer's.

## Files changed

- `app/worker.template.js` — quantAnalysis, chat facts + fallback.
- `app/index.html` — quant section/CSS/terms, THE CALL + focus
  placement, Ask AI chip/button/context/fallback, ChartScanAI
  regime/strategy tags, accuracy monitor tables, 200-alert store.
- `chartscanai.py` — `regime_strategy` mirror; signal fields.
- `EXPERIMENTS.md`, `experiments.json` — new registry.
- `test_part_c.py` — new harness.
- `app/worker.js` — rebuilt by deploy.py (build 2026-12-29 04:08 CT).
