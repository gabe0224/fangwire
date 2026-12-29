# Scan Playbook — keyword-convergence social scan
*The exact repeatable procedure Muse follows each scan. Written 2026-12-26
per the maintainer's direction; buzz-source stack added 2026-12-26 after the
source shootout (SOURCE_SHOOTOUT.md). NO schedule exists yet — the maintainer
has not approved recurring scans (his 2026-11-24 "stop the market scans
unless i ask" still stands). This playbook is what a future scheduled
scan would follow if he says yes. Until then it runs only when he asks.*

## Ground rules
- **Read-only viewing only** on the maintainer's connected Instagram / Facebook /
  Threads: search and read conversations, posts, comments. Never post,
  like, comment, message, follow, or change anything.
- No order execution, ever. Output is calls + reasons; the maintainer taps.
- Same procedure every scan — keyword counts are only comparable
  scan-to-scan (velocity baseline + buzz baseline!) if the searches
  stay identical.
- Honest labeling: if a source fails or returns nothing, say so in the
  report. Never pad the feed with invented posts.

## Step 0 — Engine-direct buzz sources (automatic, Python)
The engine pulls these itself each scan via
`buzz_sources.collect_buzz()` — Muse does not fetch them by hand.
All free/keyless, cached, failure-isolated (one failing never crashes
a scan; failures are reported, not hidden):
- **Stocktwits** per coin (BTC.X … ZEC.X): messages last 15m/60m,
  Bullish/Bearish self-tags, and the raw posts, which merge into the
  keyword-scorer input alongside social_feed.json posts.
- **4chan /biz/ catalog**: live threads + threads active in last 1h
  per coin (volume only, never direction).
- **Hacker News Algolia**: keyword hits last 1h/6h per coin
  ("bnb" is Airbnb-contaminated — baseline-relative only).
- **Wikipedia pageviews**: daily views per coin article (slow
  context; daily granularity only, not spike-scored).
- Existing free_feeds.py: Fear & Greed, CoinGecko trending (context).
- Second-hunt context feeds (free_feeds.py, 2026-12-26, printed not
  scored): **OKX long/short account ratio** per coin (5m; also written to
  paper log as `okx_ls_ratio` for v2 evaluation), **Deribit** BTC/ETH
  DVOL + BTC put/call OI/volume, **DeFiLlama** stablecoin total + 1d/7d
  change, **mempool.space** BTC fees/pending txs, **CoinCodex** BTC price
  cross-check (redundant price feed — no sentiment data; Stocktwits is
  the social source, CoinCodex is not). Unusual Whales rejected: US
  options flow, crypto endpoints only on $375/mo API Advanced. Whale
  Alert rejected: no free API ($29.95/mo). See SOURCE_SHOOTOUT.md.
Per-coin volumes feed `buzz.py` unusual-buzz detection (robust z vs
rolling baseline in buzz_baseline.json; watch z≥2, spike z≥3).
Do NOT hand-scrape Google Trends (429-blocked), DuckDuckGo (bot
challenge), Bing counts (total-web numbers, freshness ignored), or
BitcoinTalk (near-empty) — tested and rejected, see SOURCE_SHOOTOUT.md.

## Step 1 — Search connected accounts (social.search, read-only)
Coins: BTC, ETH, SOL, HYPE, XRP, NEAR, BNB, ZEC.
Run 3 searches (recency ranking, since = today minus 1 day, top 25 each):
1. `["Bitcoin BTC price", "Ethereum ETH price", "Solana SOL price"]`
2. `["XRP Ripple price", "Hyperliquid HYPE token", "NEAR Protocol token"]`
3. `["BNB Binance coin", "Zcash ZEC price", "crypto market sentiment"]`
Plus, if a coin is moving hard (>2% in 1h), is flagged BUZZ WATCH/
SPIKE by buzz.py, or the maintainer named it, one extra targeted search for
that coin with directional terms, e.g.
`["Solana dump liquidation", "SOL breakdown support"]` — and note in
the report that the extra search was run (it inflates that coin's
mention count vs baseline; the buzz z for social_mentions that scan
is not comparable).

## Step 2 — Search forums / web (browser.search)
2 searches, news vertical where apt:
1. `crypto market momentum Bitcoin Ethereum Solana today` (news)
2. `TradingView ideas <hottest coin> analysis` — TradingView has no API;
   its Ideas/forums are a keyword/idea source read via search results,
   not a live feed. The engine replicates TradingView-style indicators
   (EMA/RSI/MACD/VWAP) from Binance klines.
Note: Reddit and CryptoPanic public endpoints are 403-blocked from this
host (tested 2026-12-26) — do not rely on them; web search snippets that
surface Reddit/forum threads are fine as posts with platform "forum".

## Reddit — PENDING the maintainer's decision (do not improvise a route)
the maintainer said "we probably need Reddit" (2026-12-26). Findings in
SOURCE_SHOOTOUT.md: every keyless route is dead from this host (RSS
404, old.reddit login wall, .json 403, Arctic Shift down since
2026-12-17, PullPush 429), and Reddit reportedly stopped accepting
new public API requests 2026-10-31 (remaining public access ends
March 2027), so a fresh free "script" app registration likely won't
work. **Until the maintainer decides** (check for an existing approved app
of his → credentials via secure vault/connector only, never chat,
never his password; or skip Reddit), do not scrape Reddit, do not
create any account/app, and do not treat web-search snippets as a
Reddit feed beyond Step 2's forum-snippet rule. If access ever
exists, the design is ready in SOURCE_SHOOTOUT.md: poll
r/CryptoCurrency, r/Bitcoin, r/ethereum, r/solana, r/XRP,
r/NearProtocol, r/bnbchainofficial, r/zec, r/SatoshiStreetBets,
r/CryptoMarkets `/new` + `/comments` (20 req/scan, far under the
100 req/min OAuth limit), convert to social_feed.json format,
platform "reddit", same keywords.py scorer, `reddit_mentions` buzz
series in buzz.py. Recheck Arctic Shift in a few weeks — if it
revives it slots in the same way with no redesign.

## Step 3 — Write social_feed.json
Path: `~/workspace/crypto-signal-algo/social_feed.json`
Schema (exact):
```json
{
  "generated_at": 1798240000,
  "source": "muse scan: connected IG/FB/Threads read-only + web/forums",
  "posts": [
    {
      "author": "handle_or_name",
      "platform": "instagram|facebook|threads|forum|web",
      "ts": 1798239600,
      "text": "full post/comment text, unedited",
      "likes": 42,
      "comments": 11,
      "followers": 3200,
      "url": "https://..."
    }
  ]
}
```
Rules:
- `text`, `author`, `ts` (epoch seconds) required; likes/comments/followers
  optional (default 0/0/100). Include engagement when the source shows it.
- Only posts from the last ~3 hours (older posts decay to near-zero anyway;
  the 45-min half-life means a 3h-old post counts ~1/16).
- Copy text faithfully — do not summarize into the text field; keyword
  counting needs the original words. (Search-result summaries that quote
  the post are acceptable; note platform "web" if it's a snippet.)
- Dedupe obvious repeats across platforms (same author + same text);
  the engine also dedupes and dampens repeat authors.
- Aim 30–80 posts total. Fewer is fine — thin data scores near zero by
  design (confidence scaling), and NO DATA is shown, never faked.
- Do NOT include the maintainer's own posts. Do NOT include anything private
  (DMs, non-public group content about people) — public market chatter only.
- Stocktwits posts are added by the engine (Step 0), not by hand —
  do not copy them into social_feed.json (double-counting).

## Step 4 — Run the engine
```bash
cd ~/workspace/crypto-signal-algo
python3 signal_engine.py            # uses social_feed.json, logs paper trades,
                                    # updates mention-velocity baseline
python3 signal_engine.py --compact  # BEST EDGE + signal cards + MISPRICED + MISMATCHES
                                    # (quick read; same logging unless --no-log)
python3 signal_engine.py --score    # grade real paper calls vs their own
                                    # 15m window close (run when the maintainer asks
                                    # how it's doing; pending/ungraded labeled)
```
The engine auto-pulls Step 0 buzz sources and runs buzz.py anomaly
detection (social_mentions volume from the feed joins the
Stocktwits//biz//HN series in buzz_baseline.json).
Sample/test runs must use `--no-log --no-baseline` so fabricated data
never pollutes the paper log or velocity baseline — same rule for
buzz_baseline.json: never save buzz state from sample data. The engine
now enforces this: a `sample_*.json` feed forces `--no-log
--no-baseline`, sample rows are tagged at write time, and `--score`
excludes sample/quarantined rows from every stat incl. the 200-call
proof (2026-12-26 sample rows: `paper_log_sample_quarantine.jsonl`).

## Step 5 — Report to the maintainer
- Lead with the engine's signal cards (compact, quick-action format),
  strongest first: direction icon + `BUY UP/DOWN/SIT OUT — <COIN>` +
  reliability 0–10 + edge flag; contract ask, model %, close time CT;
  plain-words why. Cards are the future app component spec.
- **Lead with BEST EDGE, include MISMATCHES** (the maintainer, 2026-12-26):
  relay the engine's BEST EDGE block (single biggest price advantage
  this 15m; under +3¢ it is "best available — no mispricing, skip",
  never a buy) and the MISMATCHES list (every disagreement, biggest
  first) — at minimum the top few plus any MISPRICED/venue-gap rows.
- **Stocktwits chatter one word** (the maintainer, 2026-12-26): relay the
  overall chatter verdict (UP/DOWN/FLAT + majority keywords) and the
  per-coin word on each card. Split beyond ±15% = UP/DOWN, else FLAT;
  thin sample = FLAT labeled thin. It's crowd chatter (Stocktwits
  skews permabull), not a call — never present it as direction edge.
- **Always include the MISPRICED section** (the maintainer, 2026-12-26):
  every coin ranked by edge¢ (model prob vs Kalshi ask + est. fees),
  MISPRICED flagged only at edge ≥ +3¢, the rest explicitly
  "priced in / no edge". State the calibration is unproven and relay
  any LATE WINDOW caveat. Polymarket mids are context only.
- **Rollover listing delay** (the maintainer, 2026-12-26): Kalshi takes ~1 min
  after each 15m boundary to list new contracts. In the first 90s
  (`ROLLOVER_GRACE_SEC`) missing/thin books show as "listing…" — relay
  that calmly ("new window, Kalshi still listing, X/8 live"), never as
  "no market/no edge" or a failure; edges for listing coins are not
  judged or ranked until their books form, and reliability isn't
  penalized for the wait. Edges from the first 2 minutes carry an
  "(early window)" tag — relay it: fresh strike/book, comparison
  roughest then. After the 90s grace, missing/thin books are labeled
  honestly. The app handles this itself (12s re-poll during grace).
- **Shadow signals (experimental):** verbose output and app detail
  carry 🧪 shadow signals (settlement fair-value model, fades, vol
  regime, crowding, spillover, xvenue gap, book imbalance,
  liquidations, longshot veto). Relay only when notable (e.g.
  settle-model edge ≥ +3¢ disagreeing with the main edge, longshot
  veto flag, liquidation cascade, shadow consensus strongly against
  the call) and always label experimental/paper-tested — never as a
  reason to trade. They do not change calls or reliability.
- Reliability is full 0–10 (6/10 cap removed 2026-12-29) — never present it as
  a proven win rate; accuracy is tracked separately; components are in verbose output if he asks.
- Per call detail on request / when it matters: composite score,
  fundamentals 15m/1h, social score with keyword evidence in plain
  numbers (posts, authors, bull vs bear hits, top terms, velocity vs
  baseline), agreement/disagreement.
- **Buzz spike reporting (buzz.py):** for any coin at BUZZ WATCH or
  BUZZ SPIKE, say so in the call line area with the evidence: source,
  z-score (or "cold-start ratio" label while history <8 scans),
  volume vs median, and what it did to the call — directional spike
  amplifying social (×factor) or undecided spike raising the call
  threshold as a volatility warning (wider SIT OUT zone). Quiet
  coins need no buzz mention beyond "buzz normal" if asked.
- One line of context: Fear & Greed, CoinGecko trending, Wikipedia
  daily-view movers if any coin is way off its 7d median.
- Honest caveats when they apply: thin social sample, sample data,
  direction ≠ Kalshi settlement, paper-test status (calls logged so far,
  accuracy once ≥200 decided calls — success bar ≥55% and positive after
  fees; kill criterion in DESIGN.md).
- Never promise a win rate. Never place or offer to place a trade.

## What this is not
- Not a firehose: search results are a ranked sample of conversation, so
  counts measure "what search surfaces," not total mentions. Velocity vs
  baseline is still meaningful if the procedure never changes.
- Not real-time streaming: a scan is a snapshot. For 15m/1h candles,
  scanning every 15 minutes (if the maintainer approves a schedule) is plenty.
- Not sentiment AI: keyword counting misses sarcasm and context. The
  paper log decides whether it's good enough.
- Not Reddit (yet): pending the maintainer's decision above. The buzz stack
  works without it; Reddit would add retail-conversation scale.


## Venue strip + mismatch value (2026-12-26)
Every scan card and app tile shows Kalshi BUY YES/NO ask vs Polymarket /
Polymarket US / Limitless UP prices (same 15m window only), Δ gap vs
venue consensus, and the 🧪 mismatch value. Relay it when |gap| ≥ ~3¢:
name the venues, the gap, and that settlement differs per venue so it is
information, not free arbitrage. Shadow only — never let it change the
call, reliability, or ACTION line until paper proof (≥200 calls ≥55%).
