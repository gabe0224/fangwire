#!/usr/bin/env python3
"""
Crypto Signal Algo — Phase 1 prototype (read-only signals, no order execution).

Pulls live 15m/1h klines for BTC ETH SOL XRP DOGE HYPE NEAR BNB ZEC from Binance's
free public market-data host (data-api.binance.vision, no key), funding + open
interest from Hyperliquid's free public info API (Binance futures is geo-blocked
from this host), and Kalshi 15-min market odds from Kalshi's public REST API.
Combines chart fundamentals with a pluggable social-convergence score.

Social input: there is NO free real-time social API. Phase 1 reads a local JSON
file of posts (sample_social.json by default) so the convergence math is real
and testable; swapping in LunarCrush/X/etc. later only changes the loader.
If the social file is missing/empty, social weight is redistributed to
fundamentals and the output says so plainly.

Usage:
  python3 signal_engine.py                # one scan, print calls, log paper trades
  python3 signal_engine.py --no-log       # scan only, don't write paper log
  python3 signal_engine.py --social FILE  # use a different social posts file
  python3 signal_engine.py --score        # grade real paper-log calls vs their Kalshi window close
"""
import argparse, json, math, os, re, statistics, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
try:
    from zoneinfo import ZoneInfo
    CHICAGO = ZoneInfo('America/Chicago')
except Exception:
    CHICAGO = timezone.utc

import keywords as kw          # keyword-convergence module (keywords.py)
import free_feeds              # verified-free context feeds (free_feeds.py)
import buzz_sources            # engine-direct buzz sources (SOURCE_SHOOTOUT.md)
import buzz                    # unusual-buzz anomaly detection (buzz.py)
import shadow                  # shadow signals, paper-tested only (shadow.py)
import ai_sentiment            # CryptoBERT AI second voice, shadow (ai_sentiment.py)
import chartscanai             # ChartScanAI combo mirror, shadow (chartscanai.py)
import chart_intelligence      # Chart Intelligence patterns/structure, shadow (chart_intelligence.py)

try:
    import requests
except ImportError:
    requests = None
import urllib.request, urllib.error

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "HYPE", "NEAR", "BNB", "ZEC"]
BINANCE = "https://data-api.binance.vision/api/v3"
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
KALSHI = "https://external-api-read.kalshi.com/trade-api/v2"
HERE = os.path.dirname(os.path.abspath(__file__))
PAPER_LOG = os.path.join(HERE, "paper_log.jsonl")

# ---------- HTTP helpers (requests if present, else stdlib) ----------
class HttpError(Exception):
    """HTTP failure carrying the status code, so callers can tell a
    rate-limit/ban (418/429) from a plain 404/5xx and react."""
    def __init__(self, status, url, detail=""):
        self.status = status
        super().__init__(f"HTTP {status} for {url}"
                         + (f": {detail}" if detail else ""))

def http_get_json(url, timeout=10):
    if requests:
        r = requests.get(url, timeout=timeout)
        if r.status_code >= 400:
            raise HttpError(r.status_code, url, r.text[:120].strip())
        return r.json()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, url, e.reason or "") from e

def http_post_json(url, payload, timeout=10):
    if requests:
        r = requests.post(url, json=payload, timeout=timeout); r.raise_for_status(); return r.json()
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

# ---------- Indicators ----------
def ema_series(values, period):
    k = 2 / (period + 1); out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out

def rsi(closes, period=14):
    if len(closes) <= period: return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i-1]
        gains.append(max(d, 0.0)); losses.append(max(-d, 0.0))
    ag = sum(gains[:period]) / period; al = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        ag = (ag * (period - 1) + gains[i]) / period
        al = (al * (period - 1) + losses[i]) / period
    if al == 0: return 50.0 if ag == 0 else 100.0  # flat tape = neutral (audit fix; Worker already 50)
    return 100 - 100 / (1 + ag / al)

def macd_hist(closes, fast=12, slow=26, signal=9):
    if len(closes) < slow + signal: return 0.0, 0.0
    ef, es = ema_series(closes, fast), ema_series(closes, slow)
    line = [a - b for a, b in zip(ef, es)]
    sig = ema_series(line, signal)
    hist = line[-1] - sig[-1]
    prev_hist = line[-2] - sig[-2]
    return hist, hist - prev_hist  # histogram, histogram slope

def clamp(x, lo=-1.0, hi=1.0): return max(lo, min(hi, x))

# ---------- Market data ----------
# Kline resilience (2026-12-28 repair): Binance data-api returned
# 418 "I'm a teapot" (its IP-ban/rate-limit response) mid-scan and
# the unhandled exception aborted the whole paper-forward scan.
# Now: retry with backoff on 418/429/5xx, a circuit breaker that
# stops hammering Binance while banned (persisted across cron
# processes), Coinbase Exchange public candles as fallback (same
# source the Worker uses; all 9 coins verified), then last-good
# disk cache with staleness labels. Candle dicts carry "src".
COINBASE = "https://api.exchange.coinbase.com"
KLINE_CACHE_DIR = os.path.join(HERE, "kline_cache")
BINANCE_BLOCK_FILE = os.path.join(KLINE_CACHE_DIR, "binance_block.json")
BINANCE_BLOCK_SEC = 900          # 15 min: one cron cycle of quiet
CACHE_MAX_AGE_SEC = {"15m": 2 * 3600, "1h": 6 * 3600}
_binance_blocked_until = None    # epoch sec, lazily loaded from disk

def _binance_blocked():
    global _binance_blocked_until
    if _binance_blocked_until is None:
        _binance_blocked_until = 0
        try:
            with open(BINANCE_BLOCK_FILE) as f:
                _binance_blocked_until = float(json.load(f)["until"])
        except Exception:
            pass
    return time.time() < _binance_blocked_until

def _trip_binance_breaker(reason):
    global _binance_blocked_until
    _binance_blocked_until = time.time() + BINANCE_BLOCK_SEC
    try:
        os.makedirs(KLINE_CACHE_DIR, exist_ok=True)
        with open(BINANCE_BLOCK_FILE, "w") as f:
            json.dump({"until": _binance_blocked_until, "reason": reason}, f)
    except Exception:
        pass
    print(f"  [warn] Binance kline breaker tripped ({reason}); "
          f"Coinbase fallback for {BINANCE_BLOCK_SEC // 60} min",
          file=sys.stderr)

def _retryable(e):
    return isinstance(e, HttpError) and e.status in (418, 429) \
        or isinstance(e, HttpError) and e.status >= 500 \
        or not isinstance(e, HttpError)  # network/timeout

def _fetch_binance_klines(coin, interval, limit):
    if _binance_blocked():
        raise HttpError(418, BINANCE, "circuit breaker open (recent ban)")
    url = (f"{BINANCE}/klines?symbol={coin}USDT"
           f"&interval={interval}&limit={limit}")
    last = None
    for attempt, delay in enumerate((0, 2, 5)):
        if delay:
            time.sleep(delay)
        try:
            raw = http_get_json(url)
            return [{"t": k[0], "o": float(k[1]), "h": float(k[2]),
                     "l": float(k[3]), "c": float(k[4]), "v": float(k[5]),
                     "qv": float(k[7]), "taker_buy_qv": float(k[10]),
                     "src": "binance"} for k in raw]
        except Exception as e:
            last = e
            if isinstance(e, HttpError) and e.status in (418, 429):
                # Ban/rate-limit: ONE retry after backoff, then stop
                # hammering and let the breaker + Coinbase take over.
                if attempt >= 1:
                    _trip_binance_breaker(f"HTTP {e.status} {coin} {interval}")
                    raise
            elif not _retryable(e):
                raise
    raise last

def _fetch_coinbase_klines(coin, interval, limit):
    gran = {"5m": 300, "15m": 900, "1h": 3600, "4h": 3600, "1d": 86400}[interval]
    url = (f"{COINBASE}/products/{coin}-USD/candles?granularity={gran}")
    last = None
    for attempt, delay in enumerate((0, 2, 5)):
        if delay:
            time.sleep(delay)
        try:
            raw = http_get_json(url)
            if not isinstance(raw, list) or not raw:
                raise ValueError(f"coinbase empty candles {coin} {interval}")
            # Newest-first [time, low, high, open, close, volume].
            # No taker-buy split on Coinbase -> neutral 50% flow,
            # same labeling convention as the Worker.
            candles = [{"t": k[0] * 1000, "o": float(k[3]),
                        "h": float(k[2]), "l": float(k[1]),
                        "c": float(k[4]), "v": float(k[5]),
                        "qv": float(k[5]) * float(k[4]),
                        "taker_buy_qv": float(k[5]) * float(k[4]) * 0.5,
                        "src": "coinbase"}
                       for k in reversed(raw[:limit])]
            return candles
        except Exception as e:
            last = e
            if not _retryable(e):
                raise
    raise last

def _kline_cache_path(coin, interval):
    return os.path.join(KLINE_CACHE_DIR, f"live_{coin}_{interval}.json")

def _save_kline_cache(coin, interval, candles):
    try:
        os.makedirs(KLINE_CACHE_DIR, exist_ok=True)
        with open(_kline_cache_path(coin, interval), "w") as f:
            json.dump({"fetched_at": time.time(), "candles": candles}, f)
    except Exception:
        pass

def _load_kline_cache(coin, interval, limit):
    """Last-good candles if young enough, relabeled src=cache:<orig>
    with cache_age_sec on the last candle; else None."""
    try:
        with open(_kline_cache_path(coin, interval)) as f:
            d = json.load(f)
        age = time.time() - float(d["fetched_at"])
        if age > CACHE_MAX_AGE_SEC.get(interval, 2 * 3600):
            return None
        candles = d["candles"][-limit:]
        if not candles:
            return None
        for c in candles:
            c["src"] = "cache:" + str(c.get("src", "?"))
        candles[-1]["cache_age_sec"] = round(age)
        return candles
    except Exception:
        return None

def fetch_klines(coin, interval, limit=120):
    """Candles with src label: Binance (retry+breaker) -> Coinbase
    fallback -> last-good cache. Raises only if all three fail;
    scan() isolates that per coin (NO DATA row, scan continues)."""
    errors = []
    for fetch in (_fetch_binance_klines, _fetch_coinbase_klines):
        try:
            candles = fetch(coin, interval, limit)
            if len(candles) < 30:
                raise ValueError(f"{candles[0]['src'] if candles else '?'} "
                                 f"returned only {len(candles)} candles")
            _save_kline_cache(coin, interval, candles)
            return candles
        except Exception as e:
            errors.append(f"{fetch.__name__}: {e}")
    cached = _load_kline_cache(coin, interval, limit)
    if cached:
        print(f"  [warn] {coin} {interval} klines from cache "
              f"(age {cached[-1].get('cache_age_sec')}s); "
              f"live sources failed: {'; '.join(errors)}", file=sys.stderr)
        return cached
    raise RuntimeError(f"klines unavailable {coin} {interval}: "
                       + "; ".join(errors))

def fetch_hyperliquid_ctx():
    """Funding + OI per coin from Hyperliquid perps (free, no key)."""
    try:
        meta, ctxs = http_post_json(HYPERLIQUID, {"type": "metaAndAssetCtxs"})
        out = {}
        for asset, ctx in zip(meta["universe"], ctxs):
            def _f(key):
                v = ctx.get(key)
                return float(v) if v is not None else None
            out[asset["name"]] = {
                "funding_1h": _f("funding"),
                "open_interest": _f("openInterest"),
                "mark": _f("markPx"),
            }
        return out
    except Exception as e:
        print(f"  [warn] Hyperliquid ctx failed: {e}", file=sys.stderr)
        return {}

def fetch_kalshi_15m(coin):
    """Current Kalshi 15-min market implied YES prob (public REST, no key).
    Series naming: KX{COIN}15M. Returns the soonest-closing still-open
    market even if its book is thin/one-sided (book_sane=False) so the
    caller can label it "listing…"/"thin" instead of pretending it does
    not exist; returns None only if Kalshi lists no open market at all
    (the normal state for ~a minute after each 15m window rollover —
    the maintainer's observation, 2026-12-26)."""
    try:
        data = http_get_json(
            f"{KALSHI}/markets?series_ticker=KX{coin}15M&status=open&limit=5")
        now = datetime.now(timezone.utc)
        markets = []
        for m in data.get("markets", []):
            try:
                close = datetime.fromisoformat(
                    m["close_time"].replace("Z", "+00:00"))
            except Exception:
                continue
            if close > now:
                markets.append(m)
        if not markets: return None
        m = min(markets, key=lambda x: x["close_time"])
        bid = float(m.get("yes_bid_dollars") or 0)
        ask = float(m.get("yes_ask_dollars") or 1)
        k = {"ticker": m["ticker"], "close_time": m["close_time"],
             "yes_mid": round((bid + ask) / 2, 4), "yes_bid": bid, "yes_ask": ask,
             "spread_cents": round(100 * (ask - bid), 1),
             # floor_strike = opening 60s CF Benchmarks average = the
             # settlement target (shadow settlement model, shadow.py)
             "floor_strike": m.get("floor_strike"),
             "open_time": m.get("open_time")}
        k["book_sane"] = kalshi_book_sane(k)
        return k
    except Exception:
        return None

# ---------- Fundamentals scoring (per timeframe) ----------
def fundamentals_score(candles):
    """Returns (score -1..+1, reasons list, metrics dict)."""
    closes = [c["c"] for c in candles]
    price = closes[-1]
    ema9, ema21 = ema_series(closes, 9), ema_series(closes, 21)
    r = rsi(closes)
    hist, hist_slope = macd_hist(closes)
    # Session VWAP proxy: last 96x15m or 24x1h handled by caller slicing; here use all given
    tpv = sum(((c["h"] + c["l"] + c["c"]) / 3) * c["v"] for c in candles)
    tv = sum(c["v"] for c in candles)
    vwap = tpv / tv if tv else price
    vols = [c["qv"] for c in candles[:-1]]
    vol_z = 0.0
    if len(vols) > 10 and statistics.pstdev(vols) > 0:
        vol_z = (candles[-1]["qv"] - statistics.mean(vols)) / statistics.pstdev(vols)
    chg_1 = (closes[-1] / closes[-2] - 1) * 100 if len(closes) > 1 else 0
    chg_4 = (closes[-1] / closes[-5] - 1) * 100 if len(closes) > 4 else 0
    # Taker buy pressure last 4 candles (aggressive buyers vs sellers)
    tb = sum(c["taker_buy_qv"] for c in candles[-4:])
    tq = sum(c["qv"] for c in candles[-4:])
    taker_ratio = tb / tq if tq else 0.5

    score, reasons = 0.0, []
    # Trend: EMA9 vs EMA21 + price vs EMA9 (weight .30)
    trend = clamp((ema9[-1] - ema21[-1]) / price * 400) * 0.7 + \
            clamp((price - ema9[-1]) / price * 400) * 0.3
    score += 0.30 * trend
    reasons.append(f"EMA9{'>' if ema9[-1]>ema21[-1] else '<'}EMA21 trend {trend:+.2f}")
    # Momentum: MACD histogram sign+slope, normalized by price (weight .20)
    mom = clamp(hist / price * 2000) * 0.6 + clamp(hist_slope / price * 8000) * 0.4
    score += 0.20 * mom
    reasons.append(f"MACD hist {'+' if hist>0 else '-'}{abs(hist):.4g} slope {'up' if hist_slope>0 else 'down'}")
    # RSI: momentum zone, penalize extremes as exhaustion (weight .15)
    if r >= 70: rsi_s = -0.4; note = "overbought, exhaustion risk"
    elif r <= 30: rsi_s = 0.4; note = "oversold, bounce risk"
    else: rsi_s = clamp((r - 50) / 25); note = "momentum zone"
    score += 0.15 * rsi_s
    reasons.append(f"RSI {r:.0f} ({note})")
    # VWAP position (weight .15)
    vwap_s = clamp((price - vwap) / price * 300)
    score += 0.15 * vwap_s
    reasons.append(f"{'above' if price>vwap else 'below'} VWAP {vwap:.6g}")
    # Recent return + volume confirmation (weight .10)
    ret_s = clamp(chg_4 / 1.5)
    if vol_z > 1 and ret_s != 0: ret_s = clamp(ret_s * 1.3)
    score += 0.10 * ret_s
    reasons.append(f"last-4-candle {chg_4:+.2f}%, vol z {vol_z:+.1f}")
    # Taker flow (weight .10)
    flow_s = clamp((taker_ratio - 0.5) * 4)
    score += 0.10 * flow_s
    reasons.append(f"taker-buy {taker_ratio*100:.0f}% of volume")

    metrics = {"price": price, "ema9": ema9[-1], "ema21": ema21[-1], "rsi": round(r, 1),
               "macd_hist": hist, "vwap": vwap, "vol_z": round(vol_z, 2),
               "chg_1_pct": round(chg_1, 3), "chg_4_pct": round(chg_4, 3),
               "taker_buy_ratio": round(taker_ratio, 3)}
    return clamp(score), reasons, metrics

# ---------- Social keyword convergence (keywords.py) ----------
# the maintainer's direction (2026-12-26): automatically check each coin against a
# fixed keyword set across social conversation (his connected Instagram /
# Facebook / Threads read-only + forums/web), count hits, weight into score.
# The engine cannot call Muse's social search itself: Muse populates
# social_feed.json per SCAN_PLAYBOOK.md; keywords.keyword_scores() counts
# and scores it. See keywords.py for buckets/weights, DESIGN.md for formula.
SOCIAL_FEED_MAX_AGE_SEC = 6 * 3600
def load_social(path):
    """Posts from social_feed.json, or [] if missing/stale. Audit
    2026-12-28: the Dec-26 feed (8 posts) was silently reused for
    days; decay zeroed its score but mentions/authors still counted
    as 'social present', so the 25% weight was never redistributed.
    A feed older than 6h is no social data -- say so, redistribute."""
    if not path or not os.path.exists(path): return []
    with open(path) as f:
        data = json.load(f)
    gen = data.get("generated_at") if isinstance(data, dict) else None
    if gen is None:
        gen = os.path.getmtime(path)
    age = time.time() - float(gen)
    if age > SOCIAL_FEED_MAX_AGE_SEC:
        print(f"  [warn] social feed {os.path.basename(path)} is "
              f"{age/3600:.1f}h old (>6h) -- treating as NO social data "
              f"(weight redistributed; fresh Stocktwits still counts)",
              file=sys.stderr)
        return []
    return data.get("posts", data) if isinstance(data, dict) else data


# ---------- Model probability, mispricing, reliability (2026-12-26) ----------
# the maintainer: "include mispriced cryptos in every scan and a reliability
# score from 0-10 next to it, make the signals easy to read and quickly
# act on when we build the application."
#
# CALIBRATION (unproven): logistic map score -> P(UP), slope k=0.95 so
# score 0 -> 50%, |score| 0.22 (call threshold) -> ~55%, |score| 0.5 ->
# ~62%, |score| 1.0 -> ~72%. This is a conservative starting guess, NOT
# measured. The 90-day backtest graded the momentum composite 49.1%
# out-of-sample (BACKTEST.md), so treat model_prob as a hypothesis the
# paper log must validate (grader reports calibration by reliability
# tier and mispriced flag) before anyone trusts an "edge" number.
CALIBRATION_K = 0.95
DISAGREE_PTS = 3.0  # MODEL!=MARKET flag: |model % - market mid %| >= 3pts, EITHER direction (2.1 audit 2026-12-29; accuracy only)
MISPRICED_EDGE_CENTS = DISAGREE_PTS  # legacy name; field semantics changed 2026-12-29
RELIABILITY_CAP = 10         # full 0-10 scale; 6/10 cap removed per the maintainer 2026-12-29 (see reliability_score)

# Window-rollover listing delay (the maintainer, 2026-12-26: "after the hours
# it's like a minute delay"). At each 15m boundary Kalshi takes ~a
# minute to list the new contracts, so for the first ROLLOVER_GRACE_SEC
# a missing/thin book is "listing…" — a known, expected state — not
# "no market / no edge": MISPRICED flags and edge ranking stay off
# until a coin has a sane two-sided book, and the missing book does
# not drag reliability. After the grace period a missing/thin book is
# labeled honestly ("missing"/"thin") and reliability takes the usual
# market-quality hit. Edges in the first EARLY_WINDOW_SEC are tagged
# "early window": the strike is fresh, the book is still forming, and
# model-vs-strike comparison is roughest then — flag still allowed
# once the book is sane, but visually distinguished and paper-logged
# so the grader can check whether early flags actually pay.
ROLLOVER_GRACE_SEC = 90
EARLY_WINDOW_SEC = 120
MAX_SANE_SPREAD_CENTS = 20.0  # wider than this = book not formed yet

def window_age_sec(now=None):
    """Seconds since the current 15m window opened (windows align to
    :00/:15/:30/:45 UTC, matching Kalshi close times)."""
    return (time.time() if now is None else now) % 900

def kalshi_book_sane(kalshi):
    """Sane two-sided book: real bid, real ask, not crossed, spread
    not absurd. Anything else is a book still forming (or dead)."""
    if not kalshi: return False
    bid, ask = kalshi.get("yes_bid"), kalshi.get("yes_ask")
    if bid is None or ask is None: return False
    return (bid > 0 and ask < 1 and ask > bid
            and 100 * (ask - bid) <= MAX_SANE_SPREAD_CENTS)

def kalshi_status(kalshi, age_sec):
    """live | listing (in grace, book not ready) | thin (listed but
    book insane after grace) | missing (nothing listed after grace)."""
    if kalshi_book_sane(kalshi): return "live"
    if age_sec < ROLLOVER_GRACE_SEC: return "listing"
    return "thin" if kalshi else "missing"

def model_prob_up(score):
    return 1.0 / (1.0 + math.exp(-CALIBRATION_K * score))

def kalshi_fee_cents(price):
    """Kalshi taker fee approx: 0.07 * p * (1-p) dollars per contract
    (1.75c at 50c). Rounded up to next cent in reality; approx is fine
    for edge screening and is labeled as estimated."""
    return 100 * 0.07 * price * (1 - price)

def edge_analysis(score, kalshi, age_sec=None):
    """Model-vs-market DISAGREEMENT (the maintainer, 2026-12-29): model
    probability minus Kalshi mid, in points, both sides. Accuracy
    of UP/DOWN resolution is the objective; no fee/price-advantage
    framing anywhere. Returns dict or None (no sane book yet).
    Legacy field names (edge_cents/mispriced) kept for log/payload
    continuity. 2.1 audit: disagreement D = model% - mid% is signed;
    disagree_flag = |D| >= 3pts either direction. edge_cents stays
    the MODEL-AHEAD measure (favored side) and mispriced = model
    ahead >=3pts, so grader/action semantics do not silently flip
    when the market is simply more extreme than the model.
    Raw asks still logged as data."""
    if not kalshi_book_sane(kalshi): return None
    if age_sec is None: age_sec = window_age_sec()
    p_up = model_prob_up(score)
    yes_ask, yes_bid = kalshi["yes_ask"], kalshi["yes_bid"]
    no_ask = round(1 - yes_bid, 4)
    mid = kalshi.get("yes_mid")
    if mid is None: mid = (yes_bid + yes_ask) / 2
    yes_edge = 100 * p_up - 100 * mid
    no_edge = 100 * (1 - p_up) - 100 * (1 - mid)
    # Favored side = the side the MODEL favors (score sign), not the
    # max-edge side: a cheap opposite contract is the market disagreeing
    # with us, not our bet. Card must never contradict the call headline.
    side = "YES" if score >= 0 else "NO"
    edge = yes_edge if side == "YES" else no_edge
    return {"model_prob_up": round(p_up, 4),
            "yes_edge_cents": round(yes_edge, 2),
            "no_edge_cents": round(no_edge, 2),
            "favored_side": side, "edge_cents": round(edge, 2),
            "favored_ask_cents": round(100 * (yes_ask if side == "YES" else no_ask)),
            "market_mid_cents": round(100 * mid, 1),
            "window_age_sec": round(age_sec, 1),
            "early_window": age_sec < EARLY_WINDOW_SEC,
            # Audit fix: mirror Worker -- in the last 6 min the
            # contract is 'finish above strike', model prob (next-
            # direction style) is not comparable; never flag MISPRICED.
            "expiring": age_sec >= 540,
            "disagreement_pts": round(yes_edge, 2),
            "abs_disagreement_pts": round(abs(yes_edge), 2),
            "disagree_flag": abs(yes_edge) >= DISAGREE_PTS and age_sec < 540,
            "model_ahead": edge >= MISPRICED_EDGE_CENTS and age_sec < 540,
            "mispriced": edge >= MISPRICED_EDGE_CENTS and age_sec < 540}

POLYMARKET = "https://gamma-api.polymarket.com"
def fetch_polymarket_15m(coin):
    """Polymarket 15m Up/Down odds via public Gamma API (keyless,
    verified live 2026-12-26 for BTC/ETH/SOL/XRP; other coins may not
    list). Context comparison only: Polymarket global is not a venue
    the maintainer trades (US), and its settlement differs from Kalshi's.
    Returns None if no matching live market."""
    try:
        now = int(time.time())
        for off in (0, 900):
            ts = (now // 900) * 900 + off
            data = http_get_json(
                f"{POLYMARKET}/events?slug={coin.lower()}-updown-15m-{ts}",
                timeout=8)
            if not data: continue
            m = data[0]["markets"][0]
            bid, ask = m.get("bestBid"), m.get("bestAsk")
            if bid is None or ask is None: continue
            return {"slug": f"{coin.lower()}-updown-15m-{ts}",
                    "up_bid": float(bid), "up_ask": float(ask),
                    "up_mid": round((float(bid) + float(ask)) / 2, 4),
                    "end": m.get("endDate")}
        return None
    except Exception:
        return None


# Cross-venue prediction-market prices (the maintainer, 2026-12-26). Verified
# free/keyless same-window 15m venues beyond Polymarket global:
# Polymarket US public BBO (8/9 coins, no NEAR series) and Limitless
# public orderbook (BTC/ETH 15m only; crossed books sanity-gated).
def fetch_polymarket_us_15m(coin):
    if coin == "NEAR":
        return None
    try:
        now = datetime.now(timezone.utc)
        base = now.replace(minute=(now.minute // 15) * 15,
                           second=0, microsecond=0)
        stamp = base.strftime("%Y-%m-%d-%H%Mz").lower()
        c = coin.lower()
        slug = (f"cpc-btc-updown-15m-{stamp}" if coin == "BTC"
                else f"cpc{c}-{c}-updown-15m-{stamp}")
        d = http_get_json(
            f"https://gateway.polymarket.us/v1/markets/{slug}/bbo",
            timeout=8)
        md = d.get("marketData") or {}
        bid = float(md["bestBid"]["value"]); ask = float(md["bestAsk"]["value"])
        end = (base + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        return shadow.venue_entry("polymarket_us", "Polymarket US",
                                  bid, ask, end)
    except Exception:
        return None

def fetch_limitless_15m(coin):
    if coin not in ("BTC", "ETH"):
        return None
    try:
        base = int(time.time()) // 900 * 900
        slug = f"{coin.lower()}-up-or-down-15-min-{base}"
        d = http_get_json(
            f"https://api.limitless.exchange/markets/{slug}/orderbook",
            timeout=8)
        bid = float(d["bids"][0]["price"]); ask = float(d["asks"][0]["price"])
        end = datetime.fromtimestamp(base + 900, timezone.utc).isoformat().replace("+00:00", "Z")
        return shadow.venue_entry("limitless", "Limitless", bid, ask, end)
    except Exception:
        return None

def venue_line(r):
    """Prominent cross-venue strip for scan cards (mirrors app)."""
    k = r.get("kalshi_15m")
    k_txt = (f"Kalshi BUY YES {round(100*k['yes_ask'])}\u00a2 / BUY NO "
             f"{round(100*(1-k['yes_bid']))}\u00a2" if k
             else "Kalshi listing\u2026" if r.get("kalshi_status") == "listing"
             else "Kalshi no live book")
    vs = r.get("venues") or []
    if vs:
        v_txt = " \u00b7 ".join(
            f"{v['label']} UP {round(100*v['up_mid'])}\u00a2"
            + ("" if v["sane"] else f" ({v['note']})") for v in vs)
    else:
        v_txt = f"no other venue lists {r['coin']} this window"
    mm = next((s for s in (r.get("shadow") or {}).get("signals", [])
               if s["name"] == "xvenue_mismatch_v2"), None)
    delta = ""
    if mm and mm.get("gap_cents") is not None:
        g = mm["gap_cents"]
        who = ("other venues higher (more bullish)" if g > 0.5 else
               "other venues lower (more bearish)" if g < -0.5
               else "venues agree")
        delta = (f" \u00b7 \u0394 {g:+.1f}\u00a2 {who} \u00b7 "
                 f"\U0001F9EA mismatch value {mm['mismatch_cents']:+.1f}\u00a2")
    elif vs:
        delta = " \u00b7 gap can't be judged (no sane venue/Kalshi book)"
    return f"   \U0001F3DB\uFE0F {k_txt} vs {v_txt}{delta}"

def reliability_score(r, source_errors=0):
    """0-10 reliability next to every signal. Documented formula:
      base 1.0
      + strength:      min(3, |score|*6)         (|s| .22->1.3, .5->3)
      + agreement:     +1.5 social/chart agree, -1.0 disagree, 0 n/a
      + buzz:          +1.5 spike directional, +0.75 watch directional,
                       -1.0 spike undecided, -0.5 watch undecided,
                       -0.25 buzz baseline still cold-start
      + social sample: +1.0 >=15 authors, +0.5 >=8, +0.25 >=3,
                       -1.0 no social data
      + market quality:+0.5 Kalshi live, +0.5 spread <=2c / +0.25 <=5c,
                       -0.5 spread >10c, -0.5 no Kalshi market,
                       0.0 while "listing" in the rollover grace period
                       (a known ~1-min Kalshi delay must not drag the
                       score — the maintainer, 2026-12-26)
      - source errors: -0.25 each, cap -1.0
    Full 0-10 scale: the old hard cap at 6 was removed per the maintainer
    2026-12-29. The score is a display rating of signal strength/cleanliness,
    NOT a proven win rate — accuracy is tracked separately in the paper
    log/grader (momentum composite graded 49.1% out-of-sample, BACKTEST.md)."""
    comp = {"base": 1.0}
    comp["strength"] = round(min(3.0, abs(r["score"]) * 6), 2)
    comp["agreement"] = 1.5 if r["agree"] else (-1.0 if r["agree"] is not None else 0.0)
    bz = r.get("buzz") or {}
    lvl, directional = bz.get("level", "none"), bz.get("directional", False)
    comp["buzz"] = (1.5 if lvl == "spike" and directional else
                    0.75 if lvl == "watch" and directional else
                    -1.0 if lvl == "spike" else
                    -0.5 if lvl == "watch" else 0.0)
    if bz.get("label") == "cold_start":
        comp["buzz"] -= 0.25
    sd = r.get("social_detail") or {}
    authors = sd.get("authors", 0) if r["social"] is not None else 0
    comp["social_sample"] = (1.0 if authors >= 15 else 0.5 if authors >= 8
                             else 0.25 if authors >= 3 else
                             -1.0 if r["social"] is None else 0.0)
    k = r.get("kalshi_15m")
    status = r.get("kalshi_status") or kalshi_status(
        k, r.get("window_age_sec", window_age_sec()))
    if status == "live":
        spread_c = 100 * (k["yes_ask"] - k["yes_bid"])
        comp["market"] = 0.5 + (0.5 if spread_c <= 2 else
                                0.25 if spread_c <= 5 else
                                -0.5 if spread_c > 10 else 0.0)
    elif status == "listing":
        comp["market"] = 0.0  # rollover grace: neutral, not a demerit
    else:
        comp["market"] = -0.5
    comp["source_errors"] = -min(1.0, 0.25 * source_errors)
    raw = sum(comp.values())
    capped = max(0.0, min(float(RELIABILITY_CAP), raw))
    return {"score": int(round(capped)), "raw": round(raw, 2),
            "cap": RELIABILITY_CAP, "components": comp}

def _chicago_hm(iso):
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.astimezone(CHICAGO).strftime("%-I:%M%p CT").replace("AM","am").replace("PM","pm")
    except Exception:
        return iso or "?"

def _why_line(r):
    m15, m1h = r["metrics_15m"], r["metrics_1h"]
    trend = "1h trend up" if r["fund_1h"] > 0.1 else "1h trend down" if r["fund_1h"] < -0.1 else "1h flat"
    vwap = "above VWAP" if r["price"] > m15["vwap"] else "below VWAP"
    sellers = round(100 * (1 - m15["taker_buy_ratio"]))
    flow = f"sellers {sellers}% of flow" if sellers >= 55 else \
           f"buyers {100-sellers}% of flow" if sellers <= 45 else "flow balanced"
    bz = r.get("buzz") or {}
    buzz_txt = (f"BUZZ {bz['level'].upper()}" if bz.get("level") in ("watch", "spike")
                else "buzz normal")
    agree_txt = ("social agrees" if r["agree"] else
                 "social disagrees" if r["agree"] is not None else None)
    parts = [trend, vwap, flow, buzz_txt] + ([agree_txt] if agree_txt else [])
    return ", ".join(parts)

def signal_card(r):
    """Compact, quick-action card = future app component spec.
    Line 1: direction + reliability + edge flag. Line 2: contract to
    buy, model %, close time (CT). Line 3: why, in plain words."""
    if r.get("no_data"):
        return (f"\u26AA SIT OUT \u2014 {r['coin']} \u00b7 NO DATA "
                f"(kline fetch failed all sources; labeled, not faked)")
    icon = {"BUY UP": "\U0001F7E2", "BUY DOWN": "\U0001F534",
            "SIT OUT": "\u26AA"}[r["call"]]
    ea, rel = r.get("edge"), r["reliability"]["score"]
    status = r.get("kalshi_status") or kalshi_status(
        r.get("kalshi_15m"), r.get("window_age_sec", window_age_sec()))
    early = " (early window)" if ea and ea.get("early_window") else ""
    if ea and ea["mispriced"]:
        edge_txt = f"Model vs market {ea['edge_cents']:+.1f}pts MODEL\u2260MARKET{early}"
    elif ea:
        edge_txt = f"Model vs market {ea['edge_cents']:+.1f}pts (market agrees){early}"
    elif status == "listing":
        edge_txt = "Kalshi listing\u2026"
    elif status == "thin":
        edge_txt = "Kalshi book thin \u2014 no market read yet"
    else:
        edge_txt = "no Kalshi market"
    lines = [f"{icon} {r['call']} \u2014 {r['coin']} \u00b7 Reliability {rel}/10 \u00b7 {edge_txt}"]
    if ea and r["kalshi_15m"]:
        k = r["kalshi_15m"]
        model_pct = round(100 * (ea["model_prob_up"] if ea["favored_side"] == "YES"
                                 else 1 - ea["model_prob_up"]))
        direction = "UP" if ea["favored_side"] == "YES" else "DOWN"
        lines.append(f"   Kalshi BUY {ea['favored_side']} ask {ea['favored_ask_cents']}\u00a2 "
                     f"(YES {round(100*k['yes_mid'])}\u00a2) \u00b7 Model {direction} {model_pct}% "
                     f"\u00b7 closes {_chicago_hm(k['close_time'])}")
    elif status == "listing":
        lines.append("   New window \u2014 Kalshi listing (~1 min); "
                     "market read once the book forms")
    lines.append(venue_line(r))
    lines.append(f"   Why: {_why_line(r)}")
    lines.append("   " + chatter_line(r.get("stocktwits_chatter")))
    return "\n".join(lines)

def chatter_line(ch):
    """One-word Stocktwits chatter summary (the maintainer, 2026-12-26)."""
    if not ch:
        return "Stocktwits: \u25c6 FLAT \u00b7 no usable sample \u2014 labeled, not faked"
    arrow = {"UP": "\u25b2", "DOWN": "\u25bc", "FLAT": "\u25c6"}[ch["word"]]
    kw = ", ".join(k["term"] for k in ch["leading_keywords"][:3])
    txt = f"Stocktwits: {arrow} {ch['word']}"
    if kw:
        txt += f" \u00b7 keywords: {kw}"
    if ch["thin"]:
        txt += " \u00b7 thin sample"
    return txt

def print_mispriced(results):
    """MODEL vs MARKET section: every coin ranked by disagreement."""
    print("\n=== MODEL vs MARKET (model % minus Kalshi mid %; "
          f"flag MODEL\u2260MARKET at >= +{DISAGREE_PTS:.0f}pts) ===")
    print("Calibration unproven (logistic, score .22->55%); paper log is the judge.")
    # Ranked: judged edges first (by edge), then listing coins (not
    # judged, not ranked — rollover grace), then thin/missing books.
    def _rank(r):
        if r.get("edge"): return (0, -r["edge"]["edge_cents"])
        if r.get("kalshi_status") == "listing": return (1, 0)
        return (2, 0)
    ranked = sorted(results, key=_rank)
    any_flag = False
    for r in ranked:
        ea = r.get("edge")
        if not ea:
            if r.get("no_data"):
                print(f"  {r['coin']:<5} NO DATA \u2014 kline fetch failed "
                      f"all sources; no market read")
                continue
            status = r.get("kalshi_status")
            if status == "listing":
                print(f"  {r['coin']:<5} listing\u2026 new window "
                      f"(age {r.get('window_age_sec', 0):.0f}s of {ROLLOVER_GRACE_SEC}s grace) "
                      f"\u2014 Kalshi takes ~1 min to list; no market read yet")
            elif status == "thin":
                k = r["kalshi_15m"]
                print(f"  {r['coin']:<5} Kalshi book thin (bid {round(100*k['yes_bid'])}\u00a2 / "
                      f"ask {round(100*k['yes_ask'])}\u00a2) \u2014 no market read")
            else:
                print(f"  {r['coin']:<5} no live Kalshi 15m market \u2014 no market read")
            continue
        flag = "MODEL\u2260MARKET" if ea["mispriced"] else "market agrees"
        if ea.get("early_window"):
            flag += " (early window)"
        any_flag = any_flag or ea["mispriced"]
        vs = r.get("venues") or []
        pm_txt = (" | " + " \u00b7 ".join(
            f"{v['label']} UP {round(100*v['up_mid'])}\u00a2" for v in vs)) if vs else ""
        mm = next((s for s in (r.get("shadow") or {}).get("signals", [])
                   if s["name"] == "xvenue_mismatch_v2"), None)
        if mm and mm.get("mismatch_cents") is not None:
            pm_txt += f" | \u0394 {mm['gap_cents']:+.1f}\u00a2 mismatch value {mm['mismatch_cents']:+.1f}\u00a2"
        try:
            mins = (datetime.fromisoformat(r["kalshi_15m"]["close_time"].replace("Z", "+00:00"))
                    - datetime.now(timezone.utc)).total_seconds() / 60
            if mins < 10:
                pm_txt += f" | LATE WINDOW ({mins:.0f}m to close: contract mostly decided vs window open, edge not comparable to next-candle model)"
        except Exception:
            pass
        print(f"  {r['coin']:<5} {flag:<22} disagreement {ea['edge_cents']:+.1f}pts {ea['favored_side']} "
              f"(model UP {round(100*ea['model_prob_up'])}% vs Kalshi mid "
              f"{ea.get('market_mid_cents', round(100*r['kalshi_15m']['yes_mid']))}%)"
              f" \u00b7 call {r['call']} \u00b7 reliability {r['reliability']['score']}/10{pm_txt}")
    if not any_flag:
        if any(r.get("kalshi_status") == "listing" for r in results):
            print("  No model-vs-market disagreement flagged among listed books yet \u2014 "
                  "listing coins get judged once their books form.")
        else:
            print("  Model and market broadly agree this scan.")


# ---------- BEST EDGE + MISMATCHES (the maintainer, 2026-12-26) ----------
# "make all mismatches visible and pick the best edge on each 15m and
# give it its own tile" — app hero tile + mismatches board, mirrored
# here in scan output. Best edge = max price advantage among sane,
# non-expiring books (edge is None until a book is sane, so listing/
# thin coins can never win by inventing a price). Under +3c it is
# labeled best-available/no-mispricing, never dressed up as an edge.
def _mins_to_close(r):
    k = r.get("kalshi_15m")
    if not k or not k.get("close_time"):
        return None
    try:
        return (datetime.fromisoformat(k["close_time"].replace("Z", "+00:00"))
                - datetime.now(timezone.utc)).total_seconds() / 60
    except Exception:
        return None

def best_edge_result(results):
    eligible = [r for r in results if r.get("edge")
                and (_mins_to_close(r) is None or _mins_to_close(r) >= 6)]
    if not eligible:
        return None
    return max(eligible, key=lambda r: r["edge"]["edge_cents"])

def print_best_edge(results):
    best = best_edge_result(results)
    listing = [r["coin"] for r in results if r.get("kalshi_status") == "listing"]
    print("\n=== \U0001F3C6 BIGGEST MODEL\u2260MARKET DISAGREEMENT THIS 15M ===")
    if best is None:
        if listing:
            print(f"  \u23f3 LISTING\u2026 Kalshi still listing {', '.join(listing)} "
                  f"(~1 min rollover delay) \u2014 judged once books form; "
                  f"no price invented from a half-listed book. ACTION: WAIT.")
        elif any(r.get("edge") for r in results):
            print("  \u23f3 EXPIRING \u2014 contracts in last 6m, mostly decided; "
                  "disagreement read not comparable. ACTION: SKIP, wait for next window.")
        else:
            print("  No sane Kalshi book yet (thin/missing, labeled not faked). "
                  "ACTION: DO NOTHING.")
        return
    ea, rel = best["edge"], best["reliability"]["score"]
    early = " (early window \u2014 rough)" if ea.get("early_window") else ""
    model_pct = round(100 * (ea["model_prob_up"] if ea["favored_side"] == "YES"
                             else 1 - ea["model_prob_up"]))
    if ea["mispriced"]:
        print(f"  \U0001F3C6 {best['call']} \u2014 {best['coin']} \u00b7 BUY {ea['favored_side']} "
              f"\u00b7 model-vs-market disagreement {ea['edge_cents']:+.1f}pts "
              f"MODEL\u2260MARKET{early} \u00b7 reliability {rel}/10 \u00b7 model {model_pct}% "
              f"\u00b7 closes {_chicago_hm(best['kalshi_15m']['close_time'])}")
        if best["call"] == "SIT OUT":
            print("     ACTION: CAUTION \u2014 model disagrees with market but direction "
                  "didn't clear the bar; disciplined move is do nothing "
                  "until direction confirms. Paper-test only.")
        else:
            print("     ACTION: CONSIDER (paper-test only) \u2014 direction call "
                  "stands on its own; you tap any order yourself.")
    else:
        print(f"  {best['call']} \u2014 {best['coin']} \u00b7 BUY {ea['favored_side']} "
              f"\u00b7 disagreement {ea['edge_cents']:+.1f}pts{early} "
              f"\u00b7 reliability {rel}/10 \u00b7 model {model_pct}% "
              f"\u00b7 closes {_chicago_hm(best['kalshi_15m']['close_time'])}")
        print(f"     Model and market broadly agree this window "
              f"({ea['edge_cents']:+.1f}pts, under the +{DISAGREE_PTS:.0f}pt flag). "
              f"Judge the call on direction accuracy alone.")
    if listing:
        print(f"     ({len(listing)} coin(s) still listing: {', '.join(listing)} "
              f"\u2014 judged among live books)")

def compute_mismatches(results):
    """Every disagreement this window, biggest first. Significance:
    cents for price gaps, scaled units for the rest (mirrors app)."""
    out = []
    def lean(r):
        if r["call"] == "BUY UP": return 1
        if r["call"] == "BUY DOWN": return -1
        return 1 if r["score"] > 0.05 else -1 if r["score"] < -0.05 else 0
    def sh_sig(r, name):
        sh = r.get("shadow") or {}
        return next((s for s in sh.get("signals", []) if s["name"] == name), None)
    for r in results:
        coin, ea, L = r["coin"], r.get("edge"), lean(r)
        # 1) model vs Kalshi price — all coins ranked, incl. unjudged
        if ea:
            mins = _mins_to_close(r)
            model_pct = round(100 * (ea["model_prob_up"]
                              if ea["favored_side"] == "YES"
                              else 1 - ea["model_prob_up"]))
            if mins is not None and mins < 6:
                txt = (f"model {model_pct}% vs BUY {ea['favored_side']} ask "
                       f"{ea['favored_ask_cents']}\u00a2 \u2014 expiring (<6m), mostly decided, "
                       f"disagreement read not comparable")
            elif ea["mispriced"]:
                txt = (f"MODEL\u2260MARKET: model {model_pct}% {ea['favored_side']} "
                       f"vs market mid = {ea['edge_cents']:+.1f}pts disagreement"
                       + (" (early window \u2014 rough)" if ea.get("early_window") else ""))
            else:
                txt = (f"model {model_pct}% {ea['favored_side']} vs market mid "
                       f"= {ea['edge_cents']:+.1f}pts \u2014 market broadly agrees, "
                       f"no big disagreement"
                       + (" (early window)" if ea.get("early_window") else ""))
            out.append({"coin": coin, "type": "model vs price",
                        "sig": abs(ea["edge_cents"]),
                        "mag": f"{ea['edge_cents']:+.1f}pts", "text": txt})
        else:
            status = r.get("kalshi_status")
            txt = ("Kalshi still listing (~1 min rollover delay) \u2014 "
                   "model-vs-price can't be judged yet" if status == "listing"
                   else "Kalshi book thin/one-sided \u2014 can't judge honestly"
                   if status == "thin"
                   else "no live Kalshi market \u2014 can't judge")
            out.append({"coin": coin, "type": "model vs price", "sig": -1,
                        "mag": "\u2014", "text": txt})
        # 2) Kalshi vs other venues (consensus mismatch value)
        k = r.get("kalshi_15m")
        mm = sh_sig(r, "xvenue_mismatch_v2")
        if mm and mm.get("gap_cents") is not None and k:
            g = mm["gap_cents"]
            txt = (f"Kalshi YES {round(100*k['yes_mid'])}\u00a2 vs venue consensus "
                   f"UP {round(100*mm['consensus_up'])}\u00a2 ({mm['n_venues']} venue"
                   f"{'s' if mm['n_venues'] != 1 else ''}) \u2014 "
                   + (f"crowds agree (gap {g:+.1f}\u00a2, mismatch value "
                      f"{mm['mismatch_cents']:+.1f}\u00a2)" if abs(g) < 2
                      else f"{abs(g):.1f}\u00a2 gap, other venues "
                           f"{'more bullish' if g > 0 else 'more bearish'}; "
                           f"\U0001F9EA mismatch value {mm['mismatch_cents']:+.1f}\u00a2 "
                           f"after quality discount (part may be "
                           f"strike/settlement basis, not mispricing)"))
            out.append({"coin": coin, "type": "Kalshi vs venues",
                        "sig": abs(mm["mismatch_cents"]),
                        "mag": f"{mm['mismatch_cents']:+.1f}\u00a2", "text": txt})
        elif mm:
            out.append({"coin": coin, "type": "Kalshi vs venues", "sig": -1,
                        "mag": "\u2014",
                        "text": f"cross-venue gap can't be judged: {mm['note']}"})
        # 3) social vs chart
        soc, f15 = r.get("social"), r.get("fund_15m")
        if (soc is not None and f15 is not None and abs(soc) > 0.05
                and abs(f15) > 0.05 and (soc > 0) != (f15 > 0)):
            out.append({"coin": coin, "type": "social vs chart",
                        "sig": (abs(soc) + abs(f15)) * 10,
                        "mag": f"{soc - f15:+.2f}",
                        "text": f"social {'bullish' if soc > 0 else 'bearish'} "
                                f"({soc:+.2f}) fights 15m chart "
                                f"{'up' if f15 > 0 else 'down'} ({f15:+.2f}) "
                                f"\u2014 composite dampened x0.80"})
        # 4) price momentum (8h move) vs call — engine proxy for the
        #    app's momentum score (context, not scored)
        chg8 = r.get("chg_8h_pct")
        if chg8 is not None and L != 0 and abs(chg8) >= 0.5 \
                and (chg8 > 0) != (L > 0):
            out.append({"coin": coin, "type": "momentum vs call",
                        "sig": min(abs(chg8) * 4, 40),
                        "mag": f"{chg8:+.2f}%/8h",
                        "text": f"call/lean {'UP' if L > 0 else 'DOWN'} but price "
                                f"{chg8:+.2f}% over 8h \u2014 trading against the "
                                f"trend (context, not scored)"})
        # 5) shadow consensus vs main call/lean
        cons = (r.get("shadow") or {}).get("consensus") or {}
        cv = cons.get("value")
        if cv is not None and abs(cv) >= 0.25 and L != 0 and (cv > 0) != (L > 0):
            out.append({"coin": coin, "type": "shadow vs call",
                        "sig": abs(cv) * 20, "mag": f"{cv:+.2f}",
                        "text": f"\U0001F9EA shadow consensus leans {cons.get('direction')} "
                                f"({cv:+.2f}, {cons.get('n')} signals) against "
                                f"{r['call']} \u2014 paper-tested only"})
        # 6) settlement model vs Kalshi ask
        sp = sh_sig(r, "settlement_prob")
        if sp and sp.get("settle_edge_cents") is not None:
            out.append({"coin": coin, "type": "settlement vs price",
                        "sig": abs(sp["settle_edge_cents"]),
                        "mag": f"{sp['settle_edge_cents']:+.1f}pts",
                        "text": f"\U0001F9EA settlement P(up) "
                                f"{round(100*sp['p_settle_up'])}% vs Kalshi \u2014 "
                                f"settlement model vs market {sp['settle_edge_cents']:+.1f}pts "
                                f"on {sp['settle_edge_side']}. Experimental"})
        # 7) crowding / funding extremes vs direction
        for name, label in (("crowding_extreme", "crowding"),
                            ("funding_extreme", "funding")):
            s = sh_sig(r, name)
            if s and s.get("value") and L != 0 and (s["value"] > 0) != (L > 0):
                out.append({"coin": coin, "type": "crowding/funding",
                            "sig": abs(s["value"]) * 15,
                            "mag": f"{s['value']:+.2f}",
                            "text": f"{label} fights {r['call']}: {s['note']}"})
    return sorted(out, key=lambda m: -m["sig"])

def print_mismatches(results):
    rows = compute_mismatches(results)
    judged = sum(1 for m in rows if m["sig"] >= 0)
    print(f"\n=== MISMATCHES ({len(rows)} disagreements this window, "
          f"{judged} judged, {len(rows)-judged} can't-judge yet; biggest first) ===")
    if not rows:
        print("  No mismatches this window \u2014 model, venues, social, "
              "momentum and shadow all agree.")
        return
    for m in rows:
        print(f"  {m['coin']:<5} [{m['type']}] {m['mag']:>8}  {m['text']}")

# ---------- Combine ----------
WEIGHTS = {"fund_15m": 0.35, "fund_1h": 0.25, "social": 0.25, "derivs": 0.15}
CALL_THRESHOLD = 0.22   # |score| needed for BUY UP/DOWN; else SIT OUT

def derivs_score(ctx):
    """Funding crowding: very positive funding = crowded longs (fade), negative = squeeze fuel.
    Missing ctx/funding returns None (2.1 audit): unavailable is NOT
    a neutral 0 -- caller redistributes the weight, like social."""
    if not ctx or ctx.get("funding_1h") is None:
        return None, "derivs unavailable (no Hyperliquid funding data)"
    f = ctx["funding_1h"]  # Hyperliquid funding is hourly
    s = clamp(-f * 4000)   # +0.025%/h funding -> -1 (max crowded)
    oi = ctx.get("open_interest")
    return s, f"funding {f*100:+.4f}%/h, OI {oi:,.0f}" if oi is not None else f"funding {f*100:+.4f}%/h, OI unavailable"

def _shadow_pass(r, okx_ls, btc_candles15, ai_by_coin, eth_candles15=None):
    """Shadow signals + AI/enhanced appends for one coin.
    Failure-isolated by caller: a shadow error must never abort
    the scan or lose the other coins' paper-log rows."""
    mins_left = None
    if r["kalshi_15m"]:
        try:
            mins_left = (datetime.fromisoformat(
                r["kalshi_15m"]["close_time"].replace("Z", "+00:00"))
                - datetime.now(timezone.utc)).total_seconds() / 60
        except Exception:
            mins_left = None
    book = shadow.fetch_coinbase_book(r["coin"])
    liq = shadow.fetch_okx_liquidations(r["coin"])
    rti = shadow.fetch_rti_proxy(r["coin"])
    r["shadow"] = shadow.compute_shadow(
        r["coin"], r["_candles15"], r["metrics_15m"], r["score"],
        r["kalshi_15m"], r["polymarket_15m"], okx_ls.get(r["coin"]),
        r["_hl_ctx"], btc_candles15, book, kalshi_fee_cents, mins_left,
        rti=rti, venues=r.get("venues"), eth_candles15=eth_candles15,
        buzz_z=(r.get("buzz") or {}).get("z"),
        stale_sec=r.get("kline_stale_sec"))
    r["shadow"]["signals"].append(shadow.liquidation_signal(liq))
    ai = ai_by_coin.get(r["coin"])
    r["ai_sentiment"] = ai
    ai_sig = ai_sentiment.ai_signal(r["coin"], ai, r.get("social"), r["call"])
    r["shadow"]["signals"].append(ai_sig)
    _aa = next((x for x in r["shadow"]["signals"]
                if x["name"] == "allaboutai_correction"), None)
    _lg = next((x for x in r["shadow"]["signals"]
                if x["name"] == "lgbm_5w"), None)
    r["shadow"]["signals"].append(shadow.ai_enhanced_signal(
        _aa, _lg.get("blend_p_up") if _lg else None, ai_sig,
        (r.get("buzz") or {}).get("level"), r["call"],
        r["kalshi_15m"], kalshi_fee_cents))
    _enh = next((x for x in r["shadow"]["signals"]
                 if x["name"] == "ai_enhanced"), None)
    r["shadow"]["signals"].append(shadow.shrink_to_mid_signal(
        _enh, r["kalshi_15m"], kalshi_fee_cents))
    _c5 = None
    try:
        _c5 = fetch_klines(r["coin"], "5m", 160)
        _edge = r.get("edge") or {}
        r["shadow"]["signals"].append(chartscanai.signal(
            _c5, edge_by_dir={"UP": _edge.get("yes_edge_cents"),
                              "DOWN": _edge.get("no_edge_cents")}))
    except Exception as e:
        r["shadow"]["signals"].append(
            {"name": "chartscanai", "value": None, "flagged": False,
             "tier": None, "note": f"ChartScanAI 5m fetch failed: {e}"[:160]})
    # Chart Intelligence (2026-12-29): deterministic patterns /
    # structure / formations on 15m (+5m confluence when fetched).
    # Shadow only, zero scoring weight, developing != confirmed.
    _by_tf = {"15m": r["_candles15"]}
    if _c5:
        _by_tf["5m"] = _c5
    r["shadow"]["signals"].append(
        chart_intelligence.shadow_signal(r["_candles15"], _by_tf))
    r["shadow"]["signals"].append(shadow.shift_watch_signal(
        r["shadow"]["signals"], r["call"],
        (r["_hl_ctx"] or {}).get("funding_1h")))
    # Log OI/funding snapshots so ΔOI shadow can be graded later
    r["_oi"] = (r["_hl_ctx"] or {}).get("open_interest")
    r["_funding"] = (r["_hl_ctx"] or {}).get("funding_1h")
    del r["_candles15"], r["_hl_ctx"]

def no_data_result(coin, error, social_path, st_chatter):
    """Per-coin failure isolation (2026-12-28): one coin's data
    failure logs a labeled NO DATA / SIT OUT row instead of
    aborting the whole scan (Binance 418 incident)."""
    age_sec = window_age_sec()
    return {
        "ts": datetime.now(timezone.utc).isoformat(), "coin": coin,
        "price": None, "score": 0.0, "call": "SIT OUT",
        "fund_15m": None, "fund_1h": None, "social": None,
        "social_detail": None, "buzz": None,
        "call_threshold": CALL_THRESHOLD,
        "stocktwits_chatter": st_chatter.get(coin),
        "derivs": None, "derivs_note": "no data",
        "agree": None, "metrics_15m": None, "metrics_1h": None,
        "chg_8h_pct": None, "reasons_15m": [], "reasons_1h": [],
        "kalshi_15m": None, "window_age_sec": round(age_sec, 1),
        "early_window": age_sec < EARLY_WINDOW_SEC,
        "rollover_grace": age_sec < ROLLOVER_GRACE_SEC,
        "kalshi_status": "no_data", "book_sane": False,
        "polymarket_15m": None, "venues": [],
        "social_source": os.path.basename(social_path),
        "edge": None, "shadow": None, "ai_sentiment": None,
        "reliability": {"score": 0, "raw": 0.0, "cap": RELIABILITY_CAP,
                        "components": {"no_data": str(error)[:200]}},
        "no_data": True, "error": str(error)[:300],
        "kline_source": None, "kline_stale_sec": None,
        "_oi": None, "_funding": None,
    }

def scan(social_path, update_baseline=True, use_buzz=True, use_ai=True):
    posts = load_social(social_path)
    # Engine-direct buzz sources (Stocktwits posts + /biz/ + HN volumes;
    # see SOURCE_SHOOTOUT.md). Stocktwits posts join the keyword scorer;
    # per-source volumes feed unusual-buzz anomaly detection (buzz.py).
    buzz_data = buzz_sources.collect_buzz() if use_buzz else None
    if buzz_data and buzz_data["posts"]:
        posts = posts + buzz_data["posts"]
    social = kw.keyword_scores(posts, update_baseline=update_baseline)
    # AI second voice (CryptoBERT, shadow): complements the algo —
    # agreement = confidence display, disagreement = caution flag.
    # Zero weight in score/reliability/edge/consensus (the maintainer
    # 2026-12-27). Failure-isolated: {} -> keyword system only.
    ai_by_coin = ai_sentiment.ai_scores(posts) if use_ai else {}
    # Stocktwits-only chatter one-word verdict (the maintainer, 2026-12-26):
    # UP/DOWN/FLAT from majority keyword weight, display only.
    st_posts = {}
    if buzz_data:
        for c in COINS:
            st = (buzz_data.get("sources", {}).get("stocktwits", {})
                  .get(c, {}))
            st_posts[c] = st.get("posts", [])
    st_chatter = kw.stocktwits_chatter(st_posts) if st_posts else {}
    buzz_state = buzz.load_state() if use_buzz else {}
    hl = fetch_hyperliquid_ctx()
    okx_ls = free_feeds.okx_long_short()  # shadow crowding signal input
    btc_candles15 = None
    eth_candles15 = None
    results = []
    for coin in COINS:
        try:
            c15 = fetch_klines(coin, "15m", 120)
            if coin == "BTC": btc_candles15 = c15
            if coin == "ETH": eth_candles15 = c15
            c1h = fetch_klines(coin, "1h", 120)
            s15, r15, m15 = fundamentals_score(c15[-96:])   # ~24h VWAP window
            s1h, r1h, m1h = fundamentals_score(c1h[-48:])
            ds, dnote = derivs_score(hl.get(coin))
            soc = social.get(coin)
            # Unusual buzz: volume anomaly vs rolling baseline (buzz.py).
            # Spike + directional crowd split -> amplify social score (cap x1.30).
            # Spike with no split -> volatility warning, wider SIT OUT zone.
            bz = None
            soc_score = soc["score"] if soc else None
            threshold = CALL_THRESHOLD
            if use_buzz:
                volumes = dict((buzz_data or {}).get("volumes", {}).get(coin, {}))
                if soc:
                    volumes["social_mentions"] = soc["mentions"]
                bz = buzz.assess(coin, volumes, buzz_state,
                                 bull_w=soc["bull_w"] if soc else None,
                                 bear_w=soc["bear_w"] if soc else None,
                                 social_score=soc_score,
                                 base_threshold=CALL_THRESHOLD)
                if bz["social_score_adj"] is not None:
                    soc_score = bz["social_score_adj"]
                threshold = bz["call_threshold_adj"]
                if update_baseline:
                    buzz.update_state(buzz_state, coin, volumes)
            w = dict(WEIGHTS)
            if not soc:  # redistribute social weight to fundamentals, say so
                w["fund_15m"] += w["social"] * 0.6; w["fund_1h"] += w["social"] * 0.4
                w["social"] = 0.0
            if ds is None:  # 2.1: missing derivs redistributes, never 0*weight
                w["fund_15m"] += w["derivs"] * 0.6; w["fund_1h"] += w["derivs"] * 0.4
                w["derivs"] = 0.0
            total = (w["fund_15m"] * s15 + w["fund_1h"] * s1h +
                     w["social"] * (soc_score or 0) +
                     w["derivs"] * (ds or 0))
            # Agreement bonus/penalty: social vs chart alignment is the core idea
            agree = None
            if soc and abs(soc["score"]) > 0.1 and abs(s15) > 0.1:
                agree = (soc["score"] > 0) == (s15 > 0)
                total = clamp(total * (1.15 if agree else 0.8))
            call = ("BUY UP" if total >= threshold else
                    "BUY DOWN" if total <= -threshold else "SIT OUT")
            # Stale-cache guard: candles older than 30 min must not
            # produce a directional call (labeled, forced SIT OUT).
            kline_stale = c15[-1].get("cache_age_sec")
            if kline_stale and kline_stale > 1800 and call != "SIT OUT":
                print(f"  [warn] {coin} klines stale {kline_stale}s "
                      f"(cache) — call forced SIT OUT", file=sys.stderr)
                call = "SIT OUT"
            kalshi = fetch_kalshi_15m(coin)
            age_sec = window_age_sec()
            polymarket = fetch_polymarket_15m(coin)
            if polymarket and kalshi:
                try:
                    pm_end = datetime.fromisoformat(polymarket["end"].replace("Z", "+00:00"))
                    k_end = datetime.fromisoformat(kalshi["close_time"].replace("Z", "+00:00"))
                    if abs((pm_end - k_end).total_seconds()) > 120:
                        polymarket = None  # different window: not comparable
                except Exception:
                    polymarket = None
            # Cross-venue externals (same-window only): Polymarket global,
            # Polymarket US, Limitless. Sanity-gated in shadow.venue_entry.
            venues = []
            if polymarket:
                venues.append(shadow.venue_entry(
                    "polymarket", "Polymarket", polymarket["up_bid"],
                    polymarket["up_ask"], polymarket.get("end")))
            for fetch in (fetch_polymarket_us_15m, fetch_limitless_15m):
                v = fetch(coin)
                if v:
                    if kalshi and v.get("end"):
                        try:
                            v_end = datetime.fromisoformat(v["end"].replace("Z", "+00:00"))
                            k_end = datetime.fromisoformat(kalshi["close_time"].replace("Z", "+00:00"))
                            if abs((v_end - k_end).total_seconds()) > 120:
                                continue  # different window: not comparable
                        except Exception:
                            continue
                    venues.append(v)
            results.append({
                "ts": datetime.now(timezone.utc).isoformat(), "coin": coin,
                "price": m15["price"], "score": round(total, 3), "call": call,
                "fund_15m": round(s15, 3), "fund_1h": round(s1h, 3),
                "social": (round(soc_score, 3) if soc_score is not None else None),
                "social_detail": soc, "buzz": bz, "call_threshold": threshold,
                "stocktwits_chatter": st_chatter.get(coin),
                "derivs": (round(ds, 3) if ds is not None else None), "derivs_note": dnote,
                "agree": agree, "metrics_15m": m15, "metrics_1h": m1h,
                "chg_8h_pct": (round(100 * (c15[-1]["c"] / c15[-33]["c"] - 1), 3)
                               if len(c15) > 32 and c15[-33]["c"] else None),
                "reasons_15m": r15, "reasons_1h": r1h, "kalshi_15m": kalshi,
                "window_age_sec": round(age_sec, 1),
                "early_window": age_sec < EARLY_WINDOW_SEC,
                "rollover_grace": age_sec < ROLLOVER_GRACE_SEC,
                "kalshi_status": kalshi_status(kalshi, age_sec),
                "book_sane": kalshi_book_sane(kalshi),
                "polymarket_15m": polymarket, "venues": venues,
                "social_source": (os.path.basename(social_path) if posts else "NONE (stub empty)"),
                "kline_source": c15[-1].get("src"),
                "kline_source_1h": c1h[-1].get("src"),
                "kline_stale_sec": c15[-1].get("cache_age_sec"),
                "_candles15": c15, "_hl_ctx": hl.get(coin),
            })
        except Exception as e:
            # Per-coin isolation: log NO DATA, keep scanning.
            print(f"  [warn] {coin} scan failed, NO DATA row: {e}",
                  file=sys.stderr)
            results.append(no_data_result(coin, e, social_path,
                                          st_chatter))
    # Mispricing + reliability (needs final score/call/kalshi per coin)
    n_errors = len((buzz_data or {}).get("errors", {})) if use_buzz else 0
    for r in results:
        if r.get("no_data"):
            continue  # labeled NO DATA row; defaults already set
        r["edge"] = edge_analysis(r["score"], r["kalshi_15m"],
                                  age_sec=r["window_age_sec"])
        r["reliability"] = reliability_score(r, source_errors=n_errors)
        # Shadow signals (experimental, paper-tested only — never in
        # score/reliability; see shadow.py + DESIGN.md registry)
        try:
            _shadow_pass(r, okx_ls, btc_candles15, ai_by_coin,
                         eth_candles15=eth_candles15)
        except Exception as e:
            print(f"  [warn] {r['coin']} shadow pass failed: {e}",
                  file=sys.stderr)
            r.setdefault("shadow", None)
            r.setdefault("ai_sentiment", ai_by_coin.get(r["coin"]))
            r["_oi"] = (r.get("_hl_ctx") or {}).get("open_interest")
            r["_funding"] = (r.get("_hl_ctx") or {}).get("funding_1h")
            r.pop("_candles15", None); r.pop("_hl_ctx", None)
    if use_buzz and update_baseline:
        buzz.save_state(buzz_state)
    if buzz_data and buzz_data.get("errors"):
        print(f"  [warn] buzz source errors: {buzz_data['errors']}", file=sys.stderr)
    return results

def print_results(results, compact=False):
    fg, trend = free_feeds.fear_greed(), free_feeds.coingecko_trending()
    ctx = []
    if fg: ctx.append(f"Fear & Greed {fg['value']} ({fg['label']})")
    if trend: ctx.append("CoinGecko trending: " + ", ".join(f"{c} #{r}" for c, r in sorted(trend.items(), key=lambda x: x[1])))
    if ctx: print("Context (not in score): " + " | ".join(ctx))
    # Second-hunt context feeds (2026-12-26, free_feeds.py): printed and
    # paper-logged for future v2 evaluation, NOT in the score.
    ls = free_feeds.okx_long_short()
    if ls: print("OKX long/short acct ratio (context): " + " ".join(
        f"{c} {ls[c]['ratio']:.2f}" for c in free_feeds.COINS if c in ls))
    db = free_feeds.deribit_context()
    if db: print(f"Deribit (context): DVOL BTC {db.get('dvol_btc')} ETH {db.get('dvol_eth')} "
                  f"| BTC put/call OI {db.get('btc_pc_oi')} vol {db.get('btc_pc_vol')}")
    dl = free_feeds.defillama_stablecoins()
    if dl: print(f"Stablecoins (context): ${dl['total_b']}B total, "
                 f"1d {dl['change_1d_m']:+}M, 7d {dl['change_7d_m']:+}M")
    mp = free_feeds.mempool_context()
    if mp: print(f"BTC mempool (context): congestion {mp.get('fastest_fee')} sat/vB, "
                 f"{mp.get('mempool_count')} txs pending")
    cc = free_feeds.coincodex_btc_crosscheck()
    if cc: print(f"CoinCodex cross-check (context): BTC ${cc.get('btc_price'):,.0f} "
                 f"({cc.get('change_1h_pct'):+.2f}% 1h)")
    print(f"\n=== Crypto signal scan {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} "
          f"(15m/1h momentum, read-only, paper only) ===")
    listing = [r["coin"] for r in results if r.get("kalshi_status") == "listing"]
    if listing:
        live = sum(1 for r in results if r.get("kalshi_status") == "live")
        print(f"\u23f3 New window \u2014 Kalshi listing (~1 min): {live}/9 markets live, "
              f"still listing: {', '.join(listing)}. Edges for listing coins "
              f"are not judged until their books form.")
    print_best_edge(results)
    per_coin = {r["coin"]: r["stocktwits_chatter"] for r in results
                if r.get("stocktwits_chatter")}
    if per_coin:
        overall = kw.chatter_summary(per_coin)
        chips = " ".join(
            f"{c} {'▲' if per_coin[c]['word']=='UP' else '▼' if per_coin[c]['word']=='DOWN' else '◆'}"
            f"{per_coin[c]['word']}" for c in COINS if c in per_coin)
        print(f"\nStocktwits chatter, all coins one word: "
              f"{chatter_line(overall).replace('Stocktwits: ', '')} "
              f"(bull {overall['bull_w']} vs bear {overall['bear_w']}, "
              f"split {overall['split']:+.0%}; crowd skews permabull)")
        print(f"  per coin: {chips}")
    print("\n--- Signal cards (quick read) ---")
    for r in sorted(results, key=lambda x: -abs(x["score"])):
        print(signal_card(r))
    print_mispriced(results)
    print_mismatches(results)
    if compact:
        return
    print("\n--- Detail (verbose) ---")
    for r in sorted(results, key=lambda x: -abs(x["score"])):
        if r.get("no_data"):
            print(f"\nSIT OUT — {r['coin']}   NO DATA: {r.get('error')}")
            continue
        head = f"{r['call']} — {r['coin']}" if r["call"] != "SIT OUT" else f"SIT OUT — {r['coin']}"
        print(f"\n{head}   score {r['score']:+.2f}   price {r['price']:.6g}")
        print(f"  fundamentals 15m {r['fund_15m']:+.2f} | 1h {r['fund_1h']:+.2f} | "
              f"derivs {r['derivs']:+.2f} ({r['derivs_note']})" if r['derivs'] is not None
              else f"derivs unavailable ({r['derivs_note']})")
        if r["social"] is not None:
            sd = r["social_detail"]
            vel = f", velocity {sd['velocity_ratio']}x baseline" if sd.get('velocity_ratio') else ""
            print(f"  social {r['social']:+.2f} ({sd['mentions']} posts, {sd['authors']} authors "
                  f"[{sd['bull_authors']} bull/{sd['bear_authors']} bear], "
                  f"keyword hits bull {sd['bull_hits']} / bear {sd['bear_hits']} / arousal {sd['arousal_hits']}, "
                  f"weighted {sd['bull_w']:.1f} vs {sd['bear_w']:.1f}{vel}; "
                  f"terms: {', '.join(sd['top_terms']) or 'none'}; "
                  f"social/chart {'AGREE' if r['agree'] else 'DISAGREE' if r['agree'] is not None else 'n/a'})")
        else:
            print(f"  social: NO DATA (source: {r['social_source']}) — weight moved to fundamentals")
        ch = r.get("stocktwits_chatter")
        if ch:
            bull_kw = ", ".join(f"{k['term']} x{k['count']}"
                                for k in ch["bull_keywords"]) or "none"
            bear_kw = ", ".join(f"{k['term']} x{k['count']}"
                                for k in ch["bear_keywords"]) or "none"
            print(f"  {chatter_line(ch)} (split {ch['split']:+.0%}, "
                  f"{ch['authors']} keyword authors "
                  f"[{ch['bull_authors']} bull/{ch['bear_authors']} bear], "
                  f"{ch['posts']} posts scanned; bull keywords: {bull_kw}; "
                  f"bear keywords: {bear_kw}; crowd skews permabull)")
        if r.get("buzz"):
            print(f"  buzz: {r['buzz']['reason']}")
        print(f"  15m: {'; '.join(r['reasons_15m'])}")
        print(f"  1h : {'; '.join(r['reasons_1h'])}")
        sh = r.get("shadow")
        if sh:
            cons = sh["consensus"]
            print(f"  shadow (experimental, not in score): consensus "
                  f"{cons['value'] if cons['value'] is not None else 'n/a'} "
                  f"({cons['direction']}, {cons['n']} signals)")
            for s in sh["signals"]:
                v = f"{s['value']:+.2f}" if s["value"] is not None else " n/a"
                print(f"    [{s['name']}] {v} {s['direction']} — {s['note']}")
        rel = r["reliability"]
        print(f"  reliability {rel['score']}/10 (raw {rel['raw']}, cap {rel['cap']} pre-validation; "
              f"components {rel['components']})")
        if r["kalshi_15m"]:
            k = r["kalshi_15m"]
            print(f"  Kalshi 15m {k['ticker']} YES mid {k['yes_mid']:.2f} "
                  f"(bid {k['yes_bid']:.2f}/ask {k['yes_ask']:.2f}, closes {k['close_time']}, "
                  f"status {r.get('kalshi_status')}, window age {r.get('window_age_sec', 0):.0f}s)")
            ea = r["edge"]
            if ea:
                early = " (early window)" if ea.get("early_window") else ""
                print(f"  model UP {ea['model_prob_up']*100:.0f}% | edge YES {ea['yes_edge_cents']:+.1f}c "
                      f"NO {ea['no_edge_cents']:+.1f}c | "
                      f"{'MISPRICED' if ea['mispriced'] else 'priced in / no edge'}{early}")
            elif r.get("kalshi_status") == "listing":
                print(f"  Kalshi listing\u2026 (rollover grace {ROLLOVER_GRACE_SEC}s) "
                      f"\u2014 edge not judged until the book forms")
            else:
                print(f"  Kalshi book thin (spread {k.get('spread_cents')}c) "
                      f"\u2014 edge not judged")
            for v in r.get("venues") or []:
                print(f"  {v['label']} 15m UP bid {v['up_bid']:.2f}/ask {v['up_ask']:.2f} "
                      f"mid {v['up_mid']:.2f}"
                      + ("" if v["sane"] else f" ({v['note']})")
                      + " (context only, different venue/settlement)")
            print(venue_line(r).strip())
        elif r.get("kalshi_status") == "listing":
            print(f"  Kalshi 15m: listing\u2026 new window "
                  f"(age {r.get('window_age_sec', 0):.0f}s, grace {ROLLOVER_GRACE_SEC}s) "
                  f"\u2014 expected ~1 min delay, not a failure")
        else:
            print(f"  Kalshi 15m: no live/quoted market found via public API")

def log_paper(results):
    ls = free_feeds.okx_long_short()  # context, logged for v2 evaluation
    best = best_edge_result(results)
    best_coin = best["coin"] if best else None
    with open(PAPER_LOG, "a") as f:
        for r in results:
            row = {k: r[k] for k in
                   ("ts","coin","price","score","call","fund_15m","fund_1h",
                    "social","derivs","agree","kalshi_15m","social_source")}
            if r.get("buzz"):
                row["buzz_level"] = r["buzz"]["level"]
                row["buzz_z"] = r["buzz"]["z"]
                row["buzz_top_source"] = r["buzz"]["top_source"]
            if r["coin"] in ls:
                row["okx_ls_ratio"] = ls[r["coin"]]["ratio"]
            ea = r.get("edge")
            row["model_prob_up"] = ea["model_prob_up"] if ea else None
            row["edge_cents"] = ea["edge_cents"] if ea else None
            row["edge_side"] = ea["favored_side"] if ea else None
            row["mispriced"] = ea["mispriced"] if ea else None
            row["best_edge"] = (r["coin"] == best_coin)
            row["reliability"] = r["reliability"]["score"]
            row["reliability_raw"] = r["reliability"]["raw"]
            # Rollover context: lets the grader split early-window /
            # listing-era flags from mid-window ones later.
            row["window_age_sec"] = r.get("window_age_sec")
            row["early_window"] = r.get("early_window")
            row["kalshi_status"] = r.get("kalshi_status")
            row["book_sane"] = r.get("book_sane")
            row["polymarket_up_mid"] = (r["polymarket_15m"]["up_mid"]
                                        if r.get("polymarket_15m") else None)
            row["venues"] = r.get("venues")
            _mm = next((s for s in (r.get("shadow") or {}).get("signals", [])
                        if s["name"] == "xvenue_mismatch_v2"), None)
            row["xvenue_gap_cents"] = _mm.get("gap_cents") if _mm else None
            row["xvenue_mismatch_cents"] = (_mm.get("mismatch_cents")
                                            if _mm else None)
            row["xvenue_consensus_up"] = _mm.get("consensus_up") if _mm else None
            if r.get("shadow"):
                row["shadow"] = shadow.compact_for_log(r["shadow"])
            if is_sample_source(r.get("social_source")):
                row["sample"] = True
                row["quarantined"] = True
            ch = r.get("stocktwits_chatter")
            row["stocktwits_word"] = ch["word"] if ch else None
            row["stocktwits_top_keywords"] = (
                [k["term"] for k in ch["leading_keywords"]] if ch else None)
            row["stocktwits_split"] = ch["split"] if ch else None
            row["stocktwits_thin"] = ch["thin"] if ch else None
            _ai = next((x for x in (r.get("shadow") or {}).get("signals", [])
                        if x["name"] == "ai_sentiment"), None)
            row["ai_p_up"] = _ai.get("p_up") if _ai else None
            row["ai_word"] = _ai.get("word") if _ai else None
            row["ai_agree_keyword"] = _ai.get("agree_keyword") if _ai else None
            row["ai_agree_call"] = _ai.get("agree_call") if _ai else None
            _lg = next((x for x in (r.get("shadow") or {}).get("signals", [])
                        if x["name"] == "lgbm_5w"), None)
            row["lgbm_p_up"] = _lg.get("p_up") if _lg else None
            row["lgbm_blend_p_up"] = _lg.get("blend_p_up") if _lg else None
            _aa = next((x for x in (r.get("shadow") or {}).get("signals", [])
                        if x["name"] == "allaboutai_correction"), None)
            row["allaboutai_p_up"] = _aa.get("p_up") if _aa else None
            row["allaboutai_correction_cents"] = (_aa.get("correction_cents")
                                                  if _aa else None)
            _enh = next((x for x in (r.get("shadow") or {}).get("signals", [])
                         if x["name"] == "ai_enhanced"), None)
            row["ai_enhanced_p_up"] = _enh.get("p_up") if _enh else None
            row["ai_enhanced_correction_cents"] = (_enh.get("correction_cents")
                                                   if _enh else None)
            row["ai_enhanced_agree_core"] = _enh.get("agree_core") if _enh else None
            row["kline_source"] = r.get("kline_source")
            row["kline_stale_sec"] = r.get("kline_stale_sec")
            if r.get("no_data"):
                row["no_data"] = True
                row["error"] = r.get("error")
            row["hl_open_interest"] = r.get("_oi")
            row["hl_funding_1h"] = r.get("_funding")
            f.write(json.dumps(row) + "\n")
    print(f"\nLogged {len(results)} signals to {PAPER_LOG}")
    try:
        import push_alerts
        push_alerts.maybe_send(results)
    except Exception as e:
        print(f"  [push] skipped: {e}")

def is_sample_source(name):
    """True for fabricated sample/test social feeds (sample_*.json)."""
    return bool(name) and os.path.basename(str(name)).startswith("sample")

def is_quarantined(row):
    """Rows that must never count toward grading / the 200-call proof:
    explicitly quarantined/sample-tagged, or sourced from a sample feed.
    (The 2026-12-26 3:21am sample rows were also moved to
    paper_log_sample_quarantine.jsonl; this check is defense in depth.)"""
    return bool(row.get("quarantined") or row.get("sample")
                or is_sample_source(row.get("social_source")))

def _window_close_time(row):
    """Kalshi 15m window close for a logged row: contract close_time if
    logged, else the next 15m boundary after the scan timestamp."""
    k = row.get("kalshi_15m") or {}
    if k.get("close_time"):
        return datetime.fromisoformat(k["close_time"].replace("Z", "+00:00"))
    ts = datetime.fromisoformat(row["ts"])
    epoch = int(ts.timestamp())
    return datetime.fromtimestamp(epoch - epoch % 900 + 900, timezone.utc)

def fetch_window_candle(coin, close_dt):
    """Coinbase 15m candle for the window ending at close_dt, or None.
    the maintainer chose Coinbase as the grader's primary candle source
    (2026-12-28); Binance is fallback only if Coinbase fails or has
    no candle for the window, and fallback candles stay labeled
    src="binance". Kalshi settles on a CF Benchmarks (BRTI) 60s
    average vs the window strike -- neither exchange candle is the
    settlement; window open->close is direction grading only."""
    open_ms = int(close_dt.timestamp()) * 1000 - 900_000
    # Coinbase primary (same 15m window; direction grading only).
    try:
        start = datetime.fromtimestamp(open_ms / 1000, timezone.utc)
        raw = http_get_json(
            f"{COINBASE}/products/{coin}-USD/candles?granularity=900"
            f"&start={start.isoformat()}&end={close_dt.isoformat()}")
        for k in raw or []:
            if k[0] * 1000 == open_ms:
                return {"t": open_ms, "o": float(k[3]),
                        "c": float(k[4]), "src": "coinbase"}
        # Coinbase answered without the window: try Binance fallback.
    except Exception:
        pass  # fall through to Binance fallback
    if _binance_blocked():
        return None
    try:
        raw = http_get_json(
            f"{BINANCE}/klines?symbol={coin}USDT&interval=15m"
            f"&startTime={open_ms}&endTime={open_ms + 900_000}&limit=2")
    except HttpError as e:
        if e.status in (418, 429):
            _trip_binance_breaker(f"grader HTTP {e.status}")
        return None
    except Exception:
        return None
    for k in raw or []:
        if k[0] == open_ms:
            return {"t": k[0], "o": float(k[1]),
                    "c": float(k[4]), "src": "binance"}
    return None

def _kalshi_t60_mid_yes(coin, ticker, close_dt):
    """Kalshi YES mid at T-60s (start of settlement averaging) from
    public 1m candlesticks, keyless (verified 2026-12-26), or None
    when no candle ends at T-60s. Immutable once the window closes,
    so the grader caches it per ticker (see _clv_values)."""
    import urllib.request as _u
    close_ts = int(close_dt.timestamp())
    url = (f"https://api.elections.kalshi.com/trade-api/v2/series/"
           f"KX{coin}15M/markets/{ticker}/candlesticks"
           f"?start_ts={close_ts-180}&end_ts={close_ts}&period_interval=1")
    req = _u.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with _u.urlopen(req, timeout=10) as resp:
        d = json.loads(resp.read().decode())
    candles = d.get("candlesticks") or []
    target = [c for c in candles if c.get("end_period_ts") == close_ts - 60]
    if not target:
        return None
    c = target[-1]
    bid = float(c["yes_bid"]["close_dollars"]); ask = float(c["yes_ask"]["close_dollars"])
    # Audit fix: an empty/one-sided T-60 book (bid 0 / ask 1) invents
    # a 50c mid and poisons CLV. Require a sane two-sided book.
    if not (0 < bid < ask < 1 and 100 * (ask - bid) <= MAX_SANE_SPREAD_CENTS):
        return None
    return (bid + ask) / 2

def _clv_cents_from_mid(mid_yes, call, kalshi):
    """CLV in cents: T-60s mid (favored side) minus entry ask."""
    if call == "BUY UP":
        return 100 * mid_yes - 100 * kalshi["yes_ask"]
    return 100 * (1 - mid_yes) - 100 * (1 - kalshi["yes_bid"])

def kalshi_clv_cents(coin, ticker, close_dt, call, kalshi):
    """CLV in cents: T-60s mid (favored side) minus entry ask."""
    mid_yes = _kalshi_t60_mid_yes(coin, ticker, close_dt)
    if mid_yes is None:
        return None
    return _clv_cents_from_mid(mid_yes, call, kalshi)

# ---------- Grader fetch speed (2026-12-28 repair) ----------
# Default --score used to fetch one candle per coin+window and one
# Kalshi candlestick per decided call, sequentially: at ~750 unique
# windows + ~330 CLV calls that stalled past 5 minutes and CLV never
# refreshed. Now: bulk-fetch 15m candles per coin over just the
# uncached windows' range (Coinbase first per the maintainer 2026-12-28,
# Binance fallback only, same source preference and window
# open->close values as fetch_window_candle), cache closed-window
# candles + CLV T-60s mids on disk (grader_cache.json; both
# immutable once a window closes), and fetch uncached CLV mids with
# a small worker pool. Grading logic, dedupe, splits, and the paper
# log are untouched; the cache is read/write only here. Candle cache
# keys are namespaced "coinbase-primary|..." so pre-switch Binance
# cache entries are never silently reused; a cached Binance-fallback
# candle expires after 6h so Coinbase gets retried as primary.
# Binance 418/429 trips the existing circuit breaker;
# Kalshi 418/429 stops CLV fetching for the run (uncached calls
# report no CLV this run, retry next run). Negative results (source
# answered, window/candle absent) are cached with a TTL so a
# transient gap cannot permanently ungrade a window; fetch errors
# are never cached. Freshly closed windows (<60s, or <1h for
# negatives) are used but not persisted, so partial data can't
# freeze into the cache.
GRADER_CACHE = os.path.join(HERE, "grader_cache.json")
GRADER_CLV_WORKERS = 8
_GRADER_NEG_TTL_SEC = {"candles": 6 * 3600, "clv_mid_yes": 24 * 3600}

def _load_grader_cache(cache_path):
    cache = {"candles": {}, "clv_mid_yes": {}}
    if not cache_path:
        return cache
    try:
        with open(cache_path) as f:
            d = json.load(f)
        for k in cache:
            if isinstance(d.get(k), dict):
                cache[k] = d[k]
    except Exception:
        pass  # missing/corrupt cache = cold cache, never fatal
    return cache

def _save_grader_cache(cache_path, cache):
    if not cache_path:
        return
    try:
        tmp = cache_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(cache, f)
        os.replace(tmp, cache_path)
    except Exception as e:
        print(f"  [warn] grader cache save failed: {e}", file=sys.stderr)

def _grader_cache_lookup(cache, section, key, now_ts):
    """(hit, value): positive Coinbase entries never expire
    (immutable closed window); a positive Binance-fallback candle
    expires after 6h so Coinbase is retried as primary; negative
    entries (value None) expire after the TTL."""
    entry = cache[section].get(key)
    if not isinstance(entry, dict) or "value" not in entry:
        return False, None
    if entry["value"] is not None:
        if section == "candles" \
                and entry["value"].get("src") == "binance" \
                and now_ts - float(entry.get("fetched_at") or 0) \
                >= 6 * 3600:
            return False, None
        return True, entry["value"]
    if now_ts - float(entry.get("fetched_at") or 0) \
            < _GRADER_NEG_TTL_SEC[section]:
        return True, None
    return False, None

def _grader_cache_store(cache, section, key, value, close_ts, now_ts):
    """Persist a fetched result, subject to the freshness guards in
    the section comment above."""
    age = now_ts - close_ts
    if value is not None and age < 60:
        return
    if value is None and age < 3600:
        return
    cache[section][key] = {"value": value, "fetched_at": now_ts}

def _bulk_binance_candles(coin, open_ms_list):
    """{open_ms: candle} for the requested 15m windows in as few
    Binance klines requests as the range allows (limit=1000/page).
    Raises on fetch failure; caller falls back to Coinbase."""
    wanted = set(open_ms_list)
    found = {}
    cursor, last_open = min(open_ms_list), max(open_ms_list)
    while cursor <= last_open:
        raw = http_get_json(
            f"{BINANCE}/klines?symbol={coin}USDT&interval=15m"
            f"&startTime={cursor}&endTime={last_open}&limit=1000")
        if not raw:
            break
        for k in raw:
            if k[0] in wanted:
                found[k[0]] = {"t": k[0], "o": float(k[1]),
                               "c": float(k[4]), "src": "binance"}
        cursor = raw[-1][0] + 900_000
    return found

def _bulk_coinbase_candles(coin, open_ms_list):
    """{open_ms: candle} from Coinbase Exchange, chunked to its
    300-candle-per-request cap (end is inclusive, so a chunk spans
    at most 299 windows). Raises on fetch failure."""
    wanted = set(open_ms_list)
    found = {}
    opens = sorted(open_ms_list)
    i = 0
    while i < len(opens):
        j = i
        while j + 1 < len(opens) \
                and opens[j + 1] - opens[i] <= 298 * 900_000:
            j += 1
        start = datetime.fromtimestamp(opens[i] / 1000, timezone.utc)
        end = datetime.fromtimestamp(opens[j] / 1000 + 900, timezone.utc)
        raw = http_get_json(
            f"{COINBASE}/products/{coin}-USD/candles?granularity=900"
            f"&start={start.isoformat()}&end={end.isoformat()}")
        for k in raw or []:
            if k[0] * 1000 in wanted:
                found[k[0] * 1000] = {"t": k[0] * 1000,
                                      "o": float(k[3]),
                                      "c": float(k[4]),
                                      "src": "coinbase"}
        i = j + 1
    return found

def _prefetch_window_candles(needed_keys, now, cache, cache_path):
    """{(coin, close_dt): candle|None} for every needed window,
    from the disk cache where possible and one bulk range fetch per
    coin for the rest. Same Coinbase->Binance preference as
    fetch_window_candle (the maintainer, 2026-12-28): Coinbase primary;
    Binance bulk-fills only windows Coinbase failed on or answered
    without, and those candles stay labeled src="binance". Cache
    keys are namespaced so pre-switch Binance entries never count
    as Coinbase-basis grading."""
    now_ts = now.timestamp()
    out, by_coin = {}, {}
    for coin, close_dt in needed_keys:
        by_coin.setdefault(coin, []).append(close_dt)
    n_cached = n_fetched = 0
    for coin in sorted(by_coin):
        missing = []  # (close_dt, open_ms)
        for close_dt in by_coin[coin]:
            open_ms = int(close_dt.timestamp()) * 1000 - 900_000
            hit, value = _grader_cache_lookup(
                cache, "candles",
                f"coinbase-primary|{coin}|{open_ms}", now_ts)
            if hit:
                out[(coin, close_dt)] = value
                n_cached += 1
            else:
                missing.append((close_dt, open_ms))
        if not missing:
            continue
        open_ms_list = [m for _, m in missing]
        found = None
        coinbase_answered = False
        try:
            found = _bulk_coinbase_candles(coin, open_ms_list)
            coinbase_answered = True
        except Exception as e:
            print(f"  [warn] window candles {coin} Coinbase bulk "
                  f"fetch: {e}; Binance fallback", file=sys.stderr)
            found = {}
        # Binance fallback only for windows Coinbase missed.
        gaps = [m for m in open_ms_list if m not in found]
        binance_answered = False
        if gaps and not _binance_blocked():
            try:
                found.update(_bulk_binance_candles(coin, gaps))
                binance_answered = True
            except HttpError as e:
                if e.status in (418, 429):
                    _trip_binance_breaker(f"grader HTTP {e.status}")
            except Exception:
                pass
        answered = coinbase_answered or binance_answered
        for close_dt, open_ms in missing:
            candle = found.get(open_ms)
            out[(coin, close_dt)] = candle
            n_fetched += 1
            if candle is not None or answered:
                # A source answered: cache pos/neg. (Both sources
                # erroring caches nothing, so errors retry next run.)
                _grader_cache_store(
                    cache, "candles",
                    f"coinbase-primary|{coin}|{open_ms}", candle,
                    close_dt.timestamp(), now_ts)
        _save_grader_cache(cache_path, cache)  # persist per coin
    if needed_keys:
        print(f"  [grader] window candles: {n_cached} cached, "
              f"{n_fetched} bulk-fetched", file=sys.stderr)
    return out

def _clv_values(graded, now, cache, cache_path, clv_fetch=None):
    """CLV cents per graded call with a logged ticker, in graded
    order (rows without a ticker / without a T-60s candle / failed
    fetch contribute nothing, as before). Default path serves T-60s
    mids from the disk cache and fetches the rest with a small
    worker pool, stopping on Kalshi 418/429. An injected clv_fetch
    (tests) keeps the old sequential, uncached behavior."""
    jobs = []  # (row, close_dt)
    for r, _moved_up, _win, _pnl in graded:
        k = r.get("kalshi_15m")
        if k and k.get("ticker"):
            jobs.append((r, _window_close_time(r)))
    if clv_fetch is not None:
        vals = []
        for r, close_dt in jobs:
            try:
                clv = clv_fetch(r["coin"], r["kalshi_15m"]["ticker"],
                                close_dt, r["call"], r["kalshi_15m"])
            except Exception:
                clv = None
            if clv is not None:
                vals.append(clv)
        return vals
    now_ts = now.timestamp()
    mids = [None] * len(jobs)
    todo = []
    n_cached = 0
    for idx, (r, close_dt) in enumerate(jobs):
        hit, value = _grader_cache_lookup(
            cache, "clv_mid_yes", r["kalshi_15m"]["ticker"], now_ts)
        if hit:
            mids[idx] = value
            n_cached += 1
        else:
            todo.append(idx)
    if todo:
        stop = threading.Event()
        done = [0]

        def fetch_one(idx):
            if stop.is_set():
                return idx, None, False
            r, close_dt = jobs[idx]
            try:
                return idx, _kalshi_t60_mid_yes(
                    r["coin"], r["kalshi_15m"]["ticker"], close_dt), True
            except Exception as e:
                status = getattr(e, "status", None) \
                    or getattr(e, "code", None)
                if status in (418, 429) and not stop.is_set():
                    stop.set()
                    print(f"  [warn] Kalshi CLV HTTP {status}; "
                          f"stopping CLV fetch this run "
                          f"(uncached calls retry next run)",
                          file=sys.stderr)
                return idx, None, False

        with ThreadPoolExecutor(max_workers=GRADER_CLV_WORKERS) as pool:
            futures = [pool.submit(fetch_one, idx) for idx in todo]
            for fut in as_completed(futures):
                idx, mid, answered = fut.result()
                mids[idx] = mid
                if answered:  # source answered: cache pos/neg
                    r, close_dt = jobs[idx]
                    _grader_cache_store(
                        cache, "clv_mid_yes",
                        r["kalshi_15m"]["ticker"], mid,
                        close_dt.timestamp(), now_ts)
                done[0] += 1
                if done[0] % 50 == 0:  # persist progress if killed
                    _save_grader_cache(cache_path, cache)
        _save_grader_cache(cache_path, cache)
        print(f"  [grader] CLV mids: {n_cached} cached, "
              f"{len(todo)} fetched ({GRADER_CLV_WORKERS} workers)",
              file=sys.stderr)
    vals = []
    for (r, _close_dt), mid in zip(jobs, mids):
        if mid is None:
            continue
        try:
            vals.append(_clv_cents_from_mid(mid, r["call"],
                                            r["kalshi_15m"]))
        except Exception:
            continue  # e.g. logged book missing bid/ask, as before
    return vals

def _row_completeness(row):
    """How much gradeable data a paper-log row carries. Used only to
    pick which duplicate survives grader dedupe: the most complete
    row wins, earliest scan breaks ties."""
    score = 0
    k = row.get("kalshi_15m") or {}
    score += 3 * bool(k.get("ticker"))
    score += 2 * (k.get("yes_ask") is not None)
    score += 2 * (k.get("yes_bid") is not None)
    for f in ("price", "score", "call", "reliability", "mispriced",
              "model_prob_up", "edge_cents", "social"):
        score += row.get(f) is not None
    sh = row.get("shadow") or {}
    score += sum(1 for v in sh.values() if v is not None)
    return score

def dedupe_rows(rows):
    """Grade-time dedupe by coin + Kalshi window close (the maintainer,
    2026-12-28): a window scanned twice (e.g. cron + fix-test scan
    in the same 15m window) must count once toward every stat and
    the 200-call proof. Audit fix 2026-12-28: keeps the EARLIEST
    scan per coin+window (the decision that existed at the
    scheduled minute). The previous most-complete rule let a later
    duplicate -- with minutes more of the window observed -- replace
    the original call, importing within-window lookahead into the
    proof. Paper log itself is never modified.
    Returns (kept_rows_in_log_order, removed_count)."""
    best = {}
    for idx, r in enumerate(rows):
        key = (r["coin"], _window_close_time(r))
        if key not in best:
            best[key] = (idx, idx, r)
    kept = [r for _, _, r in sorted(best.values(), key=lambda x: x[1])]
    return kept, len(rows) - len(kept)

def _pnl_cents(row, direction_up, moved_up):
    """Hypothetical P&L, 1 contract at logged ask + est. Kalshi fee,
    for a directional call. None when no Kalshi book was logged."""
    k = row.get("kalshi_15m")
    if not k or k.get("yes_ask") is None or k.get("yes_bid") is None:
        return None
    ask = k["yes_ask"] if direction_up else 1 - k["yes_bid"]
    win = moved_up == direction_up
    return (100 if win else 0) - 100 * ask - kalshi_fee_cents(ask)

BAR = ("accuracy bar: >=200 decided, hit rate significantly >50% "
       "(cluster-aware) and beating the Kalshi mid directionally "
       "(beat-the-mid z over Bonferroni bar) -- the maintainer 2026-12-29: "
       "accuracy of UP/DOWN resolution only")

def _z_vs_half(w, m):
    """Naive z of hit rate vs 50%. Coins in one window are
    correlated, so effective n is smaller -- read as an upper
    bound on significance, not proof."""
    if not m: return 0.0
    return (w/m - 0.5) / (0.5 / m**0.5)

def _acc(w, m):
    return f"{w}/{m} = {w/m*100:.1f}% (z={_z_vs_half(w,m):+.2f} vs 50%)" if m else f"{w}/{m} (none yet)"

def _print_direction_split(label, entries):
    """BUY UP vs BUY DOWN accuracy split for (direction_up, win,
    pnl) entries. Accuracy only (the maintainer, 2026-12-29)."""
    print(f"{label} direction split (decided):")
    for up, name in ((True, "BUY UP  "), (False, "BUY DOWN")):
        sel = [(w, p) for d, w, p in entries if d == up]
        m = len(sel); w = sum(int(x) for x, _ in sel)
        line = f"  {name}: {w}/{m}"
        if m:
            line += f" = {w/m*100:.1f}%"
        print(line if m else line + " (none yet)")

def score_paper(path=None, now=None, candle_fetch=None, clv_fetch=None,
                cache_path=None):
    """Grade real paper-log calls against their own Kalshi 15m window
    close (Coinbase candle open->close for that window, the maintainer
    2026-12-28; Binance fallback only, labeled; direction only, not
    Kalshi's 60s BRTI settlement -- neither source is exact).
    Sample/quarantined rows are
    excluded from every stat including the 200-call proof count;
    not-yet-closed windows are pending; missing candles are ungraded.
    candle_fetch(coin, close_dt) and clv_fetch(...) are injectable
    for tests; injecting either keeps that leg sequential/uncached.
    Default legs bulk-fetch + disk-cache (grader_cache.json,
    cache_path=False disables the disk cache)."""
    path = path or PAPER_LOG
    if not os.path.exists(path):
        print("No paper log yet."); return
    rows = [json.loads(l) for l in open(path) if l.strip()]
    now = now or datetime.now(timezone.utc)
    injected_candle_fetch = candle_fetch is not None
    candle_fetch = candle_fetch or fetch_window_candle
    if cache_path is None:
        cache_path = GRADER_CACHE
    grader_cache = _load_grader_cache(cache_path) \
        if not (injected_candle_fetch and clv_fetch is not None) else None
    real_all = [r for r in rows if not is_quarantined(r)]
    excluded = len(rows) - len(real_all)
    # Dedupe by coin+window at grade time only (log untouched):
    # duplicate scans of one window count once everywhere below.
    real, deduped = dedupe_rows(real_all)
    candle_cache = {}
    if not injected_candle_fetch:
        # Prefetch exactly the windows the loops below can ask for:
        # closed decided calls + closed shadow rows. Anything the
        # prefetch somehow missed still falls back to the old
        # per-window fetch_window_candle in the loops.
        needed = []
        seen = set()
        for r in real:
            close_dt = _window_close_time(r)
            if now < close_dt:
                continue
            if r["call"] in ("SIT OUT", "NO " + "TRADE") \
                    and not r.get("shadow"):
                continue
            key = (r["coin"], close_dt)
            if key not in seen:
                seen.add(key)
                needed.append(key)
        candle_cache = _prefetch_window_candles(
            needed, now, grader_cache, cache_path)
    graded = []          # (row, moved_up, win, pnl_cents)
    pending = ungraded = pushes = no_trade = 0
    for r in real:
        if r["call"] in ("SIT OUT", "NO " + "TRADE"):  # legacy log rows pre-rename
            no_trade += 1; continue
        close_dt = _window_close_time(r)
        if now < close_dt:
            pending += 1; continue
        key = (r["coin"], close_dt)
        if key not in candle_cache:
            try:
                candle_cache[key] = candle_fetch(r["coin"], close_dt)
            except Exception as e:
                print(f"  [warn] window candle {r['coin']} {close_dt}: {e}",
                      file=sys.stderr)
                candle_cache[key] = None
        candle = candle_cache[key]
        if not candle:
            ungraded += 1; continue
        if candle["c"] == candle["o"]:
            # Kalshi settles YES on a tie (settle >= strike); grade
            # the tie as UP instead of dropping it from n/P&L
            # (audit fix -- 11 pushes were excluded). Coinbase-candle
            # tie is only an approximation of a BRTI tie.
            pushes += 1
        moved_up = candle["c"] >= candle["o"]
        win = moved_up == (r["call"] == "BUY UP")
        pnl = _pnl_cents(r, r["call"] == "BUY UP", moved_up)
        graded.append((r, moved_up, win, pnl))
    wins = sum(int(w) for _, _, w, _ in graded)
    n = len(graded)
    pnl_rows = [p for _, _, _, p in graded if p is not None]
    print(f"Paper log: {len(rows)} rows, {excluded} sample/quarantined "
          f"excluded, {deduped} duplicate coin+window row(s) deduped "
          f"(grade-time only, log untouched), {len(real)} real "
          f"({no_trade} SIT OUT).")
    windows_per_coin = {}
    for r in real:
        windows_per_coin[r["coin"]] = windows_per_coin.get(r["coin"], 0) + 1
    print("Unique windows logged per coin (deduped, toward 200): "
          + ", ".join(f"{c} {windows_per_coin[c]}/200"
                      for c in sorted(windows_per_coin)))
    # ACCURACY FIRST (the maintainer, 2026-12-29): "don't worry about the
    # fee, all we care about is being accurate if the market is
    # going to resolve up or down." Hit rate / Brier / calibration
    # lead; fee/P&L demoted to a secondary line, kept for honesty.
    print("=" * 72)
    print("ACCURACY -- did we call UP vs DOWN right? (the maintainer 2026-12-29)")
    print(f"CORE ACCURACY: {_acc(wins, n)} decided calls graded vs "
          f"window close | pending {pending}, ungraded (no candle) "
          f"{ungraded}, pushes {pushes}")
    _print_direction_split(
        "Core call",
        [(r["call"] == "BUY UP", win, pnl) for r, _, win, pnl in graded])
    # Core probability quality: Brier vs coin flip and vs Kalshi
    # mid, plus calibration buckets (predicted P(up) vs actual).
    _cb = [(r["model_prob_up"], 1.0 if mu else 0.0,
            (r["kalshi_15m"]["yes_bid"] + r["kalshi_15m"]["yes_ask"]) / 2
            if r.get("kalshi_15m") and r["kalshi_15m"].get("yes_bid") is not None
            and r["kalshi_15m"].get("yes_ask") is not None else None)
           for r, mu, _, _ in graded if r.get("model_prob_up") is not None]
    if _cb:
        _brier = sum((p - y) ** 2 for p, y, _ in _cb) / len(_cb)
        _mids = [(m, y) for _, y, m in _cb if m is not None]
        _mid_txt = (f" vs Kalshi mid Brier "
                    f"{sum((m-y)**2 for m, y in _mids)/len(_mids):.4f} "
                    f"(n={len(_mids)})" if _mids else "")
        print(f"Core Brier { _brier:.4f} (n={len(_cb)}; 0.250 = coin flip, "
              f"lower better){_mid_txt}")
        _buckets = [(0, .40), (.40, .45), (.45, .50), (.50, .55),
                    (.55, .60), (.60, 1.01)]
        _cal = []
        for lo, hi in _buckets:
            sel = [(p, y) for p, y, _ in _cb if lo <= p < hi]
            if sel:
                _cal.append(f"P(up) {lo:.2f}-{hi:.2f}: predicted "
                            f"{sum(p for p, _ in sel)/len(sel)*100:.0f}% vs "
                            f"actual UP {sum(y for _, y in sel)/len(sel)*100:.0f}% "
                            f"(n={len(sel)})")
        print("Core calibration: " + " | ".join(_cal))
    print(f"Accuracy proof progress: {n}/200 decided calls"
          + (f", {wins/n*100:.1f}% ({BAR})" if n else ""))
    print("=" * 72)
    # Calibration validation: accuracy by reliability tier + mispriced
    # flag. Rows logged before those fields existed are skipped here.
    tiers = {"0-2": [0, 0], "3-4": [0, 0], "5-6": [0, 0], "7+": [0, 0]}
    flags = {"model_disagrees": [0, 0, 0.0], "market_agrees": [0, 0, 0.0]}
    early_flags = {"early_disagree": [0, 0, 0.0], "mid_disagree": [0, 0, 0.0]}
    legacy = 0
    for r, _, win, pnl in graded:
        if "reliability" not in r:
            legacy += 1; continue
        rel = r["reliability"]
        tier = "0-2" if rel <= 2 else "3-4" if rel <= 4 else "5-6" if rel <= 6 else "7+"
        tiers[tier][1] += 1; tiers[tier][0] += int(win)
        if r.get("mispriced") is not None and pnl is not None:
            f = flags["model_disagrees" if r["mispriced"] else "market_agrees"]
            f[1] += 1; f[0] += int(win); f[2] += pnl
            if r["mispriced"] and "early_window" in r:
                ef = early_flags["early_disagree" if r["early_window"]
                                 else "mid_disagree"]
                ef[1] += 1; ef[0] += int(win); ef[2] += pnl
    print("Accuracy by reliability tier (decided calls):")
    for t, (w, m) in tiers.items():
        print(f"  reliability {t}: {w}/{m}" + (f" = {w/m*100:.1f}%" if m else " (none yet)"))
    if legacy:
        print(f"  ({legacy} decided call(s) predate reliability/disagreement "
              f"fields; excluded from tier/flag splits only)")
    print("MODEL!=MARKET disagreement flag vs market-agrees accuracy:")
    for name, (w, m, pnl) in flags.items():
        print(f"  {name}: {w}/{m}" + (f" = {w/m*100:.1f}%"
                                      if m else " (none yet)"))
    print("Early-window (<2m) vs mid-window MODEL!=MARKET flags:")
    for name, (w, m, pnl) in early_flags.items():
        print(f"  {name}: {w}/{m}" + (f" = {w/m*100:.1f}%"
                                      if m else " (none yet)"))
    # Shadow-signal grading (experimental; DESIGN.md registry): each
    # directional shadow signal with |value|>=0.3 graded on window
    # direction; settlement model graded on Brier score vs realized
    # window up/down (approx — true settlement is 60s BRTI avg vs strike).
    # Shadow fields ride on all real rows incl. SIT OUT, so grade those
    # rows too when their window has closed.
    sh_stats, brier, brier_n = {}, 0.0, 0
    # BUY UP/DOWN splits for shadow voices, same selective criteria
    # as their headline stats below; P&L at logged ask + est. fee.
    voice_entries = {"fade (meanrev_fade |v|>=0.3)": [],
                     "trade_model_5w selective": [],
                     "allaboutai selective": [],
                     "ai_enhanced selective": [],
                     "shift_watch flagged": [],
                     "chartscanai alert |score|>=55": [],
                     "chartscanai shift-only": [],
                     "ai_enhanced sign-agree": [],
                     "ai_enhanced sign-flip": [],
                     "regime_fade_v2 gated": [],
                     "sign_gate flagged": [],
                     "shrink_to_mid edge>=3c": [],
                     "cryptobert direction": [],
                     "lgbm_5w selective": [],
                     "ridge+lgbm blend selective": [],
                     "chartscanai strong |score|>=65": [],
                     "chartscanai strategy plan (entered)": [],
                     "chart_intelligence |v|>=0.3": []}
    ci_rows = []  # deduped chart_intelligence rows for pattern monitor
    tm_brier = tm_brier_n = 0.0; tm_sel = [0, 0]; tm_enter = [0, 0]
    # AI second voice + LightGBM: deduped one row per coin-window
    # (multiple scans/window must not inflate n toward the 200 bar).
    ai_seen = set(); ai_brier = ai_brier_n = 0.0
    ai_dir = [0, 0]; kw_dir = [0, 0]; ai_agree = [0, 0]; ai_dis = [0, 0]
    lg_brier = lg_brier_n = 0.0; lg_sel = [0, 0]; bl_sel = [0, 0]
    aa_brier = aa_mkt_brier = aa_n = aa_mkt_n = 0.0; aa_sel = [0, 0]
    enh_mkt_brier = enh_mkt_n = 0.0
    enh_brier = enh_n = 0.0; enh_sel = [0, 0]; enh_agree = [0, 0]; enh_dis = [0, 0]
    shrink_brier = shrink_n = 0.0
    brier_har = brier_shrink = brier_mkt = 0.0
    brier_har_n = brier_shrink_n = brier_mkt_n = 0
    outcome = {(r["coin"], _window_close_time(r)): moved_up
               for r, moved_up, _, _ in graded}
    for r in real:
        sh = r.get("shadow")
        if not sh: continue
        close_dt = _window_close_time(r)
        if now < close_dt: continue
        key = (r["coin"], close_dt)
        if key not in outcome:
            if key not in candle_cache:
                try:
                    candle_cache[key] = candle_fetch(r["coin"], close_dt)
                except Exception:
                    candle_cache[key] = None
            candle = candle_cache[key]
            if not candle: continue
            outcome[key] = candle["c"] >= candle["o"]  # tie settles YES
        moved_up = outcome[key]
        for name, v in sh.items():
            if "." in name or v is None or abs(v) < 0.3: continue
            if name in ("vol_regime", "session"): continue
            st = sh_stats.setdefault(name, [0, 0])
            st[1] += 1; st[0] += int(moved_up == (v > 0))
            if name == "meanrev_fade":
                voice_entries["fade (meanrev_fade |v|>=0.3)"].append(
                    (v > 0, moved_up == (v > 0),
                     _pnl_cents(r, v > 0, moved_up)))
            if name == "shift_watch" and v >= 0.6:
                voice_entries["shift_watch flagged"].append(
                    (True, moved_up, _pnl_cents(r, True, moved_up)))
        y = 1.0 if moved_up else 0.0
        p = sh.get("settlement_prob.p_settle_up")
        if p is not None:
            brier += (p - y) ** 2; brier_n += 1
        p = sh.get("settlement_prob_har.p_settle_up")
        if p is not None:
            brier_har += (p - y) ** 2; brier_har_n += 1
        p = sh.get("calibration_shrink.p_cal")
        if p is not None:
            brier_shrink += (p - y) ** 2; brier_shrink_n += 1
        p = sh.get("calibration_shrink.kalshi_mid")
        if p is not None:
            brier_mkt += (p - y) ** 2; brier_mkt_n += 1
        # Trade model (past-5): Brier on direction prob, selective
        # accuracy |p-.5|>=.05 (backtest 56.0%), ENTER NOW hit rate.
        p = sh.get("trade_model_5w.p_up")
        if p is not None:
            tm_brier += (p - y) ** 2; tm_brier_n += 1
            if abs(p - 0.5) >= 0.05:
                tm_sel[1] += 1; tm_sel[0] += int((p > 0.5) == moved_up)
                voice_entries["trade_model_5w selective"].append(
                    (p > 0.5, (p > 0.5) == moved_up,
                     _pnl_cents(r, p > 0.5, moved_up)))
            if sh.get("trade_model_5w.entry_action") == "ENTER NOW":
                # Grade the side actually entered (p_settle side),
                # not p_up sign -- they differ when price is already
                # far from strike (audit fix).
                side = sh.get("trade_model_5w.edge_side")
                if side in ("YES", "NO"):
                    enter_up = side == "YES"
                elif sh.get("trade_model_5w.p_settle_up") is not None:
                    # Historical rows: edge_side wasn't whitelisted
                    # into the log (audit fix); side was p_settle>=.5.
                    enter_up = sh["trade_model_5w.p_settle_up"] >= 0.5
                else:
                    enter_up = p > 0.5
                tm_enter[1] += 1
                tm_enter[0] += int(enter_up == moved_up)
        if key not in ai_seen and (sh.get("ai_sentiment.p_up") is not None
                                   or sh.get("lgbm_5w.p_up") is not None
                                   or sh.get("allaboutai_correction.p_up") is not None
                                   or sh.get("lgbm_5w.blend_p_up") is not None
                                   or sh.get("ai_enhanced.p_up") is not None
                                   or sh.get("chartscanai") is not None
                                   or sh.get("chart_intelligence") is not None
                                   or sh.get("shrink_to_mid.p_up") is not None
                                   or sh.get("regime_fade_v2") is not None):
            ai_seen.add(key)
            pa = sh.get("ai_sentiment.p_up")
            if pa is not None:
                ai_brier += (pa - y) ** 2; ai_brier_n += 1
                if abs(pa - 0.5) >= 0.03:
                    ai_dir[1] += 1
                    ai_dir[0] += int((pa > 0.5) == moved_up)
                    voice_entries["cryptobert direction"].append(
                        (pa > 0.5, (pa > 0.5) == moved_up,
                         _pnl_cents(r, pa > 0.5, moved_up)))
                    soc = r.get("social")
                    if soc is not None and abs(soc) > 0.05:
                        kw_dir[1] += 1
                        kw_dir[0] += int((soc > 0) == moved_up)
                    ag = sh.get("ai_sentiment.agree_call")
                    if ag is True:
                        ai_agree[1] += 1
                        ai_agree[0] += int((pa > 0.5) == moved_up)
                    elif ag is False:
                        ai_dis[1] += 1
                        ai_dis[0] += int((pa > 0.5) == moved_up)
            pl = sh.get("lgbm_5w.p_up")
            if pl is not None:
                lg_brier += (pl - y) ** 2; lg_brier_n += 1
                if abs(pl - 0.5) >= 0.05:
                    lg_sel[1] += 1
                    lg_sel[0] += int((pl > 0.5) == moved_up)
                    voice_entries["lgbm_5w selective"].append(
                        (pl > 0.5, (pl > 0.5) == moved_up,
                         _pnl_cents(r, pl > 0.5, moved_up)))
            paa = sh.get("allaboutai_correction.p_up")
            if paa is not None:
                aa_brier += (paa - y) ** 2; aa_n += 1
                pmid = sh.get("allaboutai_correction.market_mid")
                if pmid is not None:
                    aa_mkt_brier += (pmid - y) ** 2; aa_mkt_n += 1
                caa = sh.get("allaboutai_correction.correction_cents")
                if caa is not None and abs(caa) >= 2:
                    aa_sel[1] += 1
                    aa_sel[0] += int((caa > 0) == moved_up)
                    voice_entries["allaboutai selective"].append(
                        (caa > 0, (caa > 0) == moved_up,
                         _pnl_cents(r, caa > 0, moved_up)))
            pen = sh.get("ai_enhanced.p_up")
            if pen is not None:
                enh_brier += (pen - y) ** 2; enh_n += 1
                pmid = sh.get("ai_enhanced.market_mid") or sh.get(
                    "allaboutai_correction.market_mid")
                if pmid is not None:
                    enh_mkt_brier += (pmid - y) ** 2; enh_mkt_n += 1
                cen = sh.get("ai_enhanced.correction_cents")
                if cen is not None and abs(cen) >= 2:
                    enh_sel[1] += 1
                    enh_sel[0] += int((cen > 0) == moved_up)
                    voice_entries["ai_enhanced selective"].append(
                        (cen > 0, (cen > 0) == moved_up,
                         _pnl_cents(r, cen > 0, moved_up)))
                    agc = sh.get("ai_enhanced.agree_core")
                    if agc is True:
                        enh_agree[1] += 1
                        enh_agree[0] += int((cen > 0) == moved_up)
                    elif agc is False:
                        enh_dis[1] += 1
                        enh_dis[0] += int((cen > 0) == moved_up)
            _ci = sh.get("chart_intelligence")
            if _ci is not None:
                ci_rows.append({"shadow": sh, "moved_up": moved_up})
                if abs(_ci) >= 0.3:
                    voice_entries["chart_intelligence |v|>=0.3"].append(
                        (_ci > 0, (_ci > 0) == moved_up,
                         _pnl_cents(r, _ci > 0, moved_up)))
            _cs = sh.get("chartscanai")
            if _cs is not None and abs(_cs) >= 0.55:
                voice_entries["chartscanai alert |score|>=55"].append(
                    (_cs > 0, (_cs > 0) == moved_up,
                     _pnl_cents(r, _cs > 0, moved_up)))
                if abs(_cs) >= 0.65:
                    voice_entries["chartscanai strong |score|>=65"].append(
                        (_cs > 0, (_cs > 0) == moved_up,
                         _pnl_cents(r, _cs > 0, moved_up)))
                if sh.get("chartscanai.tier") == "shift":
                    voice_entries["chartscanai shift-only"].append(
                        (_cs > 0, (_cs > 0) == moved_up,
                         _pnl_cents(r, _cs > 0, moved_up)))
                if sh.get("chartscanai.plan_state") == "ENTERED":
                    voice_entries[
                        "chartscanai strategy plan (entered)"].append(
                        (_cs > 0, (_cs > 0) == moved_up,
                         _pnl_cents(r, _cs > 0, moved_up)))
            # Reddit-refinement splits (2026-12-29): sign-agree vs
            # sign-flip on AI-enhanced selective, retroactive from
            # logged kalshi book; shrink Brier; new gated voices.
            cen2 = sh.get("ai_enhanced.correction_cents")
            kk = r.get("kalshi_15m") or {}
            if cen2 is not None and abs(cen2) >= 2 and kk.get("yes_ask") is not None and kk.get("yes_bid") is not None:
                _up = cen2 > 0
                _fav_up = (kk["yes_ask"] + kk["yes_bid"]) / 2 >= 0.5
                _key = ("ai_enhanced sign-agree" if _up == _fav_up
                        else "ai_enhanced sign-flip")
                voice_entries[_key].append(
                    (_up, _up == moved_up, _pnl_cents(r, _up, moved_up)))
            psh = sh.get("shrink_to_mid.p_up")
            if psh is not None:
                shrink_brier += (psh - y) ** 2; shrink_n += 1
                if (sh.get("shrink_to_mid.edge_cents") or 0) >= 3:
                    _up = psh >= 0.5
                    voice_entries["shrink_to_mid edge>=3c"].append(
                        (_up, _up == moved_up, _pnl_cents(r, _up, moved_up)))
            _rf = sh.get("regime_fade_v2")
            if _rf is not None and sh.get("regime_fade_v2.flagged"):
                voice_entries["regime_fade_v2 gated"].append(
                    (_rf > 0, (_rf > 0) == moved_up,
                     _pnl_cents(r, _rf > 0, moved_up)))
            _sg = sh.get("sign_gate")
            if _sg is not None and sh.get("sign_gate.flagged"):
                voice_entries["sign_gate flagged"].append(
                    (_sg > 0, (_sg > 0) == moved_up,
                     _pnl_cents(r, _sg > 0, moved_up)))
            pb = sh.get("lgbm_5w.blend_p_up")
            if pb is not None and abs(pb - 0.5) >= 0.05:
                bl_sel[1] += 1
                bl_sel[0] += int((pb > 0.5) == moved_up)
                voice_entries["ridge+lgbm blend selective"].append(
                    (pb > 0.5, (pb > 0.5) == moved_up,
                     _pnl_cents(r, pb > 0.5, moved_up)))
    print("Shadow signals (experimental, |value|>=0.3, window direction; "
          "promotion " + BAR + "):")
    if sh_stats:
        for name, (w, m) in sorted(sh_stats.items()):
            print(f"  {name}: {w}/{m}" + (f" = {w/m*100:.1f}%" if m else ""))
    else:
        print("  (no matured shadow rows yet)")
    if brier_n:
        print(f"  settlement_prob Brier {brier/brier_n:.3f} (n={brier_n}; "
              f"0.250 = coin flip, lower better)")
    if brier_har_n:
        print(f"  settlement_prob_har Brier {brier_har/brier_har_n:.3f} "
              f"(n={brier_har_n})")
    if brier_shrink_n:
        print(f"  calibration_shrink Brier {brier_shrink/brier_shrink_n:.3f} "
              f"(n={brier_shrink_n}) vs Kalshi mid Brier "
              f"{brier_mkt/brier_mkt_n:.3f} (n={brier_mkt_n}) — shrink must "
              f"beat the market, not 50%")
    if tm_brier_n:
        print(f"  trade_model_5w Brier {tm_brier/tm_brier_n:.4f} "
              f"(n={int(tm_brier_n)}; 0.250 = coin flip, backtest OOS 0.2492)")
        if tm_sel[1]:
            print(f"  trade_model_5w selective |p-.5|>=.05: "
                  f"{tm_sel[0]}/{tm_sel[1]} = {tm_sel[0]/tm_sel[1]*100:.1f}% "
                  f"(backtest 56.0%; {BAR})")
        if tm_enter[1]:
            print(f"  trade_model_5w ENTER NOW rows entered-side win: "
                  f"{tm_enter[0]}/{tm_enter[1]} = {tm_enter[0]/tm_enter[1]*100:.1f}%")
    if ai_brier_n:
        print(f"  ai_sentiment (CryptoBERT 2nd voice, deduped windows) "
              f"Brier {ai_brier/ai_brier_n:.4f} (n={int(ai_brier_n)})")
        if ai_dir[1]:
            print(f"  ai_sentiment direction |p-.5|>=.03: {ai_dir[0]}/{ai_dir[1]}"
                  f" = {ai_dir[0]/ai_dir[1]*100:.1f}% vs keyword social "
                  f"same windows: {kw_dir[0]}/{kw_dir[1]}"
                  + (f" = {kw_dir[0]/kw_dir[1]*100:.1f}%" if kw_dir[1] else "")
                  + f" (head-to-head promotion evidence; {BAR})")
        if ai_agree[1] or ai_dis[1]:
            print(f"  ai agrees-with-call windows: {ai_agree[0]}/{ai_agree[1]}"
                  f" AI-direction right; disagrees: {ai_dis[0]}/{ai_dis[1]}"
                  f" (complement check: agreement should lift, "
                  f"disagreement should warn)")
    if lg_brier_n:
        print(f"  lgbm_5w Brier {lg_brier/lg_brier_n:.4f} "
              f"(n={int(lg_brier_n)} deduped; backtest OOS 0.24915)")
        if lg_sel[1]:
            print(f"  lgbm_5w selective |p-.5|>=.05: {lg_sel[0]}/{lg_sel[1]}"
                  f" = {lg_sel[0]/lg_sel[1]*100:.1f}% (backtest 56.1%); "
                  f"ridge+lgbm blend selective: {bl_sel[0]}/{bl_sel[1]}"
                  + (f" = {bl_sel[0]/bl_sel[1]*100:.1f}%" if bl_sel[1] else ""))
    if aa_n:
        print(f"  allaboutai_correction Brier {aa_brier/aa_n:.4f} (n={int(aa_n)} "
              f"deduped) vs Kalshi mid Brier "
              f"{aa_mkt_brier/aa_mkt_n:.4f} (n={int(aa_mkt_n)}) "
              f"— must beat the market, not 50%")
        if aa_sel[1]:
            print(f"  allaboutai selective |correction|>=2c direction: "
                  f"{aa_sel[0]}/{aa_sel[1]} = {aa_sel[0]/aa_sel[1]*100:.1f}% "
                  f"({BAR})")
    if enh_n:
        print(f"  ai_enhanced (educated blend) Brier {enh_brier/enh_n:.4f} "
              f"(n={int(enh_n)} deduped) vs mid "
              f"{enh_mkt_brier/enh_mkt_n:.4f} (n={int(enh_mkt_n)})"
              if enh_mkt_n else
              f"  ai_enhanced Brier {enh_brier/enh_n:.4f} (n={int(enh_n)})")
        if enh_sel[1]:
            print(f"  ai_enhanced selective |correction|>=2c: "
                  f"{enh_sel[0]}/{enh_sel[1]} = {enh_sel[0]/enh_sel[1]*100:.1f}%; "
                  f"agrees-core {enh_agree[0]}/{enh_agree[1]}, "
                  f"disagrees-core {enh_dis[0]}/{enh_dis[1]} "
                  f"(the maintainer educated-guess test; {BAR})")
    if shrink_n:
        print(f"  shrink_to_mid (w=0.5) Brier {shrink_brier/shrink_n:.4f} "
              f"(n={int(shrink_n)} deduped; compare ai_enhanced + mid "
              f"Brier above — shrink must beat both)")
    # ACCURACY TABLE (the maintainer 2026-12-29): every voice, hit rate
    # first with n and UP/DOWN split. z is naive (correlated coins
    # in a window shrink effective n); beat-the-mid below is the
    # cluster-aware test vs the market's own direction.
    print("ACCURACY TABLE -- all voices (hit rate, n, UP/DOWN split):")
    def _table_row(label, entries):
        m = len(entries); w = sum(int(x) for _, x, _ in entries)
        up = [(x) for d, x, _ in entries if d]
        dn = [(x) for d, x, _ in entries if not d]
        def _s(sel):
            return f"{sum(int(x) for x in sel)}/{len(sel)}" + \
                (f"={sum(int(x) for x in sel)/len(sel)*100:.1f}%" if sel else "")
        print(f"  {label:<38} {_acc(w, m):<34} UP {_s(up):<14} DOWN {_s(dn)}")
    _table_row("core call",
               [(r["call"] == "BUY UP", win, pnl) for r, _, win, pnl in graded])
    for _label in ("ai_enhanced selective", "allaboutai selective",
                   "trade_model_5w selective", "lgbm_5w selective",
                   "ridge+lgbm blend selective", "cryptobert direction",
                   "fade (meanrev_fade |v|>=0.3)",
                   "chartscanai alert |score|>=55",
                   "chartscanai strong |score|>=65",
                   "chartscanai shift-only",
                   "chartscanai strategy plan (entered)",
                   "shift_watch flagged",
                   "ai_enhanced sign-agree", "ai_enhanced sign-flip",
                   "regime_fade_v2 gated", "sign_gate flagged",
                   "shrink_to_mid edge>=3c",
                   "chart_intelligence |v|>=0.3"):
        if voice_entries.get(_label):
            _table_row(_label, voice_entries[_label])
    for label, entries in voice_entries.items():
        if entries:
            _print_direction_split(f"  {label}", entries)
    # Chart Intelligence pattern monitor: hit rate by pattern/state
    # (shadow, zero weight; developing graded separately from
    # confirmed so anticipation is never confused with confirmation).
    _ci_mon = chart_intelligence.pattern_monitor(ci_rows)
    if _ci_mon:
        print("Chart Intelligence by pattern/state (shadow, deduped windows):")
        for _row in _ci_mon:
            print(f"  {_row['pattern']} [{_row['state']}]: "
                  f"{_row['wins']}/{_row['n']}"
                  + (f" = {_row['hit_pct']}%" if _row['hit_pct'] is not None else ""))
    # Beat-the-mid null test (2026-12-28, process lesson from
    # successful prediction ops): does each voice add information
    # beyond the Kalshi mid itself? Cluster-robust by window,
    # Bonferroni bar across voices. Measurement only.
    try:
        from beat_the_mid import print_beat_the_mid
        _btm_rows = [(r, outcome[(r["coin"], _window_close_time(r))])
                     for r in real
                     if (r["coin"], _window_close_time(r)) in outcome]
        print_beat_the_mid(_btm_rows, _window_close_time)
    except Exception as e:
        print(f"  [warn] beat-the-mid test skipped: {e}")
    _srcs = [c.get("src") for c in candle_cache.values() if c]
    _n_cb = _srcs.count("coinbase"); _n_bn = _srcs.count("binance")
    print(f"Note: direction vs Coinbase window open->close "
          f"({_n_cb} Coinbase candles"
          + (f", {_n_bn} Binance-fallback" if _n_bn else "")
          + "), not Kalshi settlement (60s BRTI avg vs strike; "
          "neither source exact). "
          "Sample/quarantined rows "
          "never count. Reliability is full 0-10 (6/10 cap removed "
          "2026-12-29); it is not a proven win rate — accuracy is "
          "tracked separately above.")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    _default_feed = os.path.join(HERE, "social_feed.json")
    if not os.path.exists(_default_feed):
        _default_feed = os.path.join(HERE, "sample_social_feed.json")
    ap.add_argument("--social", default=_default_feed)
    ap.add_argument("--no-baseline", action="store_true",
                    help="don't update mention-velocity baseline (use for sample feeds)")
    ap.add_argument("--no-log", action="store_true")
    ap.add_argument("--no-ai", action="store_true",
                    help="skip CryptoBERT AI second voice (keyword system only)")
    ap.add_argument("--no-buzz", action="store_true",
                    help="skip engine-direct buzz sources (Stocktwits/biz/HN)")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--compact", action="store_true",
                    help="signal cards + MISPRICED section only (quick read / app preview)")
    args = ap.parse_args()
    if is_sample_source(args.social) and not args.score:
        # Fabricated test data must never enter the paper log/baseline
        # as real (2026-12-26 grader fix; see DESIGN.md).
        if not args.no_log or not args.no_baseline:
            print(f"[guard] sample feed {args.social}: forcing "
                  f"--no-log --no-baseline", file=sys.stderr)
        args.no_log = True
        args.no_baseline = True
        args.no_ai = True
    if args.score:
        score_paper()
    else:
        results = scan(args.social, update_baseline=not args.no_baseline,
                       use_buzz=not args.no_buzz, use_ai=not args.no_ai)
        print_results(results, compact=args.compact)
        if not args.no_log: log_paper(results)
