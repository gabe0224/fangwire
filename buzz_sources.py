#!/usr/bin/env python3
"""
Engine-direct buzz/keyword sources — free, keyless, verified working from
this host on 2026-12-26 (see SOURCE_SHOOTOUT.md for the full shootout,
including every source that was blocked and the exact failure).

WORKING and included here:
  1. Stocktwits public symbol streams (api.stocktwits.com) — per-coin
     message velocity (last 15m/60m of latest 30), self-tagged
     Bullish/Bearish counts, and the raw posts (feedable into
     keywords.py exactly like social_feed.json posts). Freshest
     per-coin buzz we can pull directly: BTC newest message was
     ~2 min old in testing, 16 of latest 30 within the last hour.
     Caveat: self-tagged sentiment skews permabull (e.g. SOL 20 bull
     vs 3 bear tags in latest 30) — treat tags as weak direction,
     message *volume* as the real buzz signal.
  2. 4chan /biz/ catalog JSON (a.4cdn.org) — one request, all coins:
     live thread count, threads active in last hour, reply totals.
     Degen/manipulation-prone; volume only, never direction.
  3. Hacker News Algolia search_by_date — keyword hit counts in
     last 1h/6h windows. Sparse (bitcoin: 1 hit last 1h, 2 last 6h
     in testing) and "bnb" is contaminated by Airbnb etc. (34/6h).
     Slow-burn attention gauge, not a 15m spike detector.
  4. Wikipedia pageviews REST API (wikimedia.org) — DAILY only
     (hourly returns HTTP 400; verified). Slow context: is retail
     curiosity rising day-over-day? Cached 6h. Not spike-scored.

NOT included (blocked/useless from this host, 2026-12-26 — details in
SOURCE_SHOOTOUT.md): Google Trends (HTTP 429 on first request),
DuckDuckGo HTML (HTTP 202 bot challenge), Bing HTML (works but the
"results" count is total-web and freshness filters are ignored —
388,000 for "bitcoin price" with and without past-24h filter),
BitcoinTalk (RSS disabled HTTP 400; recent-posts page works but is
near-empty for our coins), Reddit every keyless route (RSS 404,
old.reddit login wall, .json 403, Arctic Shift down/self-redirect,
PullPush 429 "no free scraping for agents"), Reddit/CryptoPanic
public (403, earlier test).

Design rules:
  - stdlib only (urllib), no keys, $0.
  - Failure isolation: any source failing returns empty metrics plus
    an entry in "errors"; collect_buzz() never raises.
  - File cache (buzz_cache.json next to this module) with per-source
    TTLs so repeated scans don't hammer anyone: Stocktwits/biz 5 min,
    HN 10 min, Wikipedia 6 h. One scan = at most ~17 requests total,
    usually far fewer from cache.
  - Every metric carries the fetch timestamp; stale cache is labeled.

Usage:
    python3 buzz_sources.py            # print per-coin metrics table
    python3 buzz_sources.py --json     # full JSON incl. Stocktwits posts
    python3 buzz_sources.py --no-cache # force fresh pulls (be polite)
"""
import argparse
import datetime
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "HYPE", "NEAR", "BNB", "ZEC"]
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(HERE, "buzz_cache.json")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

STOCKTWITS_SYMBOL = {c: f"{c}.X" for c in COINS}
# HN query terms as tested 2026-12-26. "bnb" is contaminated (Airbnb);
# kept for continuity of baseline, flagged in output docs — do not
# trust its absolute level, only large moves vs its own baseline.
HN_QUERY = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana",
            "HYPE": "hyperliquid", "XRP": "xrp", "NEAR": "near protocol",
            "BNB": "bnb", "ZEC": "zcash", "DOGE": "dogecoin"}
# Wikipedia articles as tested. BNB uses "Binance" as a labeled proxy
# (BNB_Chain 404s); Hyperliquid article is near-empty (~1 view/day);
# XRP article gets only ~40-60 views/day. All daily granularity.
WIKI_ARTICLE = {"BTC": "Bitcoin", "ETH": "Ethereum",
                "SOL": "Solana_(blockchain_platform)", "HYPE": "Hyperliquid",
                "XRP": "XRP", "NEAR": "NEAR_Protocol", "BNB": "Binance",
                "ZEC": "Zcash", "DOGE": "Dogecoin"}
BIZ_TERMS = {"BTC": ["bitcoin", "btc"], "ETH": ["ethereum"],
             "SOL": ["solana"], "HYPE": ["hyperliquid"],
             "XRP": ["xrp", "ripple"], "NEAR": ["near protocol", "$near"],
             "BNB": ["bnb", "binance coin"], "ZEC": ["zcash", "zec"],
             "DOGE": ["dogecoin", "doge"]}

TTL = {"stocktwits": 300, "biz": 300, "hn": 600, "wiki": 21600}


# --------------------------------------------------------------------------
# HTTP + cache helpers
# --------------------------------------------------------------------------
def _get_json(url, timeout=12, ua=UA):
    req = urllib.request.Request(url, headers={"User-Agent": ua,
                                               "Accept-Language": "en-US"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _load_cache():
    try:
        with open(CACHE_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cache(cache):
    try:
        with open(CACHE_PATH, "w") as f:
            json.dump(cache, f)
    except Exception:
        pass  # cache is an optimization, never a failure mode


def _cached(cache, key, ttl, use_cache, fetch_fn):
    """Return (value, fetched_at, from_cache). Raises if fetch fails and
    no usable cache exists; caller isolates the failure."""
    now = time.time()
    entry = cache.get(key)
    if use_cache and entry and now - entry.get("fetched_at", 0) < ttl:
        return entry["value"], entry["fetched_at"], True
    try:
        value = fetch_fn()
    except Exception:
        if entry:  # stale cache beats nothing; caller sees fetched_at
            return entry["value"], entry["fetched_at"], True
        raise
    cache[key] = {"value": value, "fetched_at": now}
    return value, now, False


# --------------------------------------------------------------------------
# Source 1: Stocktwits (per-coin velocity + tagged sentiment + raw posts)
# --------------------------------------------------------------------------
def _fetch_stocktwits_coin(coin):
    url = ("https://api.stocktwits.com/api/2/streams/symbol/"
           f"{STOCKTWITS_SYMBOL[coin]}.json")
    data = _get_json(url)
    msgs = data.get("messages", [])
    now = time.time()
    times, bull, bear, posts = [], 0, 0, []
    for m in msgs:
        try:
            ts = datetime.datetime.strptime(
                m["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc).timestamp()
        except Exception:
            continue
        times.append(ts)
        tag = ((m.get("entities") or {}).get("sentiment") or {}).get("basic")
        if tag == "Bullish":
            bull += 1
        elif tag == "Bearish":
            bear += 1
        user = m.get("user") or {}
        posts.append({
            "author": user.get("username") or "stocktwits-anon",
            "platform": "stocktwits",
            "coin": coin,
            "ts": int(ts),
            "text": m.get("body") or "",
            "likes": (m.get("likes") or {}).get("total", 0),
            "comments": 0,
            "followers": user.get("followers", 100),
        })
    return {
        "msgs_sampled": len(msgs),
        "msgs_15m": sum(1 for t in times if now - t < 900),
        "msgs_60m": sum(1 for t in times if now - t < 3600),
        "bull_tagged": bull,
        "bear_tagged": bear,
        "newest_age_min": round((now - max(times)) / 60, 1) if times else None,
        "span_min": round((max(times) - min(times)) / 60) if len(times) > 1 else None,
        "watchlist_count": (data.get("symbol") or {}).get("watchlist_count"),
        "posts": posts,
    }


def stocktwits(cache, use_cache=True):
    """{coin: metrics incl. posts}. Per-coin failure isolation."""
    out, errors = {}, {}
    for coin in COINS:
        try:
            val, fetched_at, from_cache = _cached(
                cache, f"stocktwits:{coin}", TTL["stocktwits"], use_cache,
                lambda c=coin: _fetch_stocktwits_coin(c))
            out[coin] = dict(val, fetched_at=int(fetched_at),
                             from_cache=from_cache)
        except Exception as e:
            errors[coin] = f"{type(e).__name__}: {e}"
    return out, errors


# --------------------------------------------------------------------------
# Source 2: 4chan /biz/ catalog (one request, all coins)
# --------------------------------------------------------------------------
def _fetch_biz():
    data = _get_json("https://a.4cdn.org/biz/catalog.json")
    now = time.time()
    threads = []
    for page in data:
        for t in page.get("threads", []):
            text = html.unescape(re.sub(
                r"<[^>]+>", " ",
                ((t.get("sub") or "") + " " + (t.get("com") or "")))).lower()
            threads.append((text, t.get("replies", 0),
                            t.get("last_modified", 0)))
    out = {}
    for coin, terms in BIZ_TERMS.items():
        matched = [t for t in threads if any(x in t[0] for x in terms)]
        out[coin] = {
            "threads": len(matched),
            "threads_active_1h": sum(1 for t in matched if now - t[2] < 3600),
            "replies_total": sum(t[1] for t in matched),
        }
    out["_board"] = {"threads_total": len(threads),
                     "threads_active_1h": sum(1 for t in threads
                                              if now - t[2] < 3600)}
    return out


def biz(cache, use_cache=True):
    val, fetched_at, from_cache = _cached(
        cache, "biz", TTL["biz"], use_cache, _fetch_biz)
    return {c: dict(m, fetched_at=int(fetched_at), from_cache=from_cache)
            for c, m in val.items()}


# --------------------------------------------------------------------------
# Source 3: Hacker News Algolia (keyword hit counts, last 1h / 6h)
# --------------------------------------------------------------------------
def _hn_hits(query, lo, hi):
    params = urllib.parse.urlencode({
        "query": query, "hitsPerPage": 0,
        "numericFilters": f"created_at_i>{int(lo)},created_at_i<{int(hi)}"})
    return _get_json(
        f"https://hn.algolia.com/api/v1/search_by_date?{params}").get("nbHits", 0)


def _fetch_hn_coin(coin):
    now = time.time()
    return {
        "query": HN_QUERY[coin],
        "hits_1h": _hn_hits(HN_QUERY[coin], now - 3600, now),
        "hits_6h": _hn_hits(HN_QUERY[coin], now - 6 * 3600, now),
        "hits_prior_6h": _hn_hits(HN_QUERY[coin], now - 12 * 3600, now - 6 * 3600),
    }


def hacker_news(cache, use_cache=True):
    out, errors = {}, {}
    for coin in COINS:
        try:
            val, fetched_at, from_cache = _cached(
                cache, f"hn:{coin}", TTL["hn"], use_cache,
                lambda c=coin: _fetch_hn_coin(c))
            out[coin] = dict(val, fetched_at=int(fetched_at),
                             from_cache=from_cache)
        except Exception as e:
            errors[coin] = f"{type(e).__name__}: {e}"
    return out, errors


# --------------------------------------------------------------------------
# Source 4: Wikipedia pageviews (DAILY context only — no hourly exists)
# --------------------------------------------------------------------------
def _fetch_wiki_coin(coin):
    end = datetime.date.today() - datetime.timedelta(days=1)
    start = end - datetime.timedelta(days=6)
    art = urllib.parse.quote(WIKI_ARTICLE[coin], safe="")
    url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/"
           f"per-article/en.wikipedia/all-access/all-agents/{art}"
           f"/daily/{start:%Y%m%d}/{end:%Y%m%d}")
    data = _get_json(url, ua="crypto-signal-algo/0.1 (read-only research)")
    views = [i["views"] for i in data.get("items", [])]
    return {
        "article": WIKI_ARTICLE[coin],
        "views_last_day": views[-1] if views else None,
        "views_7d": views,
        "views_7d_median": sorted(views)[len(views) // 2] if views else None,
        "granularity": "daily",
    }


def wikipedia(cache, use_cache=True):
    out, errors = {}, {}
    for coin in COINS:
        try:
            val, fetched_at, from_cache = _cached(
                cache, f"wiki:{coin}", TTL["wiki"], use_cache,
                lambda c=coin: _fetch_wiki_coin(c))
            out[coin] = dict(val, fetched_at=int(fetched_at),
                             from_cache=from_cache)
        except Exception as e:
            errors[coin] = f"{type(e).__name__}: {e}"
    return out, errors


# --------------------------------------------------------------------------
# Combined collection (what a scan calls)
# --------------------------------------------------------------------------
def collect_buzz(use_cache=True, include_posts=True):
    """
    Returns {
      "ts": epoch, "sources": {source: {coin: metrics}},
      "volumes": {coin: {source: volume_number}},   # for buzz.py
      "posts": [social_feed-format posts from Stocktwits],
      "errors": {source: message or {coin: message}},
    }
    Never raises. Volume definition per source (kept stable so the
    buzz baseline stays comparable scan-to-scan):
      stocktwits = msgs_60m (+ msgs_15m counted twice via +msgs_15m,
                   i.e. recent messages weigh more)
      biz        = threads_active_1h * 2 + threads
      hn         = hits_6h
      wiki       = excluded from volumes (daily; context only)
    """
    cache = _load_cache()
    sources, errors, posts = {}, {}, []

    try:
        st, st_err = stocktwits(cache, use_cache)
        sources["stocktwits"] = st
        if st_err:
            errors["stocktwits"] = st_err
        if include_posts:
            seen = set()
            for coin in COINS:
                for p in st.get(coin, {}).get("posts", []):
                    key = (p["author"], p["text"][:120])
                    if key not in seen:
                        seen.add(key)
                        posts.append(p)
    except Exception as e:
        errors["stocktwits"] = f"{type(e).__name__}: {e}"

    for name, fn in (("biz", lambda: (biz(cache, use_cache), None)),
                     ("hn", lambda: hacker_news(cache, use_cache)),
                     ("wiki", lambda: wikipedia(cache, use_cache))):
        try:
            val, err = fn()
            sources[name] = val
            if err:
                errors[name] = err
        except Exception as e:
            errors[name] = f"{type(e).__name__}: {e}"

    _save_cache(cache)

    volumes = {c: {} for c in COINS}
    for coin in COINS:
        st = sources.get("stocktwits", {}).get(coin)
        if st:
            volumes[coin]["stocktwits"] = st["msgs_60m"] + st["msgs_15m"]
        bz = sources.get("biz", {}).get(coin)
        if bz:
            volumes[coin]["biz"] = bz["threads_active_1h"] * 2 + bz["threads"]
        hn = sources.get("hn", {}).get(coin)
        if hn:
            volumes[coin]["hn"] = hn["hits_6h"]

    # Strip posts out of the metrics copy unless asked (keeps logs small)
    if not include_posts:
        for coin in sources.get("stocktwits", {}):
            sources["stocktwits"][coin] = {
                k: v for k, v in sources["stocktwits"][coin].items()
                if k != "posts"}

    return {"ts": int(time.time()), "sources": sources, "volumes": volumes,
            "posts": posts, "errors": errors}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="full JSON output")
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()
    result = collect_buzz(use_cache=not args.no_cache,
                          include_posts=args.json)
    if args.json:
        print(json.dumps(result, indent=1))
    else:
        print(f"buzz_sources test @ {datetime.datetime.now().isoformat(timespec='seconds')}"
              f"  errors={result['errors'] or 'none'}")
        hdr = (f"{'coin':5} {'ST60m':>5} {'ST15m':>5} {'bull':>4} {'bear':>4} "
               f"{'newest':>7} {'bizThr':>6} {'bizAct':>6} {'HN1h':>4} {'HN6h':>4} "
               f"{'wiki/day':>8}")
        print(hdr)
        for coin in COINS:
            st = result["sources"].get("stocktwits", {}).get(coin, {})
            bz = result["sources"].get("biz", {}).get(coin, {})
            hn = result["sources"].get("hn", {}).get(coin, {})
            wk = result["sources"].get("wiki", {}).get(coin, {})
            print(f"{coin:5} {st.get('msgs_60m','-'):>5} {st.get('msgs_15m','-'):>5} "
                  f"{st.get('bull_tagged','-'):>4} {st.get('bear_tagged','-'):>4} "
                  f"{str(st.get('newest_age_min','-'))+'m':>7} "
                  f"{bz.get('threads','-'):>6} {bz.get('threads_active_1h','-'):>6} "
                  f"{hn.get('hits_1h','-'):>4} {hn.get('hits_6h','-'):>4} "
                  f"{wk.get('views_last_day','-'):>8}")
        print("volumes (for buzz.py):",
              {c: v for c, v in result["volumes"].items() if v})
