#!/usr/bin/env python3
"""
Backtest — chart-indicator signals for NEXT-candle direction (15m and 1h).

Read-only research. No trades, no keys, $0. Data: Binance public klines from
https://data-api.binance.vision/api/v3/klines (free, no key), cached as JSON
under kline_cache/ so reruns are offline.

Methodology (see BACKTEST.md for the write-up):
  * Every signal is a directional call (+1 up / -1 down / 0 no-call) made at
    the close of candle t, graded on sign(close[t+1] - close[t]).
    Each horizon is evaluated on its own candle grid (15m signals on 15m
    candles, 1h signals on 1h candles), so outcomes do not overlap in time
    within a coin. Ties (next close == current close) are excluded.
  * All thresholds are fixed a priori (textbook zones: RSI 55/45, 70/30;
    taker-buy 0.55/0.45; Bollinger %B 0.8/0.2 and beyond-band; CCI +/-100;
    ADX > 25; vol z > 1; composite |s| >= 0.10/0.22/0.35). Nothing is tuned
    on the test set.
  * Walk-forward split per coin/horizon: first 70% of evaluable candles =
    train, last 30% = test. Headline claims use TEST only. The only
    data-driven choices — which base signal is "best" (for the ATR/ADX
    filter variants) and which 5 signals form the majority vote — are made
    on TRAIN pooled accuracy, then applied unchanged to test.
  * Full-period numbers are printed for context and labelled as such;
    they are NOT out-of-sample.
  * ~43 signals x 8 coins x 2 horizons = hundreds of comparisons. Some
    will look good by chance. Pooled, pre-registered signals are the only
    ones worth believing, and even those have correlated errors across
    coins (market-wide moves), so pooled CIs are optimistic.

The engine composite replicates signal_engine.fundamentals_score exactly
(same sub-score formulas and weights: trend .30, MACD .20, RSI .15,
VWAP .15, return x vol-z .10, taker flow .10; same 96-candle window for
15m / 48 for 1h, indicators re-seeded inside each window exactly as the
live engine does — a continuous-series shortcut differed by up to 0.058
in composite score at 1h, so it is not used for the composite; candidate
indicator signals use standard continuous-series definitions).
check_equivalence() verifies the fast exact-window implementation against
a literal transcription of the engine code on sampled windows.

Note: composite here is the fundamentals SUB-score for one timeframe.
The live engine's total also blends the other timeframe, social and
derivatives, so |s| >= 0.22 on the sub-score is not the same event as
the engine's BUY UP/DOWN threshold on the total.

Usage:
  python3 backtest.py                 # fetch if needed, else use cache; print tables
  python3 backtest.py --offline       # cache only, never touch network
  python3 backtest.py --refresh       # re-fetch / extend cache first
  python3 backtest.py --days 90 --json /tmp/results.json
"""
import argparse, json, math, os, statistics, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone

COINS = ["BTC", "ETH", "SOL", "HYPE", "XRP", "NEAR", "BNB", "ZEC"]
INTERVALS = {"15m": 15 * 60 * 1000, "1h": 60 * 60 * 1000}
# Engine VWAP/vol-z window per timeframe (signal_engine slices [-96:] / [-48:])
WINDOW = {"15m": 96, "1h": 48}
BINANCE = "https://data-api.binance.vision/api/v3/klines"
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, "kline_cache")

# --------------------------------------------------------------------------
# Data fetch + cache
# --------------------------------------------------------------------------
def cache_path(coin, interval):
    return os.path.join(CACHE_DIR, f"{coin}_{interval}.json")

def load_cache(coin, interval):
    p = cache_path(coin, interval)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)

def save_cache(coin, interval, candles):
    os.makedirs(CACHE_DIR, exist_ok=True)
    payload = {
        "coin": coin, "interval": interval, "symbol": f"{coin}USDT",
        "source": BINANCE,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "fields": ["open_time_ms", "open", "high", "low", "close",
                   "volume_base", "quote_volume", "taker_buy_quote_volume"],
        "candles": candles,
    }
    with open(cache_path(coin, interval), "w") as f:
        json.dump(payload, f)
    return payload

def fetch_range(coin, interval, start_ms, end_ms):
    """Paginate klines [start_ms, end_ms). Polite: 0.25s between requests,
    backoff on 429/5xx. Returns list of [t,o,h,l,c,v,qv,taker_buy_qv]."""
    step = INTERVALS[interval]
    out, cursor, reqs = [], start_ms, 0
    while cursor < end_ms:
        url = (f"{BINANCE}?symbol={coin}USDT&interval={interval}"
               f"&startTime={cursor}&endTime={end_ms - 1}&limit=1000")
        raw = None
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "crypto-signal-algo-backtest/1.0"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    raw = json.loads(r.read().decode())
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 418) or e.code >= 500:
                    wait = float(e.headers.get("Retry-After", 2 ** attempt * 2))
                    print(f"  [rate] {coin} {interval} HTTP {e.code}, sleeping {wait:.0f}s",
                          file=sys.stderr)
                    time.sleep(wait)
                else:
                    raise
        if raw is None:
            raise RuntimeError(f"fetch failed after retries: {coin} {interval} @{cursor}")
        reqs += 1
        if not raw:
            break
        for k in raw:
            out.append([int(k[0]), float(k[1]), float(k[2]), float(k[3]),
                        float(k[4]), float(k[5]), float(k[7]), float(k[10])])
        cursor = int(raw[-1][0]) + step
        time.sleep(0.25)
    print(f"  fetched {coin} {interval}: {len(out)} candles in {reqs} requests",
          file=sys.stderr)
    return out

def get_candles(coin, interval, days, offline=False, refresh=False):
    step = INTERVALS[interval]
    now_ms = int(time.time() * 1000)
    end_ms = (now_ms // step) * step          # open time of current (unclosed) candle
    start_ms = end_ms - days * 24 * 3600 * 1000
    cached = load_cache(coin, interval)
    have = cached["candles"] if cached else []
    covers = (have and have[0][0] <= start_ms + step
              and have[-1][0] >= end_ms - 2 * step)
    if have and (offline or (covers and not refresh)):
        candles = [c for c in have if start_ms - step <= c[0] < end_ms] or have
        return candles, "cache"
    if offline:
        raise RuntimeError(f"no cache for {coin} {interval} and --offline set")
    fresh = fetch_range(coin, interval, start_ms, end_ms)
    merged = {c[0]: c for c in have}
    merged.update({c[0]: c for c in fresh})
    candles = [merged[t] for t in sorted(merged)]
    save_cache(coin, interval, candles)
    return [c for c in candles if start_ms - step <= c[0] < end_ms], "fetched"

# --------------------------------------------------------------------------
# Indicators (continuous series; None where undefined)
# --------------------------------------------------------------------------
def ema_series(values, period):
    k = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out

def rsi_series(closes, period=14):
    """Wilder RSI, same recurrence as signal_engine.rsi."""
    n = len(closes)
    out = [None] * n
    if n <= period:
        return out
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, n)]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, n)]
    ag = sum(gains[:period]) / period
    al = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        ag = (ag * (period - 1) + gains[i]) / period
        al = (al * (period - 1) + losses[i]) / period
        out[i + 1] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out

def sma_series(values, period):
    out = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= period:
            s -= values[i - period]
        if i >= period - 1:
            out[i] = s / period
    return out

def rolling_sum(values, period):
    out = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= period:
            s -= values[i - period]
        if i >= period - 1:
            out[i] = s
    return out

def atr_adx_series(h, l, c, period=14):
    """Wilder ATR and ADX."""
    n = len(c)
    atr, adx = [None] * n, [None] * n
    if n <= 2 * period:
        return atr, adx
    tr = [0.0] * n; pdm = [0.0] * n; mdm = [0.0] * n
    for i in range(1, n):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm[i] = up if (up > dn and up > 0) else 0.0
        mdm[i] = dn if (dn > up and dn > 0) else 0.0
    # Wilder smoothing seeded with sum of first `period` values (i=1..period)
    s_tr = sum(tr[1:period + 1]); s_p = sum(pdm[1:period + 1]); s_m = sum(mdm[1:period + 1])
    dx = [None] * n
    for i in range(period + 1, n):
        s_tr = s_tr - s_tr / period + tr[i]
        s_p = s_p - s_p / period + pdm[i]
        s_m = s_m - s_m / period + mdm[i]
        atr[i] = s_tr / period
        if s_tr > 0:
            pdi, mdi = 100 * s_p / s_tr, 100 * s_m / s_tr
            dx[i] = 100 * abs(pdi - mdi) / (pdi + mdi) if (pdi + mdi) > 0 else 0.0
    first = [d for d in dx if d is not None][:period]
    if len(first) == period:
        start = dx.index(first[-1])
        val = sum(first) / period
        adx[start] = val
        for i in range(start + 1, n):
            if dx[i] is not None:
                val = (val * (period - 1) + dx[i]) / period
                adx[i] = val
    return atr, adx

def clamp(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))

def sgn(x):
    return 1 if x > 0 else (-1 if x < 0 else 0)

def exact_subscores(w):
    """Engine fundamentals sub-scores for one window w of raw candles
    [t,o,h,l,c,v,qv,tb], replicating signal_engine.fundamentals_score
    including re-seeding EMA/RSI/MACD inside the window. Single pass.
    Returns (trend, macd, rsi, vwap, ret, flow) sub-scores."""
    W = len(w)
    price = w[-1][4]
    ema9 = ema21 = ema12 = ema26 = w[0][4]
    k9, k21, k12, k26, ksig = 2/10, 2/22, 2/13, 2/27, 2/10
    sig = hist = prev_hist = 0.0
    ag = al = 0.0
    tpv = tv = 0.0
    vol_sum = vol_sq = 0.0
    prev_c = w[0][4]
    for j, cd in enumerate(w):
        c = cd[4]
        if j > 0:
            ema9 += k9 * (c - ema9); ema21 += k21 * (c - ema21)
            ema12 += k12 * (c - ema12); ema26 += k26 * (c - ema26)
            d = c - prev_c
            g = d if d > 0 else 0.0; lo = -d if d < 0 else 0.0
            if j <= 14:
                ag += g / 14; al += lo / 14
            else:
                ag = (ag * 13 + g) / 14; al = (al * 13 + lo) / 14
            prev_c = c
        line = ema12 - ema26
        sig += ksig * (line - sig) if j > 0 else 0.0
        prev_hist = hist
        hist = line - sig
        tpv += ((cd[2] + cd[3] + c) / 3) * cd[5]
        tv += cd[5]
        if j < W - 1:
            vol_sum += cd[6]; vol_sq += cd[6] * cd[6]
    r = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    vwap = tpv / tv if tv else price
    m = vol_sum / (W - 1)
    var = max(vol_sq / (W - 1) - m * m, 0.0)
    vol_z = (w[-1][6] - m) / math.sqrt(var) if var > 0 else 0.0
    chg4 = (price / w[-5][4] - 1) * 100
    tb = sum(cd[7] for cd in w[-4:]); tq = sum(cd[6] for cd in w[-4:])
    taker_ratio = tb / tq if tq else 0.5
    trend = clamp((ema9 - ema21) / price * 400) * 0.7 + \
            clamp((price - ema9) / price * 400) * 0.3
    mom = clamp(hist / price * 2000) * 0.6 + \
          clamp((hist - prev_hist) / price * 8000) * 0.4
    if r >= 70: rs = -0.4
    elif r <= 30: rs = 0.4
    else: rs = clamp((r - 50) / 25)
    vs = clamp((price - vwap) / price * 300)
    rt = clamp(chg4 / 1.5)
    if vol_z > 1 and rt != 0:
        rt = clamp(rt * 1.3)
    fl = clamp((taker_ratio - 0.5) * 4)
    return trend, mom, rs, vs, rt, fl

def build_context(candles, interval):
    """All indicator arrays for one coin/horizon."""
    W = WINDOW[interval]
    t = [c[0] for c in candles]
    o = [c[1] for c in candles]; h = [c[2] for c in candles]
    l = [c[3] for c in candles]; c = [c[4] for c in candles]
    v = [c[5] for c in candles]; qv = [c[6] for c in candles]
    tb = [c[7] for c in candles]
    n = len(c)
    ema9, ema21 = ema_series(c, 9), ema_series(c, 21)
    rsi = rsi_series(c, 14)
    ef, es = ema_series(c, 12), ema_series(c, 26)
    macd_line = [a - b for a, b in zip(ef, es)]
    macd_sig = ema_series(macd_line, 9)
    hist = [a - b for a, b in zip(macd_line, macd_sig)]
    hist_slope = [0.0] + [hist[i] - hist[i - 1] for i in range(1, n)]
    # Rolling VWAP over engine window W (typical price x base volume)
    tp = [(h[i] + l[i] + c[i]) / 3 for i in range(n)]
    tpv = rolling_sum([tp[i] * v[i] for i in range(n)], W)
    tv = rolling_sum(v, W)
    vwap = [tpv[i] / tv[i] if (tpv[i] is not None and tv[i]) else None for i in range(n)]
    # Volume z: quote volume vs mean/pstdev of prior W-1 candles (engine def)
    vol_z = [None] * n
    qv_s = rolling_sum(qv, W - 1); qv_s2 = rolling_sum([x * x for x in qv], W - 1)
    for i in range(W - 1, n):
        # window of prior W-1 candles ends at i-1
        m = qv_s[i - 1] / (W - 1)
        var = max(qv_s2[i - 1] / (W - 1) - m * m, 0.0)
        vol_z[i] = (qv[i] - m) / math.sqrt(var) if var > 0 else 0.0
    # Bollinger %B (20, 2, population sd)
    pct_b = [None] * n
    sma20 = sma_series(c, 20); sq20 = rolling_sum([x * x for x in c], 20)
    for i in range(19, n):
        var = max(sq20[i] / 20 - sma20[i] ** 2, 0.0)
        sd = math.sqrt(var)
        lo_b, hi_b = sma20[i] - 2 * sd, sma20[i] + 2 * sd
        pct_b[i] = (c[i] - lo_b) / (hi_b - lo_b) if hi_b > lo_b else 0.5
    # Taker-buy ratios
    taker1 = [tb[i] / qv[i] if qv[i] else 0.5 for i in range(n)]
    tb4, qv4 = rolling_sum(tb, 4), rolling_sum(qv, 4)
    taker4 = [tb4[i] / qv4[i] if (tb4[i] is not None and qv4[i]) else None for i in range(n)]
    # Donchian prior-20 extremes (excluding current candle)
    don_hi = [None] * n; don_lo = [None] * n
    for i in range(20, n):
        don_hi[i] = max(h[i - 20:i]); don_lo[i] = min(l[i - 20:i])
    # Stochastic %K(14), %D = SMA3 of %K
    stoch_k = [None] * n
    for i in range(13, n):
        hh, ll = max(h[i - 13:i + 1]), min(l[i - 13:i + 1])
        stoch_k[i] = 100 * (c[i] - ll) / (hh - ll) if hh > ll else 50.0
    stoch_d = [None] * n
    for i in range(15, n):
        if stoch_k[i - 2] is not None:
            stoch_d[i] = sum(stoch_k[i - 2:i + 1]) / 3
    # CCI(20)
    cci = [None] * n
    tp_sma = sma_series(tp, 20)
    for i in range(19, n):
        md = sum(abs(tp[j] - tp_sma[i]) for j in range(i - 19, i + 1)) / 20
        cci[i] = (tp[i] - tp_sma[i]) / (0.015 * md) if md > 0 else 0.0
    atr, adx = atr_adx_series(h, l, c, 14)
    atr_pct = [atr[i] / c[i] if atr[i] is not None else None for i in range(n)]
    atr_pct_mean200 = [None] * n
    ap_filled = [x if x is not None else 0.0 for x in atr_pct]
    ap_sum = rolling_sum(ap_filled, 200)
    for i in range(n):
        if ap_sum[i] is not None and atr_pct[i - 199] is not None:
            atr_pct_mean200[i] = ap_sum[i] / 200

    # ---- Engine fundamentals sub-scores: EXACT window-reseeded replication ----
    trend_s = [None] * n; mom_s = [None] * n; rsi_s = [None] * n
    vwap_s = [None] * n; ret_s = [None] * n; flow_s = [None] * n
    composite = [None] * n; composite_eq = [None] * n; composite_tm = [None] * n
    for i in range(W - 1, n):
        trend, mom, rs, vs, rt, fl = exact_subscores(candles[i - W + 1:i + 1])
        trend_s[i], mom_s[i], rsi_s[i] = trend, mom, rs
        vwap_s[i], ret_s[i], flow_s[i] = vs, rt, fl
        composite[i] = clamp(0.30 * trend + 0.20 * mom + 0.15 * rs +
                             0.15 * vs + 0.10 * rt + 0.10 * fl)
        composite_eq[i] = clamp((trend + mom + rs + vs + rt + fl) / 6)
        composite_tm[i] = clamp(0.6 * trend + 0.4 * mom)

    return dict(t=t, o=o, h=h, l=l, c=c, v=v, qv=qv, tb=tb, n=n, W=W,
                ema9=ema9, ema21=ema21, rsi=rsi, hist=hist, hist_slope=hist_slope,
                vwap=vwap, vol_z=vol_z, pct_b=pct_b, taker1=taker1, taker4=taker4,
                don_hi=don_hi, don_lo=don_lo, stoch_k=stoch_k, stoch_d=stoch_d,
                cci=cci, atr=atr, adx=adx, atr_pct=atr_pct,
                atr_pct_mean200=atr_pct_mean200,
                trend_s=trend_s, mom_s=mom_s, rsi_s=rsi_s, vwap_s=vwap_s,
                ret_s=ret_s, flow_s=flow_s, composite=composite,
                composite_eq=composite_eq, composite_tm=composite_tm)

# --------------------------------------------------------------------------
# Signals: name -> (category, description, fn(ctx, i) -> +1/-1/0)
# All thresholds fixed a priori. Categories: base / component / composite /
# combo / reference. Derived (train-selected) signals are built later.
# --------------------------------------------------------------------------
def _ema_state(x, i): return sgn(x["ema9"][i] - x["ema21"][i])

SIGNALS = [
    ("ema_state", "base", "EMA9>EMA21 long, EMA9<EMA21 short (always decided)",
     lambda x, i: _ema_state(x, i)),
    ("ema_state_slope_agree", "base", "EMA spread sign and spread slope agree",
     lambda x, i: (lambda s, d: s if (s != 0 and sgn(d) == s) else 0)(
         _ema_state(x, i),
         (x["ema9"][i] - x["ema21"][i]) - (x["ema9"][i - 1] - x["ema21"][i - 1]))),
    ("price_vs_ema9", "base", "Close above/below EMA9",
     lambda x, i: sgn(x["c"][i] - x["ema9"][i])),
    ("rsi_momentum_55_45", "base", "RSI14 >55 long, <45 short",
     lambda x, i: 1 if x["rsi"][i] > 55 else (-1 if x["rsi"][i] < 45 else 0)),
    ("rsi_meanrev_70_30", "base", "RSI14 >70 short, <30 long (fade extremes)",
     lambda x, i: -1 if x["rsi"][i] > 70 else (1 if x["rsi"][i] < 30 else 0)),
    ("rsi_cross_50", "base", "RSI14 crosses up/down through 50 this candle",
     lambda x, i: (1 if x["rsi"][i - 1] <= 50 < x["rsi"][i] else
                   -1 if x["rsi"][i - 1] >= 50 > x["rsi"][i] else 0)),
    ("macd_hist_sign", "base", "MACD histogram >0 long, <0 short",
     lambda x, i: sgn(x["hist"][i])),
    ("macd_hist_slope", "base", "MACD histogram rising/falling vs prior candle",
     lambda x, i: sgn(x["hist_slope"][i])),
    ("macd_sign_slope_agree", "base", "MACD hist sign and slope agree",
     lambda x, i: (lambda s: s if s != 0 and sgn(x["hist_slope"][i]) == s else 0)(
         sgn(x["hist"][i]))),
    ("vwap_state", "base", "Close above/below rolling VWAP (96x15m / 48x1h)",
     lambda x, i: sgn(x["c"][i] - x["vwap"][i])),
    ("vwap_dev_strong", "base", "VWAP deviation >= +0.2% long, <= -0.2% short",
     lambda x, i: (lambda d: 1 if d >= 0.002 else (-1 if d <= -0.002 else 0))(
         (x["c"][i] - x["vwap"][i]) / x["c"][i])),
    ("bb_pctb_momentum", "base", "Bollinger %B(20,2) >0.8 long, <0.2 short",
     lambda x, i: 1 if x["pct_b"][i] > 0.8 else (-1 if x["pct_b"][i] < 0.2 else 0)),
    ("bb_pctb_meanrev", "base", "%B >1.0 short (above upper band), <0.0 long",
     lambda x, i: -1 if x["pct_b"][i] > 1.0 else (1 if x["pct_b"][i] < 0.0 else 0)),
    ("vol_z_confirm", "base", "Vol z>1 and last candle green/red (close vs open)",
     lambda x, i: (sgn(x["c"][i] - x["o"][i]) if x["vol_z"][i] > 1 else 0)),
    ("taker_last_55_45", "base", "Taker-buy ratio last candle >0.55 / <0.45",
     lambda x, i: 1 if x["taker1"][i] > 0.55 else (-1 if x["taker1"][i] < 0.45 else 0)),
    ("taker_last4_55_45", "base", "Taker-buy ratio last 4 candles >0.55 / <0.45",
     lambda x, i: 1 if x["taker4"][i] > 0.55 else (-1 if x["taker4"][i] < 0.45 else 0)),
    ("taker_last4_60_40", "base", "Taker-buy ratio last 4 candles >0.60 / <0.40",
     lambda x, i: 1 if x["taker4"][i] > 0.60 else (-1 if x["taker4"][i] < 0.40 else 0)),
    ("donchian20_breakout", "base", "Close above prior-20 high / below prior-20 low",
     lambda x, i: 1 if x["c"][i] > x["don_hi"][i] else (-1 if x["c"][i] < x["don_lo"][i] else 0)),
    ("stoch_cross", "base", "Stochastic %K(14) crosses %D(SMA3) this candle",
     lambda x, i: (1 if x["stoch_k"][i - 1] <= x["stoch_d"][i - 1] and x["stoch_k"][i] > x["stoch_d"][i]
                   else -1 if x["stoch_k"][i - 1] >= x["stoch_d"][i - 1] and x["stoch_k"][i] < x["stoch_d"][i]
                   else 0)),
    ("cci_zones_100", "base", "CCI(20) >+100 long, <-100 short",
     lambda x, i: 1 if x["cci"][i] > 100 else (-1 if x["cci"][i] < -100 else 0)),
    # Engine sub-score signs (component diagnostics for weight decisions)
    ("comp_trend_sign", "component", "Sign of engine trend sub-score (w .30)",
     lambda x, i: sgn(x["trend_s"][i])),
    ("comp_macd_sign", "component", "Sign of engine MACD sub-score (w .20)",
     lambda x, i: sgn(x["mom_s"][i])),
    ("comp_rsi_sign", "component", "Sign of engine RSI sub-score (w .15, fades >=70/<=30)",
     lambda x, i: sgn(x["rsi_s"][i])),
    ("comp_vwap_sign", "component", "Sign of engine VWAP sub-score (w .15)",
     lambda x, i: sgn(x["vwap_s"][i])),
    ("comp_ret_sign", "component", "Sign of engine last-4 return sub-score (w .10)",
     lambda x, i: sgn(x["ret_s"][i])),
    ("comp_flow_sign", "component", "Sign of engine taker-flow sub-score (w .10)",
     lambda x, i: sgn(x["flow_s"][i])),
    # Engine composite fundamentals sub-score at three thresholds
    ("composite_0.10", "composite", "Engine composite |s|>=0.10",
     lambda x, i: sgn(x["composite"][i]) if abs(x["composite"][i]) >= 0.10 else 0),
    ("composite_0.22", "composite", "Engine composite |s|>=0.22",
     lambda x, i: sgn(x["composite"][i]) if abs(x["composite"][i]) >= 0.22 else 0),
    ("composite_0.35", "composite", "Engine composite |s|>=0.35",
     lambda x, i: sgn(x["composite"][i]) if abs(x["composite"][i]) >= 0.35 else 0),
    ("composite_equal_0.22", "composite", "Equal-weight (1/6 each) composite |s|>=0.22 [a-priori alt]",
     lambda x, i: sgn(x["composite_eq"][i]) if abs(x["composite_eq"][i]) >= 0.22 else 0),
    ("composite_trendmacd_0.22", "composite", "Trend+MACD only (0.6/0.4) |s|>=0.22 [a-priori alt]",
     lambda x, i: sgn(x["composite_tm"][i]) if abs(x["composite_tm"][i]) >= 0.22 else 0),
    # Simple agreement combos
    ("combo_ema_macdslope", "combo", "EMA state and MACD hist slope same sign",
     lambda x, i: (lambda s: s if s != 0 and sgn(x["hist_slope"][i]) == s else 0)(
         _ema_state(x, i))),
    ("combo_ema_rsi", "combo", "EMA state long & RSI>55, or short & RSI<45",
     lambda x, i: (1 if _ema_state(x, i) == 1 and x["rsi"][i] > 55 else
                   -1 if _ema_state(x, i) == -1 and x["rsi"][i] < 45 else 0)),
    ("combo_ema_vwap_taker", "combo", "EMA state, VWAP side, taker4 vs 0.5 all agree",
     lambda x, i: (lambda s: s if s != 0 and sgn(x["c"][i] - x["vwap"][i]) == s
                   and sgn(x["taker4"][i] - 0.5) == s else 0)(_ema_state(x, i))),
    ("ema_state_adx25", "combo", "EMA state only when ADX(14)>25 (trend filter)",
     lambda x, i: _ema_state(x, i) if (x["adx"][i] is not None and x["adx"][i] > 25) else 0),
    ("last_candle_momentum", "reference", "Sign of last candle close-to-close return",
     lambda x, i: sgn(x["c"][i] - x["c"][i - 1])),
]

# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------
def evaluable_indices(ctx):
    """Indices t with full warmup and a next candle. Warmup covers the
    engine window and indicator seeding (ADX/stoch/CCI need ~45)."""
    start = max(ctx["W"] - 1, 59)
    return [i for i in range(start, ctx["n"] - 1)
            if ctx["composite"][i] is not None
            and ctx["adx"][i] is not None
            and ctx["stoch_d"][i] is not None and ctx["stoch_d"][i - 1] is not None
            and ctx["cci"][i] is not None and ctx["pct_b"][i] is not None
            and ctx["don_hi"][i] is not None and ctx["rsi"][i - 1] is not None]

def outcome(ctx, i):
    d = ctx["c"][i + 1] - ctx["c"][i]
    return sgn(d), (ctx["c"][i + 1] / ctx["c"][i] - 1) * 10000  # direction, bps

class Tally:
    __slots__ = ("wins", "n", "bps_sum", "up_calls", "down_calls")
    def __init__(self):
        self.wins = self.n = self.up_calls = self.down_calls = 0
        self.bps_sum = 0.0
    def add(self, call, out_dir, bps):
        if call == 0 or out_dir == 0:
            return
        self.n += 1
        self.wins += int(call == out_dir)
        self.bps_sum += call * bps
        if call > 0: self.up_calls += 1
        else: self.down_calls += 1
    def merge(self, other):
        self.wins += other.wins; self.n += other.n
        self.bps_sum += other.bps_sum
        self.up_calls += other.up_calls; self.down_calls += other.down_calls
    def summary(self):
        if self.n == 0:
            return dict(n=0, wins=0, acc=None, ci_lo=None, ci_hi=None,
                        z_vs_50=None, mean_signed_bps=None,
                        up_calls=0, down_calls=0)
        p = self.wins / self.n
        se = math.sqrt(p * (1 - p) / self.n)
        return dict(n=self.n, wins=self.wins, acc=round(p, 4),
                    ci_lo=round(p - 1.96 * se, 4), ci_hi=round(p + 1.96 * se, 4),
                    z_vs_50=round((p - 0.5) / (0.5 / math.sqrt(self.n)), 2),
                    mean_signed_bps=round(self.bps_sum / self.n, 2),
                    up_calls=self.up_calls, down_calls=self.down_calls)

def evaluate_horizon(contexts, interval):
    """contexts: coin -> ctx. Returns results dict for this horizon."""
    # Per-coin split + call arrays for the fixed signals
    per_coin = {}
    for coin, ctx in contexts.items():
        idx = evaluable_indices(ctx)
        cut = int(len(idx) * 0.70)
        train_idx, test_idx = idx[:cut], idx[cut:]
        calls = {name: {i: fn(ctx, i) for i in idx} for name, _, _, fn in SIGNALS}
        per_coin[coin] = dict(ctx=ctx, idx=idx, train=train_idx, test=test_idx,
                              calls=calls)
    cats = {name: cat for name, cat, _, _ in SIGNALS}
    descs = {name: d for name, _, d, _ in SIGNALS}

    def tally(signal_name, coin, which):
        pc = per_coin[coin]; ctx = pc["ctx"]
        t = Tally()
        for i in pc[which]:
            out_dir, bps = outcome(ctx, i)
            t.add(pc["calls"][signal_name][i], out_dir, bps)
        return t

    def pooled(signal_name, which):
        t = Tally()
        for coin in contexts:
            t.merge(tally(signal_name, coin, which))
        return t

    # --- Train-only selection: best base/component signal + top-5 majority ---
    min_train_n = 800 if interval == "15m" else 250
    pool = [name for name, cat, _, _ in SIGNALS if cat in ("base", "component")]
    train_pool = {name: pooled(name, "train").summary() for name in pool}
    eligible = [nm for nm in pool if train_pool[nm]["n"] >= min_train_n]
    ranked_train = sorted(eligible, key=lambda nm: -train_pool[nm]["acc"])
    best = ranked_train[0]
    top5 = ranked_train[:5]

    # Derived signals built from train selection, applied unchanged to test
    derived = {}
    for coin, pc in per_coin.items():
        ctx = pc["ctx"]
        d = {f"best_train_adx25": {}, "best_train_atr_high": {},
             "best_train_atr_low": {}, "majority_top5_train": {}}
        for i in pc["idx"]:
            b = pc["calls"][best][i]
            d["best_train_adx25"][i] = b if (ctx["adx"][i] or 0) > 25 else 0
            ratio = None
            if ctx["atr_pct"][i] is not None and ctx["atr_pct_mean200"][i]:
                ratio = ctx["atr_pct"][i] / ctx["atr_pct_mean200"][i]
            d["best_train_atr_high"][i] = b if (ratio is not None and ratio > 1.2) else 0
            d["best_train_atr_low"][i] = b if (ratio is not None and ratio < 0.8) else 0
            votes = sum(pc["calls"][nm][i] for nm in top5)
            d["majority_top5_train"][i] = sgn(votes) if abs(votes) >= 2 else 0
        pc["calls"].update(d)
    derived_descs = {
        "best_train_adx25": f"Train-best signal ({best}) only when ADX>25",
        "best_train_atr_high": f"Train-best signal ({best}) only when ATR% >1.2x its 200-candle mean",
        "best_train_atr_low": f"Train-best signal ({best}) only when ATR% <0.8x its 200-candle mean",
        "majority_top5_train": f"Majority vote of train-top-5 {top5}, need |votes|>=2",
    }
    for nm, dsc in derived_descs.items():
        cats[nm] = "derived(train-selected)"; descs[nm] = dsc

    # --- Baselines ---
    baselines = {}
    for which in ("train", "test"):
        up = down = ties = 0
        for coin, pc in per_coin.items():
            for i in pc[which]:
                od, _ = outcome(pc["ctx"], i)
                up += od > 0; down += od < 0; ties += od == 0
        baselines[which] = dict(up=up, down=down, ties=ties,
                                up_rate=round(up / (up + down), 4) if up + down else None)
    # Honest majority baseline: direction chosen on train, applied to test
    maj_dir = 1 if baselines["train"]["up"] >= baselines["train"]["down"] else -1
    bt = baselines["test"]
    baselines["majority_train_dir_applied_test_acc"] = round(
        (bt["up"] if maj_dir > 0 else bt["down"]) / (bt["up"] + bt["down"]), 4)
    baselines["majority_dir"] = "up" if maj_dir > 0 else "down"
    # Cross-coin outcome correlation: at the same timestamp, how often do
    # two coins' next candles move the same direction? 50% = independent.
    # High agreement means pooled n overstates independent evidence.
    for which in ("train", "test"):
        by_ts = {}
        for coin, pc in per_coin.items():
            ctx = pc["ctx"]
            for i in pc[which]:
                od, _ = outcome(ctx, i)
                if od != 0:
                    by_ts.setdefault(ctx["t"][i], []).append(od)
        same = pairs = 0
        for dirs in by_ts.values():
            for a in range(len(dirs)):
                for bidx in range(a + 1, len(dirs)):
                    pairs += 1
                    same += int(dirs[a] == dirs[bidx])
        baselines[f"cross_coin_same_dir_rate_{which}"] = round(same / pairs, 4) if pairs else None

    # --- Assemble per-signal results ---
    signals_out = {}
    for name in list(cats):
        entry = dict(category=cats[name], description=descs[name])
        for which in ("train", "test"):
            entry[f"pooled_{which}"] = pooled(name, which).summary()
        full = Tally()
        for coin in contexts:
            full.merge(tally(name, coin, "train")); full.merge(tally(name, coin, "test"))
        entry["pooled_full_NOT_oos"] = full.summary()
        entry["per_coin_test"] = {coin: tally(name, coin, "test").summary()
                                  for coin in contexts}
        entry["per_coin_train"] = {coin: tally(name, coin, "train").summary()
                                   for coin in contexts}
        signals_out[name] = entry

    # --- Composite score buckets (calibration): test up-rate by score band ---
    bands = [(-1.01, -0.35), (-0.35, -0.22), (-0.22, -0.10), (-0.10, 0.10),
             (0.10, 0.22), (0.22, 0.35), (0.35, 1.01)]
    buckets = []
    for lo, hi in bands:
        up = down = 0
        for coin, pc in per_coin.items():
            ctx = pc["ctx"]
            for i in pc["test"]:
                if lo <= ctx["composite"][i] < hi:
                    od, _ = outcome(ctx, i)
                    up += od > 0; down += od < 0
        n = up + down
        buckets.append(dict(band=f"[{lo:+.2f},{hi:+.2f})", n=n,
                            up_rate=round(up / n, 4) if n else None))

    coverage = {}
    for coin, pc in per_coin.items():
        ctx = pc["ctx"]
        gaps = sum(1 for a, b in zip(ctx["t"], ctx["t"][1:])
                   if b - a != INTERVALS[interval])
        coverage[coin] = dict(
            candles=ctx["n"], gaps=gaps,
            first_utc=datetime.fromtimestamp(ctx["t"][0] / 1000, timezone.utc).isoformat(),
            last_open_utc=datetime.fromtimestamp(ctx["t"][-1] / 1000, timezone.utc).isoformat(),
            evaluable=len(pc["idx"]), train=len(pc["train"]), test=len(pc["test"]),
            test_start_utc=datetime.fromtimestamp(ctx["t"][pc["test"][0]] / 1000,
                                                  timezone.utc).isoformat())
    return dict(interval=interval, coverage=coverage, baselines=baselines,
                train_best=best, train_top5=top5,
                train_ranking=[(nm, train_pool[nm]["acc"], train_pool[nm]["n"])
                               for nm in ranked_train],
                signals=signals_out, composite_buckets_test=buckets)

# --------------------------------------------------------------------------
# Equivalence check: continuous indicators vs engine's window-reseeded math
# --------------------------------------------------------------------------
def engine_slice_composite(window):
    """Replicates signal_engine.fundamentals_score on one window of raw
    candles [t,o,h,l,c,v,qv,tb]. Returns composite score only."""
    closes = [c[4] for c in window]
    price = closes[-1]
    ema9, ema21 = ema_series(closes, 9), ema_series(closes, 21)
    # RSI exactly as engine
    period = 14
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0)); losses.append(max(-d, 0.0))
    ag = sum(gains[:period]) / period; al = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        ag = (ag * (period - 1) + gains[i]) / period
        al = (al * (period - 1) + losses[i]) / period
    r = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    ef, es = ema_series(closes, 12), ema_series(closes, 26)
    line = [a - b for a, b in zip(ef, es)]
    sig = ema_series(line, 9)
    hist, hist_slope = line[-1] - sig[-1], (line[-1] - sig[-1]) - (line[-2] - sig[-2])
    tpv = sum(((c[2] + c[3] + c[4]) / 3) * c[5] for c in window)
    tv = sum(c[5] for c in window)
    vwap = tpv / tv if tv else price
    vols = [c[6] for c in window[:-1]]
    vol_z = 0.0
    if len(vols) > 10 and statistics.pstdev(vols) > 0:
        vol_z = (window[-1][6] - statistics.mean(vols)) / statistics.pstdev(vols)
    chg4 = (closes[-1] / closes[-5] - 1) * 100
    tb = sum(c[7] for c in window[-4:]); tq = sum(c[6] for c in window[-4:])
    taker_ratio = tb / tq if tq else 0.5
    trend = clamp((ema9[-1] - ema21[-1]) / price * 400) * 0.7 + \
            clamp((price - ema9[-1]) / price * 400) * 0.3
    mom = clamp(hist / price * 2000) * 0.6 + clamp(hist_slope / price * 8000) * 0.4
    if r >= 70: rsi_s = -0.4
    elif r <= 30: rsi_s = 0.4
    else: rsi_s = clamp((r - 50) / 25)
    vwap_s = clamp((price - vwap) / price * 300)
    ret_s = clamp(chg4 / 1.5)
    if vol_z > 1 and ret_s != 0: ret_s = clamp(ret_s * 1.3)
    flow_s = clamp((taker_ratio - 0.5) * 4)
    return clamp(0.30 * trend + 0.20 * mom + 0.15 * rsi_s +
                 0.15 * vwap_s + 0.10 * ret_s + 0.10 * flow_s)

def check_equivalence(raw, contexts, interval):
    W = WINDOW[interval]
    max_diff, checked = 0.0, 0
    for coin, ctx in contexts.items():
        candles = raw[coin]
        for i in range(max(W - 1, 59), ctx["n"] - 1, 250):
            exact = engine_slice_composite(candles[i - W + 1:i + 1])
            if ctx["composite"][i] is not None:
                max_diff = max(max_diff, abs(exact - ctx["composite"][i]))
                checked += 1
    return dict(checked=checked, max_abs_diff=round(max_diff, 5))

# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def pct(x):
    return f"{x*100:.1f}%" if x is not None else "—"

def print_report(results):
    for interval, res in results["horizons"].items():
        print(f"\n{'='*78}\nHORIZON {interval}  (next-candle direction, own candle grid)\n{'='*78}")
        print("Coverage:")
        for coin, cov in res["coverage"].items():
            print(f"  {coin:5s} candles={cov['candles']:6d} gaps={cov['gaps']} "
                  f"evaluable={cov['evaluable']:6d} train={cov['train']:6d} "
                  f"test={cov['test']:5d} test_from={cov['test_start_utc'][:16]}Z "
                  f"range {cov['first_utc'][:10]}..{cov['last_open_utc'][:16]}Z")
        b = res["baselines"]
        print(f"Baselines pooled: train up-rate {pct(b['train']['up_rate'])} "
              f"(n={b['train']['up']+b['train']['down']}), "
              f"test up-rate {pct(b['test']['up_rate'])} "
              f"(up={b['test']['up']} down={b['test']['down']} ties={b['test']['ties']}); "
              f"always-{b['majority_dir']} (train majority) on test = "
              f"{pct(b['majority_train_dir_applied_test_acc'])}")
        print(f"Train-selected best base/component signal: {res['train_best']}; "
              f"top5: {res['train_top5']}")
        print(f"Cross-coin same-direction rate (test): "
              f"{pct(b.get('cross_coin_same_dir_rate_test'))} of coin pairs "
              f"(50% = independent; pooled CIs are optimistic)")
        print(f"Exact-window composite vs literal engine transcription: {res['equivalence']}")
        rows = sorted(res["signals"].items(),
                      key=lambda kv: -(kv[1]["pooled_test"]["acc"] or 0))
        print(f"\n{'signal':28s} {'cat':24s} {'TEST acc':>9s} {'95% CI':>17s} "
              f"{'n':>7s} {'z':>6s} {'bps':>7s} {'TRAIN acc':>9s} {'n':>7s} {'FULL*':>7s}")
        for name, e in rows:
            te, tr, fu = e["pooled_test"], e["pooled_train"], e["pooled_full_NOT_oos"]
            ci = f"[{pct(te['ci_lo'])},{pct(te['ci_hi'])}]" if te["n"] else "—"
            print(f"{name:28s} {e['category']:24s} {pct(te['acc']):>9s} {ci:>17s} "
                  f"{te['n']:7d} {te['z_vs_50'] if te['z_vs_50'] is not None else 0:6.2f} "
                  f"{te['mean_signed_bps'] if te['mean_signed_bps'] is not None else 0:7.2f} "
                  f"{pct(tr['acc']):>9s} {tr['n']:7d} {pct(fu['acc']):>7s}")
        print("* FULL = train+test, NOT out-of-sample, context only.")
        print("\nComposite score buckets (TEST): band -> next-candle up-rate")
        for bk in res["composite_buckets_test"]:
            print(f"  {bk['band']:16s} n={bk['n']:6d} up_rate={pct(bk['up_rate'])}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--offline", action="store_true", help="use cache only")
    ap.add_argument("--refresh", action="store_true", help="re-fetch/extend cache")
    ap.add_argument("--coins", default=",".join(COINS))
    ap.add_argument("--json", default=None, help="also write full results JSON here")
    args = ap.parse_args()
    coins = [c.strip().upper() for c in args.coins.split(",") if c.strip()]

    results = {"generated_utc": datetime.now(timezone.utc).isoformat(),
               "days_requested": args.days, "coins": coins, "horizons": {}}
    for interval in ("15m", "1h"):
        raw, contexts = {}, {}
        for coin in coins:
            candles, src = get_candles(coin, interval, args.days,
                                       offline=args.offline, refresh=args.refresh)
            print(f"{coin} {interval}: {len(candles)} candles ({src})", file=sys.stderr)
            raw[coin] = candles
            contexts[coin] = build_context(candles, interval)
        res = evaluate_horizon(contexts, interval)
        res["equivalence"] = check_equivalence(raw, contexts, interval)
        results["horizons"][interval] = res
    print_report(results)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=1)
        print(f"\nWrote {args.json}", file=sys.stderr)

if __name__ == "__main__":
    main()
