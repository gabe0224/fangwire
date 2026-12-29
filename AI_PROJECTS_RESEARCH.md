# Open-source AI projects research — what complements FANGWIRE (2026-12-27)

*the maintainer: "look for any projects that have used open source free ai to
read graphs or predict stocks/crypto … And program ours to work" +
"I want the ai to compliment [complement] our algo" + "Look at
AllAboutAI-YT, SiddhaBasu, Julian-dev28, PublicDotCom,
strawberryai-lab/berry-predictor".*

**Design rule (the maintainer): AI complements our algo, never replaces it.**
Existing composite / fade / ridge trade-model stay the core. AI enters
as independent second voices: agreement = confidence display,
disagreement = caution flag, shadow-logged head-to-head, zero scoring
weight until ≥200 decided paper windows at ≥55% after fees (same bar
as everything). No paid APIs/keys, no order placement, no recurring
schedule (not approved — `run_scan.sh` is the one command a future
cron would run).

## What we programmed

### 1. CryptoBERT AI social scorer — `ai_sentiment` shadow
- **Model:** `ElKulako/cryptobert` (MIT) — BERTweet-base post-trained
  on 3.2M crypto social posts, head fine-tuned on 2M labeled
  StockTwits posts (Bearish/Neutral/Bullish). Peer-reviewed
  (IEEE Intelligent Systems 2023): macro-F1 ≈58.8% on StockTwits
  *stance* labels — it predicts expressed stance, not returns.
  https://huggingface.co/ElKulako/cryptobert ·
  https://developer.sentic.net/cryptocurrency-sentiment-classification.pdf
- **Serving:** ONNX export (`Circlewet/cryptobert-onnx`, MIT) →
  dynamic INT8 quantization locally (`ai_setup.py`): 476MB FP32 →
  ~120MB, ~234MB RSS, ~10ms/post on CPU. Quantization drift exists
  on neutral-ish texts (documented; shadow grading absorbs it).
  Per-text score cache (`ai_score_cache.json`), batch 32.
- **Aggregation mirrors `keywords.py`** (dedupe, 45-min half-life,
  engagement, reach, 1/√author dampening, cap 5/author/coin) so
  AI-vs-keyword is apples-to-apples. One deliberate difference:
  Stocktwits stream-coin assignment counts (logged `n_stream_only`);
  keyword scorer re-derives coin from text only.
- **Complement framing:** `agree_keyword` / `agree_call` logged every
  scan; note text says AGREES (confidence +) or DISAGREES (caution).
  Grader (`--score`) reports deduped-window Brier, direction
  head-to-head vs keyword social on the same windows, and
  agree/disagree splits. **Not** in shadow consensus, score,
  reliability, or edge.
- **Automation-ready:** runs inside the normal scan
  (`./run_scan.sh` or `.venv/bin/python signal_engine.py`, `--no-ai`
  to skip, forced off on sample feeds). Graceful fallback: missing
  venv/model → per-coin None + note, keyword system untouched.
  A free-tier Cloudflare Worker cannot run a transformer, so the app
  renders the AI line when present in the payload and otherwise says
  plainly that CryptoBERT runs in the Python scan/paper log — never
  faked. (Workers AI binding would change deploy/cost surface;
  needs the maintainer's explicit approval, not done.)
- **Why not FinBERT:** `ProsusAI/finbert` is CC BY-NC-SA
  (non-commercial) and trained on formal financial news — wrong
  register for crypto social slang. `yiyanghkust/finbert-tone` has
  no stated license. DistilRoBERTa-financial (Apache-2.0) is a
  news-headline scorer. FinTwitBERT (MIT) is a plausible challenger
  later; FinTwitRoBERTa-large (MIT, stronger claimed F1, 3× CPU) is
  the A/B candidate if CryptoBERT earns its keep. VADER (MIT) is
  the zero-cost control if we ever need one.
- **Evidence ceiling:** Guégan & Renault (2021), ~1M StockTwits BTC
  messages — sentiment predicts returns up to ~15m but magnitude is
  sub-cost after fees. Expect context/convergence value at most.
  https://www.sciencedirect.com/science/article/abs/pii/S1544612319314199

### 2. LightGBM past-5 challenger — `lgbm_5w` shadow
- **Model:** LightGBM (MIT, https://github.com/microsoft/LightGBM),
  shallow/regularized (depth 2, 7 leaves, 100 trees, lr 0.05,
  min_child 1000, λ=20) on the **same 20 past-5 features** as the
  ridge trade model. FreqAI's *pattern* (sliding retrain,
  walk-forward) borrowed; Freqtrade itself not adopted (GPL-3.0,
  bot architecture mismatch). https://github.com/freqtrade/freqtrade
- **Backtest** (`lgbm_challenger_backtest.py`, identical rows/folds
  to `trade_model_backtest.py`, expanding walk-forward, n=393,457
  OOS): ridge 52.17% / Brier 0.24923 / AUC 0.5313 / selective
  |p−.5|≥.05 56.04% (9.4%). LightGBM d2: **52.27% / Brier 0.24915 /
  AUC 0.5330 / selective 56.12% (9.0%)**. 50/50 blend selective
  **56.39% (8.8%)**, Brier 0.24916. Three pre-registered configs all
  reported; gains are **marginal** — variance control matters more
  than model class at this signal size (consistent with
  G-Research 15m competition topping out at corr 0.0326).
- **Ships as second voice** because it beats ridge OOS on
  Brier/AUC/selective, but only just: agreement with ridge =
  confidence display, disagreement = caution, blend P(up) logged.
  Trees exported to 9KB nested arrays (`lgbm_5w_trees.json`),
  pure traversal in Python + Worker (parity verified exact on
  synthetic candles), zero runtime dependencies. Not in consensus.
- Candle-only features are trainable today; social/AI/Kalshi-mid
  training features are not (no historical archive) — the AI shadow
  paper-log is how that dataset gets built for a v2.

## Chart-reading AI — researched, mostly rejected
No open-source chart-reading model has credible fee-aware OOS
evidence of a tradable 15m crypto edge.
- **Jiang–Kelly–Xiu "(Re-)Imag(in)ing Price Trends"** — canonical
  CNN-on-chart-images result, but daily cross-sectional equities
  (decile long/short), not single-asset 15m binary. Tiny CNNs
  (~72k params in reimplementations) are CPU-trivial; best template
  *if* we ever train our own on FANGWIRE windows, with a numeric
  twin as control. https://github.com/shanyuzhang/price-trends-cnn-ashares ·
  https://github.com/jiahaoli57/finol (MIT benchmark lib)
- **15m candlestick CNN paper** (MOEX futures): held-out acc 0.552,
  AUC 0.557, fee-aware validation explicitly pending — thin.
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6506658
- **Pattern detectors (YOLO etc.):** detect shapes well; the one
  honest test (YOLO11n, chronological split) found pattern labels
  add +0.0036 next-day direction accuracy, p=0.443 — null. Ultralytics
  YOLO is AGPL-3.0. Computing patterns from OHLC directly is cheaper
  and exact. https://huggingface.co/rohanjain2312/candlestick-pattern-recognition-system-yolo
- **VisualRAG/DINOv3 SMC embeddings:** strong pattern-label F1, no
  trading backtest, license unstated — descriptive only, not adopted.
  https://huggingface.co/AhmedBouhlal/visualrag-smc-dinov3
- **Vision LLMs (QuantAgent, VISTA, Qwen2.5-VL):** cost/latency/
  nondeterminism/memorization risk; causal cost-aware audits show
  VLM arms collapsing below simple rules. Explanation layer at most.
  https://arxiv.org/abs/2509.09995v1 · https://arxiv.org/abs/2505.18570
- **Renderer-invariance warning:** chart CNNs degrade badly when the
  same window is redrawn in another style; numeric twins don't.
  https://arxiv.org/abs/2612.22999v1

## Foundation time-series models — watch-list, not adopted
- **Kronos** (MIT, https://github.com/shiyu-coder/Kronos): decoder
  transformer over tokenized OHLCV, 12B K-lines claimed, mini 4.1M /
  small 24.7M / base 102M. AAAI 2026; RankIC ~0.027 absolute.
  Independent walk-forwards: direction ≈ coin-flip, overconfident,
  worse than persistence on MAE; acknowledged normalization-leakage
  bug in fine-tuning. Only candidate worth a future shadow log
  (sampled P(up) vs HAR-vol baseline), judged post-cutoff.
- **Chronos-2** (Apache-2.0, 120M) / **TimesFM 2.5** (Apache-2.0):
  strong generic forecasting, not market-microstructure; price
  quantiles ≠ calibrated P(up vs strike). **Moirai 2.0**: CC BY-NC,
  skip. **Darts TFT/N-BEATS** (Apache-2.0): train-from-scratch,
  data-hungry, wrong tool for binary 15m direction.
  https://github.com/unit8co/darts

## Multi-agent LLM frameworks — rejected for live use
- **TradingAgents** (Apache-2.0, very popular): dozens of LLM calls
  per decision, daily-equity design; reproducibility study failed
  to beat buy-and-hold with ±3–4% run variance.
  https://github.com/TauricResearch/TradingAgents
- **FinGPT / FinRobot** (MIT/Apache-2.0 code): 7B-class bases don't
  fit the VM usefully, evaluated on NLP benchmarks not PnL.
  https://github.com/AI4Finance-Foundation/FinGPT ·
  https://github.com/AI4Finance-Foundation/FinRobot
- Transferable idea only: LLM upstream for information extraction
  (explicit buy/sell signal vs noise) feeding a deterministic model
  — optional garnish, not core, and only if free/local.

## Named projects (the maintainer's list, investigated 2026-12-27)
Read-only investigation (GitHub API/READMEs/source); **no repo code
executed, no code copied**. License rule applied: only
permissively-licensed code may be reused; everything else is
clean-room idea reimplementation or reject. Full pattern: several
repos claim MIT/"open-source" in prose with **no LICENSE file** —
that is not a license.

### AllAboutAI-YT — https://github.com/AllAboutAI-YT
- **kalshi-btc15-ml-experiment** (15★, Aug 2026) — the best find.
  Leakage-safe KXBTC15M ML: features stop t-600s, market-anchored
  corrections (Platt/offset logistic+LightGBM/XGB on market logit,
  50% shrink back to market), expanding walk-forward, 1-day purge,
  7-day lockbox, day-clustered CI. Lockbox log-loss 0.516982 vs
  market 0.518414, **CI crossed zero — author: "not proof of
  durable alpha."** No fees/executable PnL. License: MIT text +
  no-third-party-data clause = **license-clean code reuse with
  attribution**. Borrowed: anchored-correction framing (already
  kin to our `calibration_shrink`), one-row/window/checkpoint
  grading (our grader now dedupes AI/LGBM per coin-window),
  purge/lockbox discipline. https://github.com/AllAboutAI-YT/kalshi-btc15-ml-experiment
- **polymarket_bot_beginner** (no license): late-window convergence
  scalping 0.85-0.98 final 35s; own result **lost ~$10/54 fills,
  89% WR vs ~92% breakeven** — evidence against naive taker
  convergence. Idea → our `late_favorite` shadow (below).
- **jane-street-secret-ai-trading-skills** (explicit no-license,
  title bait): preregistration/purge/lockbox-once research contract
  — adopted as process idea only.
- **beat-the-market / agentic-ai-trading-for-beginners** (no
  license): "no position" + reference-price/fee-EV discipline;
  leveraged execution recipe — guardrail pattern only, skip.
- **sikt-seals** (no license): hash/timestamp-sealed forecast log —
  tamper-evident paper record idea for future social snapshots.

### SiddhaBasu — https://github.com/SiddhaBasu
- **kalshi-bot** (17★): full-stack KXBTC15M, GBM digital-option +
  XGBoost 22 causal features (distance-to-strike, quote staleness,
  TWAP distance, book imbalance, taker ratio logged), Platt
  calibration, fee model, paper fills vs ask ladder. **No LICENSE
  file** despite MIT badge → idea only. Headline Brier 0.131 vs
  market 0.149 is **row-aggregated (~57k snapshots, not per-window)**
  and inflated; author's live paper Brier 0.22-0.24 is the honest
  number. Safety: unauthenticated FastAPI CORS-* bound 0.0.0.0 —
  never deploy as-is. Borrowed ideas: taker-ratio feature
  (`taker_flow_divergence`), quote-staleness/TWAP-distance logging
  candidates, feature-parity audit, Brier-with-CI per cohort.
  https://github.com/SiddhaBasu/kalshi-bot
- **StockPricePrediction**: 2024 LSTM price-level demo, no baseline
  — skip.

### Julian-dev28 — https://github.com/Julian-dev28
- **sentient-market-reader** (15★, stale Apr 2026): Kalshi BTC 9-state
  Markov momentum + timing/price-cap/blocked-hour gates. README
  claims MIT, **no LICENSE file** → idea only. Headline 93-98% WR
  in-sample/overfit (147 trades, gates tuned on evaluated sample,
  WR at 65-73c meaningless without payout/fees); author earlier
  admitted edge unproven. Live-order daemon + private key on disk —
  safety reject. Markov persistence/gap = future shadow hypothesis
  only, pre-registered. https://github.com/Julian-dev28/sentient-market-reader
- **pathiel** (36★, **MIT with LICENSE file**): Hyperliquid MCP,
  read-only research server separated from order tools, graded-call
  record, honest "no demonstrated edge". License-clean; borrow
  architecture/record-keeping patterns, not signals/defaults.
- density-market-researcher / copycat / aomi-trader /
  polymarket-api-toolkit: no LICENSE files; verify-prior-calls
  journal + replay-through-own-fees ideas only; LLM-confidence
  auto-execution is an anti-pattern we reject.

### PublicDotCom — https://github.com/PublicDotCom (Public.com)
- Official API/SDK/MCP expose **the same Kalshi 15m contracts**
  (KXBTC15M etc.) at ~2c/contract extra fees, personal-use terms,
  full-authority secret. **Not an independent venue** — must never
  feed our cross-venue mismatch strip. SDK/MCP/CLI are Apache-2.0
  (license-clean) with good order-gate patterns (server-side limits,
  preflight, read-only mode) if execution is ever considered —
  the maintainer approval + account required, not done.
  https://github.com/PublicDotCom/publicdotcom-py
- **15-minute-prediction-market-bot** (no LICENSE despite
  "open-source" prose): default rule buy either side 80-90c in
  final 2m. No performance claims; likely fee-eaten at ~2c fees.
  Idea → `late_favorite` shadow baseline (below), graded at Kalshi
  asks+fees. Worst-case daily-loss accounting idea noted.

### strawberryai-lab/berry-predictor
- https://github.com/strawberryai-lab/berry-predictor — BTC
  Polymarket 15m LLM-in-the-loop journaling experiment, **no model
  in code** (Claude Code /loop reasons + recalibrates), **no
  license**, single commit Mar 2026, dormant, 7★. Headline 58%
  doesn't reconcile with its own journal (66 entries, 57.6%,
  Wilson CI ~45-69%, market baseline already >50%); no fees/spread/
  calibration; exit management *subtracted* vs hold in its own
  data. Dashboard server unauthenticated/CORS-open. Reject as
  model/code/evidence. Clean-room ideas only: taker-flow
  divergence, OI x price quadrants, ATR-normalized lead,
  regime/abstain gate, exit counterfactual ledger.

### Integrated from named projects (shadow, clean-room)
- **`taker_flow_divergence`** (berry/SiddhaBasu feature idea,
  standard formula): taker-buy ratio + slope last 3 completed
  windows vs price direction; divergence flagged, value leans with
  flow. Python scan (Binance taker volume); app labels null
  (Coinbase candles). Not in consensus/score.
- **`late_favorite`** (PublicDotCom bot default + AllAboutAI
  convergence, standard rule): favorite ask 80-90c in final 2m →
  directional shadow value with breakeven win-rate after fees
  logged; graded generic |value|>=0.3. Python + Worker. Expected
  fee-eaten — falsifiable baseline, not a recommendation.
- Process: deduped one-row-per-window AI/LGBM grading (AllAboutAI
  checkpoint discipline). Everything else documented reject/
  watch-list above with reasons.

## Limitations / next step
- CryptoBERT predicts stance, not returns; INT8 drift on neutrals;
  Stocktwits sample is ranked/thin and permabull; no historical
  social archive → AI feature can only be paper-forward tested.
- LightGBM gain over ridge is marginal and config-adjacent; blend
  selective gain could be noise. Paper log decides.
- App cannot run CryptoBERT (Worker); AI sentiment lives in Python
  scan + paper log until/unless the maintainer approves a publishing path
  (Workers AI binding or VM-published JSON + schedule).
- **Update 2026-12-27:** the maintainer approved paper-forward scans every
  15m logging only (cron fangwire-paper-forward ~:03/:18/:33/:48 CT)
  and AllAboutAI integration + AI-ENHANCED educated blend + Ask
  FANGWIRE AI chat with HUD control. See DESIGN.md for numbers:
  AllAboutAI correction beats proxy mid (CI excludes zero, HYPE
  excepted); blend term neutral; social tilt paper-forward only.
