# Source Shootout — keyword/buzz sources for the 15m/1h signal algo
*Tested from this host 2026-12-26 ~09:29–09:35 UTC, few polite requests
each, realistic User-Agent. Coins: BTC ETH SOL HYPE XRP NEAR BNB ZEC.
the maintainer's direction: automatically check keyword search (Google,
social, etc.) every scan and feed results in; mainly looking for
**unusual buzz on the social side**. Read-only, $0, no posting.*

## ⚠️ THE ONE REDDIT DECISION FOR GABRIEL
the maintainer said "we probably need Reddit." Short version: **there is no
working keyless Reddit route from this host, and the official API
door appears to have closed for new apps** (details in the Reddit
section). The decision is:

- **(A) Check whether you already have an approved Reddit API app**
  (reddit.com/prefs/apps, signed in as yourself). If yes, its
  credentials would go through Muse's secure vault/connector flow
  only — never in chat, never your password — and we wire the feed
  designed below. If you don't have one, current policy says new
  public API requests stopped being accepted 2026-10-31 and
  remaining public access ends March 2027, so registering a fresh
  "script" app likely will NOT work anymore (it was a 5-minute job
  before Nov 2025; approval-gated after; closed Oct 2026).
- **(B) Skip Reddit** and run the stack below (Stocktwits + /biz/ +
  HN + connected IG/FB/Threads + web search). It covers unusual-buzz
  detection without Reddit; what we lose is r/CryptoCurrency-scale
  retail conversation.

Nothing was created, no account/app was registered, no password was
asked for. Until the maintainer decides, Reddit is **pending** in
SCAN_PLAYBOOK.md and nothing in the engine depends on it.

## Ranked summary (all candidates)
| # | Source | Works? | Freshness / granularity | Sees 15m spike? | Keyword-count quality | Cost / ToS risk |
|---|---|---|---|---|---|---|
| 1 | **Stocktwits symbol streams** | ✅ 200, all 8 coins | Newest BTC msg ~1–2 min old; msgs in last 15m/60m from latest 30 | **Yes** (BTC/ETH/XRP); thin coins (HYPE/BNB) may have 0 msgs/hr | Real per-coin volume + raw posts for keywords.py; self-tagged sentiment permabull-skewed | $0, keyless public API; undocumented for this use — cache 5m, ~8 req/scan |
| 2 | **Muse social.search (IG/FB/Threads)** | ✅ via playbook (not Python) | Ranked sample, ~last 3h posts used, 45m half-life | Partially — sample, not firehose; velocity vs baseline still meaningful if procedure fixed | Best directional text quality; sample bias toward accounts search surfaces | $0, the maintainer's connected accounts, read-only only |
| 3 | **4chan /biz/ catalog** | ✅ 200, 1 req all coins | Live catalog; thread last_modified → active-in-1h | Yes for BTC/XRP-class attention; most altcoins 0 threads | Thread/reply counts only; degen, manipulation-prone; volume never direction | $0, public JSON API built for this; cache 5m |
| 4 | **Hacker News Algolia** | ✅ 200 | Exact hit counts last 1h/6h/prior-6h | No — too sparse (BTC 1 hit/1h) | Clean counts, tech-crowd bias; "bnb" contaminated by Airbnb | $0, official-ish public API; cache 10m |
| 5 | **Wikipedia pageviews** | ✅ 200 | **Daily only** (hourly = HTTP 400, verified) | No | Absolute daily views; retail-curiosity trend | $0, Wikimedia REST API, proper UA; cache 6h |
| 6 | CoinGecko trending + Fear&Greed | ✅ already in free_feeds.py | Trending ~minutes, F&G daily | Trending rank change only | Attention rank, no counts | $0 keyless, rate-limited; context only |
| 7 | Bing search HTML | ⚠️ 200 but useless counts | Snippets fresh-ish; count = total web | No | "388,000 results" for bitcoin price, **identical with past-24h filter** — freshness filter ignored | Scraping ToS risk; snippets only via playbook web search instead |
| 8 | BitcoinTalk recent posts | ⚠️ 200 but near-empty | Page spans Dec 25–26 posts | No | BTC mentions 12 on page, ETH/SOL/XRP/ZEC 0; RSS disabled (HTTP 400) | HTML scraping, fragile; not worth it |
| 9 | Google Trends unofficial | ❌ **HTTP 429 on first request** | (Hourly only for ≤7d ranges; relative 0–100, never absolute counts) | No (blocked) | — | Unofficial endpoint, ToS-grey, datacenter IPs throttled hard |
| 10 | DuckDuckGo HTML | ❌ HTTP 202 bot challenge | — | No | "Unfortunately, bots use DuckDuckGo too" CAPTCHA page, 0 results | Blocked |
| 11 | Reddit keyless (RSS/old/.json) | ❌ 404 / login wall / 403 | — | No | — | Blocked; see Reddit section |
| 12 | Arctic Shift archive | ❌ down (301 self-redirect / 500) | Normally ~seconds behind; currently collecting nothing since 2026-12-17 per external status reports | No (down) | — | Free archive, no uptime guarantee; recheck later |
| 13 | PullPush archive | ❌ HTTP 429 | Newest item reported 77 days old (2026-12-25 check) | No | — | "does not provide free scraping resources for agents" |
| — | Reddit/CryptoPanic public | ❌ 403 (tested earlier 2026-12-26) | — | No | — | Blocked |

## Evidence (actual numbers returned, 2026-12-26 ~09:30 UTC)
**Stocktwits** (latest 30 msgs per symbol): BTC 17 in last 60m / 4 in
15m, newest 1.1m old, tags 5 bull/4 bear; ETH 7/1, newest 10m, 4/7;
XRP 9/3, newest 3.8m, 5/4; SOL 1/0, newest 19m, tags **20 bull/3
bear** (permabull tagging — do not trust tags as direction); HYPE
0/0 newest **432m** old; NEAR 0/0 newest 286m; BNB 0/0 newest 694m;
ZEC 0/0 newest 151m. Watchlists: BTC 695k, ETH 346k, XRP 245k, SOL
90k, BNB 24k, ZEC 13k, NEAR 6k, HYPE 5k. The 196 deduped posts fed
through keywords.py cleanly (BTC 73 mentions, bull/bear hits 23/16;
XRP social +0.533) — recency decay correctly shrinks stale thin-coin
posts. Cross-tagging inflates mention counts (one post tags
$BTC.X $ETH.X $XRP.X); author dampening + dedupe in keywords.py
handle part of it.

**4chan /biz/**: 201 live threads, 17 active in last 1h. Per coin
(threads / active-1h / replies): BTC 24/3/232, XRP 7/0/280, ETH
2–4/0/~40, HYPE 2/0/32, ZEC 1/0/4, SOL/NEAR/BNB 0. Newest OP 11m old.
A real degen-attention gauge for BTC/XRP; silent on most alts.

**Hacker News** (story+comment hits): bitcoin 1 last-1h, 2 last-6h,
13 prior-6h; xrp 2/8/14; zcash 0/2/9; ethereum 0/0/2; solana 0/0/1;
hyperliquid 0/0/0; near protocol 0/0/1; **bnb 4/34/45** (Airbnb
contamination — absolute level meaningless, only vs own baseline).

**Wikipedia daily views** (last 7d, latest day last): Bitcoin
8,802→8,672 (spiked 11,246 two days prior), Ethereum ~1,755, Solana
516, Zcash 427 (966 peak in window), Binance-as-BNB-proxy 1,602, XRP
article only 40, NEAR_Protocol 10, Hyperliquid ~1. Daily only —
hourly granularity returns HTTP 400 listing allowed values
[daily, monthly]. BNB_Chain article 404s; XRP_(cryptocurrency) is
worse (~1/day) than XRP.

**Google Trends**: `trends.google.com/trends/api/explore` for
"bitcoin" (now 1-d and now 4-H) → **HTTP 429** both times, first
requests from this host. Even when it works: hourly points only on
short ranges, values are relative 0–100 within the requested window
(not counts, not comparable across windows without anchoring), and
it's an unofficial endpoint against ToS for automated use. Dead end
for an automatic scan; a human glancing at trends.google.com in a
browser is the only sane use, and that's not engine data.

**DuckDuckGo HTML**: HTTP 202, bot-challenge page ("Select all
squares containing a duck"), 0 result links. Blocked.

**Bing HTML**: HTTP 200, 10 results parsed, but count text
"388,000 results" for "bitcoin price" and "185,000" for "solana
price" are total-web counts; adding `filterui:age-lt1440` (past
24h) or `age-lt60` changed nothing (still 388,000). Counts are
useless for buzz; snippets duplicate what playbook web search
already gets legitimately. Not engine-pulled.

**BitcoinTalk**: RSS `action=.xml;type=rss` → HTTP 400 "action=.xml
is disabled due to slowness". `action=recent` → HTTP 200 but the
page's posts span Dec 25–26 and mention BTC 12×, ETH/SOL/XRP/ZEC
0×. Too quiet and too fragile to matter.

**CoinGecko trending / Alternative.me Fear&Greed**: already verified
working in free_feeds.py; context only, unchanged.

**Muse social.search (connected IG/FB/Threads)**: cannot be called
from Python; it is a playbook step. Strengths: real retail
conversation text, engagement numbers, best directional signal we
have. Weaknesses: ranked sample (what search surfaces ≠ total
mentions), freshness depends on platform indexing, sample bias
toward larger/public accounts, and counts are comparable only if
the exact queries never change (SCAN_PLAYBOOK.md fixes them).

## Reddit deep-dive
**Keyless routes — all dead from this host (confirmed 2026-12-26):**
- `reddit.com/r/CryptoCurrency/new/.rss` → **404**
- `old.reddit.com/r/CryptoCurrency/new/` → 302 → login wall
  (`/login/?reason=lor2`)
- `www.reddit.com/r/CryptoCurrency/new.json` → **403**
- `oauth.reddit.com/...` without token → **403**
- **Arctic Shift** (`arctic-shift.photon-reddit.com/api/posts/search`)
  → **301 redirect to itself** (loop) on posts/comments; some
  variants → **500** `{"error": "Technical difficulties"}`; homepage
  itself is a "Technical difficulties" page. External status reports
  (checked 2026-12-24/25) say it has collected nothing new since
  **2026-12-17 ~18:10 UTC** and its maintainer said 2026-12-21 it
  will "probably return, no date." When healthy it was reportedly
  only ~seconds–34s behind live — genuinely near-real-time — but
  right now lag is effectively **9+ days and counting**. Recheck in
  a few weeks; do not build on it today. (Also note: it ingests at
  submission, so listings include automod-removed posts, and scores
  are frozen at ingest — filter `removed_by_category`, ignore score.)
- **PullPush** (`api.pullpush.io/reddit/search/...`) → **429**
  `{"error":"Rate limit exceeded. This website does not provide
  free scraping resources for agents..."}` on first request.
  External hourly checks report its newest item was 77 days old on
  2026-12-25. Dead for our purposes.
- No other mirror/RSS proxy verified working. None kept.

**Official Reddit API — the honest picture:**
- Free tier historically: OAuth, **100 queries/min per OAuth client
  ID** (averaged over 10 min), descriptive User-Agent required,
  non-commercial use; commercial use needs explicit written
  approval. Personal read-only signal research for the maintainer himself
  is the non-commercial shape — but approval is still required
  first under the Responsible Builder Policy (verified on Reddit's
  own help page 2026-12-26: "You must request access and get
  explicit approval before accessing any Reddit data"; developers
  are directed to Devvit; programmatic activity outside Devvit is
  "strictly limited to explicitly approved use cases"; scraping/
  mining without permission is prohibited).
- Timeline from multiple secondary sources citing Reddit's
  changelog/admin posts: self-service app registration closed
  **2025-11-11** (approval required for every new app); **new
  public API requests stopped being accepted 2026-10-31**;
  unregistered apps start being removed 2027-01-12; **remaining
  public access ends March 2027**. So the old "register a script
  app at reddit.com/prefs/apps in 5 minutes" path (create app →
  type "script" → client ID/secret → password-grant OAuth as
  yourself) is very likely closed to the maintainer unless he already has
  an approved app. Even if approved, it would be a <3-month bridge.
- If the maintainer DOES have an approved app: credentials go through the
  secure vault/connector flow only, never chat, never his password
  shared with Muse. Design below is ready to wire.

**Subreddits** (existence via web search 2026-12-26; not verifiable
from this host directly): r/CryptoCurrency (~9.9M), r/Bitcoin,
r/ethereum, r/CryptoMarkets, r/SatoshiStreetBets (~758k) verified
in search results; r/bnbchainofficial verified (75,748 subs,
official BNB Chain). r/solana, r/XRP, r/NearProtocol, r/zec are the
expected names but **unverified** — confirm before wiring.

**Reddit feed design (if/when access exists):**
- Poll `GET oauth.reddit.com/r/{sub}/new?limit=100` and
  `/r/{sub}/comments?limit=100` for the 10 subs above = 20 req/scan;
  at 15-min cadence that's ~1.3 req/min average vs 100/min limit —
  huge headroom; could poll every 5 min (4/min) and still be polite.
  Use `before` fullname cursors to fetch only new items.
- Convert each post/comment to social_feed.json format
  (author, platform "reddit", ts=created_utc, text=title+selftext
  or body, likes=score, comments=num_comments) and merge with the
  playbook feed before keywords.py — same convergence scorer, no
  special casing. Dedupe by Reddit fullname.
- Buzz volume series `reddit_mentions` per coin (mentions/scan from
  keywords.py counting) joins buzz.py baselines like every other
  source; spike logic unchanged.
- Read-only scopes only; no voting/posting/commenting, ever.

## Chosen automatic scan stack
**Python pulls directly every scan** (`buzz_sources.collect_buzz()`,
cached, failure-isolated, ≤~17 requests worst case, usually cached):
1. Stocktwits per coin → velocity + tagged counts + **raw posts**
   merged into the keyword scorer input.
2. /biz/ catalog → per-coin thread/activity volume.
3. HN Algolia → per-coin hit counts (1h/6h/prior-6h).
4. Wikipedia daily views → slow context (not spike-scored).
Plus existing free_feeds.py (Fear&Greed, CoinGecko trending).

**Muse fetches via playbook into social_feed.json** (cannot be
Python): connected IG/FB/Threads social.search with the fixed
queries in SCAN_PLAYBOOK.md + web/forum search (incl. TradingView
ideas). These posts merge with Stocktwits posts for keywords.py;
mention counts become the `social_mentions` buzz series.

**Unusual-buzz detection** (`buzz.py`): per coin × per source
robust z (median/MAD) vs rolling scan history in
buzz_baseline.json; watch z≥2, spike z≥3, absolute floors; spike +
directional split ≥0.34 amplifies social score (cap ×1.30); spike
without split = volatility warning, call threshold 0.22→up to 0.35
(wider NO TRADE zone). Cold start labeled until 8 scans of history.
See buzz.py docstring for full justification.

**Explicitly not used:** Google Trends, DuckDuckGo, Bing counts,
BitcoinTalk, Reddit (pending the maintainer's decision), Arctic
Shift/PullPush (down/blocked — recheck Arctic Shift in a few
weeks; if it revives, it becomes the best Reddit route and slots
in as another buzz.py source + post feed with zero redesign).

## Second hunt (2026-12-26, the maintainer: "look for any more… include Unusual Whales" + CoinCodex question)
*Stocktwits was already in scans (Step 0). CoinCodex was not. All
candidates below tested live from this host unless marked research-only.
Integrated items are CONTEXT ONLY — printed + (OKX L/S) paper-logged for
v2 evaluation; composite weights unchanged, nothing new is scored.*

| Source | Verdict | Evidence / cost |
|---|---|---|
| **OKX long/short account ratio** | ✅ INTEGRATED (context, paper-logged) | Free/keyless, 5m bars, **all 8 coins** (BTC 1.54, SOL 3.06, ZEC 0.75 at test). Retail crowding gauge; candidate derivatives input for v2 paper A/B. Cached 5m, 8 req/scan worst case |
| **Deribit public API** | ✅ INTEGRATED (context) | Free/keyless. BTC DVOL ~61, ETH DVOL ~67 (30d implied vol, hourly), BTC options put/call OI 0.79, volume 1.09 (950 instruments). Volatility/hedging-demand context BTC/ETH only |
| **DeFiLlama stablecoins** | ✅ INTEGRATED (context) | Free/keyless. Total $281.1B, +$1,077M 1d, +$1,104M 7d at test. Daily liquidity/dry-powder context; too slow for 15m direction |
| **mempool.space** | ✅ INTEGRATED (context) | Free/keyless. BTC fastest fee 1–2 sat/vB, ~128–131k pending txs. Congestion context; fee spikes may flag exchange-bound movement |
| **CoinCodex** | ⚠️ CONTEXT cross-check only (BTC, 1 req) | API works keyless (get_coin/get_coin_history 200) but field inventory shows **price/volume/rank/supply + social links only — no sentiment, prediction, or social stats**. Just another price feed; Binance+CoinGecko already cover it. Kept as stale-feed cross-check |
| **Unusual Whales** | ❌ REJECTED (paid, wrong asset class) | Primarily US equity options flow/dark pool/congressional trades. Crypto ("digital currencies") endpoints are premium, gated to **API Advanced $375/mo**; API Starter $99/mo / Basic $150/mo are options-only. Free account = delayed web screens, no API key. Nothing here helps 15m crypto direction at any sane price. Not signed up |
| **Whale Alert** | ❌ REJECTED (paid) | No free API tier (keyless probe 404). Alerts API **$29.95/mo** (100 alerts/hr, ≥$100k transfers, personal use), Enterprise $699/mo. Large-transfer alerts are interesting but unproven for 15m direction; revisit only if the maintainer wants to spend |
| Coinglass | ❌ key required | 401 "API key missing" (funding/OI/liquidations aggregator; free key exists via signup — not done, $0/no-signup rule) |
| CryptoQuant / Glassnode | ❌ key required | Both 401 keyless. On-chain metrics are mostly daily anyway |
| Bybit public API | ❌ geo-blocked | 403 CloudFront country block (L/S ratio + OI). OKX covers the same data |
| Binance futures (fapi) | ❌ geo-blocked | 451 restricted location, same as before. Hyperliquid + OKX cover derivatives |
| Bitfinex margin longs/shorts | ⚠️ works, NOT integrated | Free/keyless (BTC longs 93,402 / shorts 136 at test) but single-venue, BTC/ETH only, and OKX L/S already covers crowding for all 8. Redundant |
| Messari | ❌ unreachable | Connection reset keyless; API is keyed/paid tiers |
| Etherscan | ❌ keyed | V1 endpoint deprecated notice; V2 needs API key. Gas price ≈ mempool context already covered for BTC |
| Blockchain.com stats | ❌ timeout | Read timed out; daily stats, low value vs mempool.space |
| Kaiko / The Block | ❌ paid (research-only) | Institutional pricing, no free tier relevant here |
| Santiment / LunarCrush | — already evaluated | Live data $249/mo / $90/mo (RESEARCH.md); unchanged |

**Net effect:** scans now print OKX L/S per coin, Deribit DVOL + BTC
put/call, stablecoin totals/flows, BTC mempool fees, and a CoinCodex BTC
cross-check alongside Fear & Greed/CoinGecko trending. OKX L/S is also
written to each paper-log row (`okx_ls_ratio`) so the v2 evaluation can
test whether crowding extremes predict 15m/1h direction before anything
is scored. No weight changes; kill criterion unchanged.

## Prediction-market venues hunt (2026-12-26, the maintainer: feature Polymarket
price diff + compare other top prediction markets + mismatch value)

| Venue | Verdict | Evidence |
|---|---|---|
| **Polymarket global** | ✅ INTEGRATED (already) | Gamma API keyless, 15m Up/Down all 8 coins, 1 multi-slug request. Chainlink settlement; not a US venue the maintainer trades — context/consensus input |
| **Polymarket US** | ✅ INTEGRATED | `gateway.polymarket.us/v1/markets/{slug}/bbo` keyless, verified live 2026-12-26: 15m Up/Down BBO for BTC/ETH/SOL/XRP/BNB/ZEC/HYPE (7/8; **no NEAR 15m series**). Slug: BTC `cpc-btc-updown-15m-<stamp>`, others `cpc<coin>-<coin>-updown-15m-<stamp>`, stamp=window start UTC. Trading needs Ed25519 key — we only read |
| **Limitless** | ✅ INTEGRATED (BTC/ETH) | `api.limitless.exchange/markets/{slug}/orderbook` keyless, verified live: BTC/ETH 15m only (`<coin>-up-or-down-15-min-<windowStartUnix>`), Chainlink 60s TWAP settlement. Book can be **crossed** (bid>ask seen live) → sanity gate excludes + labels. US trading restricted — read-only context |
| Myriad | ❌ incomparable | Public read API works (`api-v2.myriadprotocol.com/markets` 200 keyless) but no recurring 15m crypto Up/Down series found — event markets only |
| Manifold | ❌ play money, incomparable | Public API keyless (500 req/min) but mana play-money and no recurring same-window 15m crypto series; prices would pollute consensus |
| Predict.fun | ❌ key required | Has 5m/15m BTC Up/Down, but mainnet REST requires `x-api-key` (developer console/Discord ticket); US restricted. Not signed up ($0/no-signup) |
| Opinion | ❌ incomparable | Market-data REST keyless, but shortest crypto Up/Down is hourly (BTC/ETH/BNB) — not same-window 15m |
| Azuro / Overtime / SX Bet | ❌ sports only | Sports betting pools/exchanges; Azuro protocol paused Dec 2026; SX order book needs key. No crypto 15m |
| PredictIt | ❌ politics only | Public snapshot API, no crypto |
| Robinhood / Coinbase | ❌ no independent book/API | Both route event contracts to Kalshi (Coinbase CFM = Kalshi-operated); no public prediction API. Kalshi feed already is the underlying book — duplicating it would fake consensus |
| Hunch / DraftKings / Fanatics | ❌ no public API found | Closed consumer apps |

**Mismatch value (`xvenue_mismatch_v2`, shadow):** consensus = median UP
mid of sane same-window external venues; `gap_c = 100*(consensus −
Kalshi YES mid)`; quality 0..1 discounts single-venue (×0.7), wide avg
spread, venue dispersion, early (<2m) and late (<3m left) windows;
`mismatch_cents = gap_c × quality`; shadow value =
clamp(mismatch_cents/10), deadband |gap|<2¢. Shown prominently on every
app tile (venue strip) + mismatches board + detail; paper-logged
(`venues`, `xvenue_gap_cents`, `xvenue_mismatch_cents`,
`xvenue_consensus_up`, shadow fields) and graded by `--score`. Live
scoring/weights/reliability unchanged until ≥200 paper calls ≥55% after
fees. Gap ≠ arbitrage: settlement source/timing/strike differ per venue
(Kalshi CF Benchmarks 60s avg vs Chainlink TWAP etc.) plus fees/spread.
App serves venues from `/api/venues` (separate request) to keep
`/api/signals` under the 50-subrequest free cap.
