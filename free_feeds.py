#!/usr/bin/env python3
"""
Genuinely-free direct data sources, verified working from this host
2026-12-26. Only sources actually tested successfully are included.

WORKING (tested 2026-12-26):
- Alternative.me Fear & Greed Index — keyless. Daily, market-wide context.
- CoinGecko trending search — keyless (rate-limited). Attention proxy:
  which coins are being searched right now. Context/velocity cross-check.

NOT WORKING from this host (tested 2026-12-26, do not re-add blindly):
- Reddit public .json endpoints — HTTP 403 Blocked.
- CryptoPanic public API — HTTP 403 without a key.
- TradingView — no public API exists. The engine replicates
  TradingView-style indicators (EMA/RSI/MACD/VWAP) from Binance klines;
  TradingView Ideas/forums enter only as keyword input via
  social_feed.json (see SCAN_PLAYBOOK.md), never as a live feed.

These feeds are CONTEXT ONLY: they are printed alongside the call but do
not enter the composite score (Fear & Greed is daily and market-wide;
double-counting it per-coin would fake precision).
"""
import json, urllib.request

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "HYPE", "NEAR", "BNB", "ZEC"]

def _get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def fear_greed():
    """{'value': 15, 'label': 'Extreme Fear'} or None."""
    try:
        d = _get_json("https://api.alternative.me/fng/?limit=1")["data"][0]
        return {"value": int(d["value"]), "label": d["value_classification"]}
    except Exception:
        return None

def coingecko_trending():
    """{COIN: rank} for our coins currently in CoinGecko trending, or {}."""
    try:
        data = _get_json("https://api.coingecko.com/api/v3/search/trending")
        out = {}
        for i, entry in enumerate(data.get("coins", []), start=1):
            sym = (entry.get("item", {}).get("symbol") or "").upper()
            if sym in COINS:
                out[sym] = i
        return out
    except Exception:
        return {}

if __name__ == "__main__":
    print("Fear & Greed:", fear_greed())
    print("CoinGecko trending (our coins):", coingecko_trending())

# --- Added 2026-12-26 (second source hunt; see SOURCE_SHOOTOUT.md) ---
# All verified live from this host, free/keyless, CONTEXT ONLY (not scored;
# weights unchanged). File-cached with TTLs, failure-isolated (return
# None/{} on any error). Candidates rejected in that hunt: Unusual Whales
# (US options flow; crypto endpoints only on $375/mo API Advanced),
# Whale Alert (no free API; Alerts API $29.95/mo), Coinglass/CryptoQuant/
# Glassnode (401 key required), Bybit (403 geo-block), Binance futures
# fapi (451 restricted location), Messari (connection reset), Etherscan
# V1 deprecated/keyed. CoinCodex works but is just another price feed
# (no sentiment/prediction/social-stats fields in get_coin) — used only
# as a 1-request BTC price cross-check against the Binance feed.
import os, time
_CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "free_feeds_cache.json")

def _cached(key, ttl, fetch_fn):
    try:
        with open(_CACHE_PATH) as f: cache = json.load(f)
    except Exception:
        cache = {}
    now = time.time()
    entry = cache.get(key)
    if entry and now - entry.get("fetched_at", 0) < ttl:
        return entry["value"]
    try:
        value = fetch_fn()
    except Exception:
        return entry["value"] if entry else None
    cache[key] = {"value": value, "fetched_at": now}
    try:
        with open(_CACHE_PATH, "w") as f: json.dump(cache, f)
    except Exception:
        pass
    return value

def okx_long_short():
    """{COIN: {'ratio': float, 'ratio_1h_ago': float}} OKX long/short
    account ratio, 5m bars, all 8 coins verified. Crowding context:
    ratio >>1 = retail accounts crowded long (squeeze fuel / fade fuel).
    Not scored — no backtest evidence yet; candidate for v2 paper A/B."""
    def fetch():
        out = {}
        for c in COINS:
            try:
                d = _get_json("https://www.okx.com/api/v5/rubik/stat/contracts/"
                              f"long-short-account-ratio?ccy={c}&period=5m")
                rows = d.get("data") or []
                if rows:
                    out[c] = {"ratio": float(rows[0][1]),
                              "ratio_1h_ago": float(rows[min(12, len(rows)-1)][1])}
            except Exception:
                pass
        return out or None
    return _cached("okx_ls", 300, fetch) or {}

def deribit_context():
    """BTC/ETH DVOL (30d implied vol index) + BTC options put/call OI and
    volume ratios. Volatility/hedging-demand context. Not scored."""
    def fetch():
        now = int(time.time() * 1000)
        out = {}
        for ccy in ("BTC", "ETH"):
            d = _get_json("https://www.deribit.com/api/v2/public/"
                          "get_volatility_index_data"
                          f"?currency={ccy}&start_timestamp={now-2*3600000}"
                          f"&end_timestamp={now}&resolution=3600")
            rows = (d.get("result") or {}).get("data") or []
            if rows:
                out[f"dvol_{ccy.lower()}"] = rows[-1][4]
        d = _get_json("https://www.deribit.com/api/v2/public/"
                      "get_book_summary_by_currency?currency=BTC&kind=option")
        rows = d.get("result") or []
        p_oi = sum(x["open_interest"] for x in rows if x["instrument_name"].endswith("-P"))
        c_oi = sum(x["open_interest"] for x in rows if x["instrument_name"].endswith("-C"))
        p_vol = sum(x.get("volume") or 0 for x in rows if x["instrument_name"].endswith("-P"))
        c_vol = sum(x.get("volume") or 0 for x in rows if x["instrument_name"].endswith("-C"))
        if c_oi: out["btc_pc_oi"] = round(p_oi / c_oi, 2)
        if c_vol: out["btc_pc_vol"] = round(p_vol / c_vol, 2)
        return out or None
    return _cached("deribit", 900, fetch)

def defillama_stablecoins():
    """Total stablecoin circulating + 1d/7d change ($B/$M). Slow liquidity
    context (minting = dry powder arriving). Daily granularity; not scored."""
    def fetch():
        assets = _get_json("https://stablecoins.llama.fi/stablecoins"
                           "?includePrices=false")["peggedAssets"]
        tot = sum(a["circulating"].get("peggedUSD", 0) for a in assets)
        prev = sum((a.get("circulatingPrevDay") or {}).get("peggedUSD", 0) for a in assets)
        prevw = sum((a.get("circulatingPrevWeek") or {}).get("peggedUSD", 0) for a in assets)
        return {"total_b": round(tot / 1e9, 1),
                "change_1d_m": round((tot - prev) / 1e6),
                "change_7d_m": round((tot - prevw) / 1e6)}
    return _cached("defillama_stable", 3600, fetch)

def mempool_context():
    """BTC fastest fee (sat/vB) + mempool tx count. On-chain congestion
    context; spikes can flag exchange-bound movement. Not scored."""
    def fetch():
        fees = _get_json("https://mempool.space/api/v1/fees/recommended")
        mp = _get_json("https://mempool.space/api/mempool")
        return {"fastest_fee": fees.get("fastestFee"),
                "mempool_count": mp.get("count")}
    return _cached("mempool", 300, fetch)

def coincodex_btc_crosscheck():
    """CoinCodex BTC last price (1 req, cached 5m). Redundant price feed —
    cross-check only, catches a stale/glitched primary feed. Not scored."""
    def fetch():
        d = _get_json("https://coincodex.com/api/coincodex/get_coin/BTC")
        return {"btc_price": d.get("last_price_usd"),
                "change_1h_pct": d.get("price_change_1H_percent")}
    return _cached("coincodex_btc", 300, fetch)
