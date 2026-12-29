# settle-v1 shadow + late-window logger (2026-12-29, keyless)

External proposal relayed by the maintainer: better price data, not more
signals. Implemented keyless; **no Kalshi API key available and none
requested in chat** — auth path is key-ready via secure vault only.

## What runs
- `settle_predictor.py daemon` via `run_settle_logger.sh` (restart
  loop; this VM has no systemd user bus / crontab). Started
  2026-12-29 09:16 UTC, pid in `settle_logger.out`.
  Stop: `pkill -f run_settle_logger; pkill -f "settle_predictor.py daemon"`
  Restart: `setsid nohup ./run_settle_logger.sh >> settle_logger.out 2>&1 &`
- Polls minute 8–15 every 15s (5s in final minute), sleeps otherwise.
  Poll takes ~6s (parallel fetches).
- Logs `settle_log.jsonl`: per-minute snapshots (min 8–14), first
  ≥65/75/85% crossing per coin+window, final-minute closing-average
  estimate (`final_avg`, minute ≥14.8). Crossings only evaluated with
  7–420s left (live.py evaluate window, adapted).
- `python3 settle_predictor.py score` — calibration by cutoff 65/75/85,
  Brier, counted in windows (coins cluster), graded on **Kalshi
  official settled results** (public REST `result`/`expiration_value`,
  verified live 2026-12-29; cached in `settle_results_cache.json`).
- Also a `settle_v1` shadow signal in every paper scan
  (`shadow.settle_v1_signal`, compact-logged with p_up/p_model/
  market_mid/confidence/flagged/n_venues). Zero scoring weight.
- Order-book imbalance: already shadow (`book_imbalance`, Coinbase
  depth) and present in paper log — verified 2026-12-29. Zero weight.

## Model
P(up) = 0.75·Kalshi mid + 0.25·settlement model. Weights are a
starting guess (predictor.py from the proposal was not received);
both parts logged separately so weights refit on our own windows
after 200+. Settlement model: Φ(ln(spot/strike)/√(vol²·t_eff+basis²)),
t_eff = τ−40s TWAP variance (τ>60s), τ³/3 inside final minute.
Final minute: known fraction f of closing average locked,
expected avg = f·avg_so_far + (1−f)·spot, remaining sd =
spot·√(vol²(1−f)³/3 + basis²) — partial-average variance model from
live.py prob(), math checked (f→1 ⇒ p→0/1 by locked average;
distance dominates as τ→0). Vol = realized 1m Coinbase, per window.
Spot = median of Coinbase/Kraken/Bitstamp/Gemini public mids where
listed (4 venues majors, 1–2 HYPE/BNB). **BRTI estimate, not BRTI** —
basis sd 4bp assumed; near strike this is the main error source.
Stale Coinbase tick >15s rejected (live.py WS used 3s; REST reality).

## live.py review (adapted / not adopted)
- Adopted: prob() final-minute partial-average variance, LEVELS
  65/75/85 first-crossing logging, evaluate-left window, stale-tick
  reject, official-result scoring, window_end-validated final average
  (samples only inside [close−60s, close]).
- Not adopted: 2s market polling × 9 coins REST = 270 Kalshi req/min
  + venue load — rate-limit risk keyless; 15s/5s-final is respectful
  (~36 Kalshi req/min). WS architecture (market 2s/vol 60s/decide 1s)
  needs the authenticated feed below.
- Index IDs per coin: BRTI is BTC-only naming; each coin settles on
  its CF Benchmarks index (e.g. ETH-USD RTI). Our estimate is
  per-coin multi-exchange median regardless.

## What a Kalshi API key would unlock (secure vault flow only)
Authenticated WebSocket: real BRTI/index stream ~1/s (replaces spot
estimate — matters most near strike), order-book deltas (true
imbalance), 1s decide loop. Requires API key + RSA private-key
request signing. **Never paste keys in chat** — secure vault capture
only, if the maintainer chooses to create one.

## Social separation
Paper scan (~3 min, social fetch dominated) is untouched; settle
logger is fully decoupled (no social, ~6s polls). Decoupling social
from the core scan itself is NOT trivial without changing paper-log
semantics (social is 25% of core score) — proposed, not done: split
buzz/social fetch into its own slower cron writing cache the scan
reads. Needs the maintainer's call since it changes core inputs' freshness.

## StrikeLine states + 2-min end call in app (2026-12-29, build 03:26 CT)
- Home cards, SIT OUT rows, focus: 🔒 LOCKED (first ≥65% settle-P
  crossing freezes direction, persisted per ticker on device),
  LEANING ≥55%, SIT OUT below; flip meter (now vs lock tick),
  ⚠️ UNDER PRESSURE when locked side <55%, FLIPPED <50%.
  Settle P = 0.75·Kalshi mid + 0.25·settlement model (same blend
  as logger; server locks from minute 8, in-app at first observation).
- 🔒 Locked-call calibration panel: 60/70/80/90%+ buckets from
  `update_lock_calib.py` snapshot (run before deploy), graded on
  official results; 0 graded at launch, fills as windows settle.
- ⏱️ 2-MINUTE END CALL banner above THE CALL in final 120s:
  BUY YES/NO direction, confidence %, ask ¢, seconds ticking 1s,
  honest near-settlement label, no profit promise. Signals poll
  10s final 2m (worker TTL 8s final 2.5m).
- Server: settle logger appends `type=late_call` first poll inside
  120s with conf ≥65% (call/conf/ask/sec_left); `score` grades
  late accuracy overall + by minute on official results.
- Push: ⏱️ toggle in Scan alert settings, default OFF
  (`prefs.latePush`); daemon sends via push_alerts.maybe_send_late,
  quiet hours + one-per-ticker dedupe.
- Flow polish (build 03:29 CT): top Prediction/Kalshi bubbles replaced
  by Kalshi/Crypto.com-style underline swipe tabs (Prediction·market /
  Perp·tf, sliding neon indicator); swipe left/right on the bar or
  main content switches mode (sheets/chart/coin-swipe panels excluded,
  click suppressed after swipe). Collapsible sections with chevrons,
  remembered in fw_collapse_v1: THE CALL, SIT OUT, MISMATCHES,
  TRADE MODEL, PERP BIAS, Momentum, Chart, Feed, Context, Sources,
  Locked-call calibration (defaults collapsed: calibration, feed,
  trade model). Verified phone-size 390×844 headless screenshot +
  DOM (21 collapse controls) and JS harness.
