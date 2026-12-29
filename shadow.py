#!/usr/bin/env python3
"""
Shadow signals — theorized accuracy improvements, PAPER-TESTED ONLY.

the maintainer (2026-12-26): "add whatever you can find theorized to make our
algo more accurate" + best reliability possible. Guardrail (DESIGN.md):
theory does NOT change live scoring/weights/reliability. Each idea here
enters as a shadow signal: computed every scan, shown in verbose output
and the app's tap-to-expand detail labeled EXPERIMENTAL, logged to
paper_log.jsonl, and graded by `signal_engine.py --score`. Promotion to
the live score requires backtest evidence (SHADOW_BACKTEST.md) and/or
>=200 decided, accuracy significantly >50% + beat-the-mid (DESIGN.md, the maintainer 2026-12-29)
criterion. Registry + evidence + promotion criteria: DESIGN.md
"Shadow-signal registry".

Signals (each: value -1..+1 directional unless noted, direction,
strength 0..1, one-line note; None value = no data / not applicable,
never faked):
  settlement_prob  P(finish >= strike) from distance-to-strike,
                   realized vol, minutes remaining (Kalshi 15m settles
                   on 60s CF Benchmarks average vs window-open average;
                   floor_strike is that opening average). Second edge
                   estimate vs Kalshi ask + fees. This is contract
                   pricing math, not a direction forecast.
  meanrev_fade     Bollinger %B(20,2) + RSI(14) extremes on 15m, faded.
                   Our backtest's only >52% pattern (54.7%/53.3% OOS).
  vol_regime       ATR% vs its 200-candle mean: quiet/normal/storm.
                   Gate hypothesis: don't fade extremes in a storm
                   (fade collapsed in high-ATR tape in backtest).
  crowding_extreme OKX long/short account ratio extremes, faded
                   (crowded longs = downside fuel, crowded shorts =
                   squeeze fuel). Thresholds fixed a priori.
  btc_spillover    Alts lag BTC: BTC last-15m move as alt direction
                   prior. BTC itself: n/a.
  xvenue_gap       Kalshi mid vs Polymarket same-window mid. Direction =
                   toward Polymarket (hypothesis: deeper book prices
                   first); magnitude = gap in cents.
  book_imbalance   Coinbase USD order-book depth imbalance within
                   0.1% of mid. Evidence is for seconds-minutes; 15m
                   value unproven — that's why it's shadow.
  vwap_reversion   Fade stretched distance from rolling VWAP.
  exhaustion       |composite| >= 0.35 flagged: backtest showed extreme
                   scores mark exhaustion, not strongest calls.
  funding_extreme  Hyperliquid hourly funding beyond +-0.01%/h, faded.
  session          UTC session block label (no direction; descriptive).
Shadow consensus = mean of directional shadow values (settlement_prob
excluded — it's pricing, not direction; exhaustion/session excluded —
flags/labels). Experimental chip only.
"""
import json, math, statistics, urllib.request
from datetime import datetime, timezone

def clamp(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))

def _sig(name, value, note, extra=None):
    if value is None:
        d = {"name": name, "value": None, "direction": "none",
             "strength": 0.0, "note": note}
    else:
        v = clamp(value)
        d = {"name": name, "value": round(v, 3),
             "direction": "up" if v > 0.05 else "down" if v < -0.05 else "none",
             "strength": round(abs(v), 3), "note": note}
    if extra:
        d.update(extra)
    return d

def _phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

# ---------- settlement probability model ----------
# P(settle >= strike) under driftless lognormal diffusion:
#   d = ln(price/strike); sigma_total^2 = sigma_min^2 * t_eff + basis^2
# t_eff = minutes to close - 0.5 (settlement averages the final 60s,
# so the average is centered ~30s before close; variance of the average
# is also slightly below point variance — ignored, conservative).
# basis_sd: our price proxy (Coinbase USD mid / Binance USDT) vs CF
# Benchmarks RTI. 3bp floor keeps late-window probabilities from
# claiming false certainty when price sits on the strike.
BASIS_SD = 0.0003

def realized_vol_per_min(candles15):
    """Per-minute log-return sd from 15m closes (last 48), EWMA-ish:
    plain sd of 15m returns / sqrt(15). Floored so a dead tape doesn't
    produce 0/100 probabilities."""
    closes = [c["c"] for c in candles15[-49:]]
    rets = [math.log(closes[i] / closes[i-1]) for i in range(1, len(closes))
            if closes[i-1] > 0]
    if len(rets) < 8:
        return None
    sd15 = statistics.pstdev(rets)
    return max(sd15 / math.sqrt(15.0), 0.00005)  # floor 0.5bp/min

def settlement_signal(price, strike, vol_per_min, minutes_left,
                      kalshi=None, fee_cents_fn=None, price_source="proxy"):
    if not price or not strike or not vol_per_min or minutes_left is None:
        return _sig("settlement_prob", None,
                    "no strike/vol/time — cannot model settlement")
    # Final-minute lock-in: settlement averages the last 60s of prints,
    # so variance of that average around current spot shrinks ~T/3 in
    # the last minute (part of the average is already printed), faster
    # than the naive sqrt(T) point model. Approx, documented.
    if minutes_left >= 1.0:
        t_eff = minutes_left - 0.5
    else:
        t_eff = max(minutes_left ** 3 / 3.0, 0.01)
    var = vol_per_min ** 2 * t_eff + BASIS_SD ** 2
    z = math.log(price / strike) / math.sqrt(var)
    p_up = _phi(z)
    dist_bp = 10000 * math.log(price / strike)
    extra = {"p_settle_up": round(p_up, 4), "strike": strike,
             "dist_bp": round(dist_bp, 1), "minutes_left": round(minutes_left, 1),
             "vol_bp_per_min": round(10000 * vol_per_min, 2),
             "price_source": price_source}
    note = (f"P(settle up) {p_up*100:.0f}% — price {dist_bp:+.0f}bp vs strike, "
            f"{minutes_left:.0f}m left, vol {10000*vol_per_min:.1f}bp/min")
    if kalshi and fee_cents_fn and kalshi.get("yes_ask") is not None \
            and kalshi.get("yes_bid"):
        _mid = kalshi.get("yes_mid") or (kalshi["yes_bid"] + kalshi["yes_ask"]) / 2
        yes_edge = 100 * p_up - 100 * _mid
        no_edge = 100 * (1 - p_up) - 100 * (1 - _mid)
        side = "YES" if p_up >= 0.5 else "NO"
        edge = yes_edge if side == "YES" else no_edge
        extra.update({"settle_edge_cents": round(edge, 2),
                      "settle_edge_side": side,
                      "settle_yes_edge_cents": round(yes_edge, 2),
                      "settle_no_edge_cents": round(no_edge, 2)})
        note += f"; settlement model vs market {edge:+.1f}pts on {side}"
    return _sig("settlement_prob", 2 * p_up - 1, note, extra)

# ---------- mean-reversion fade ----------
def bollinger_pctb(closes, period=20, mult=2.0):
    if len(closes) < period:
        return None
    window = closes[-period:]
    mean = statistics.mean(window)
    sd = statistics.pstdev(window)
    if sd == 0:
        return 0.5
    lower, upper = mean - mult * sd, mean + mult * sd
    return (closes[-1] - lower) / (upper - lower)

def meanrev_signal(candles15, rsi15):
    closes = [c["c"] for c in candles15]
    pctb = bollinger_pctb(closes)
    if pctb is None:
        return _sig("meanrev_fade", None, "not enough candles for Bollinger %B")
    # Graded fade: %B beyond band -> full; %B 0.8/0.2 -> half; inside -> 0.
    # RSI extreme agrees -> boost; RSI opposite extreme -> conflict, zero.
    if pctb > 1.0:
        v = -1.0
    elif pctb > 0.8:
        v = -0.5 * (pctb - 0.8) / 0.2
    elif pctb < 0.0:
        v = 1.0
    elif pctb < 0.2:
        v = 0.5 * (0.2 - pctb) / 0.2
    else:
        v = 0.0
    rsi_note = ""
    if rsi15 is not None:
        if rsi15 >= 70 and v < 0:
            v = clamp(v - 0.25); rsi_note = f", RSI {rsi15:.0f} confirms overbought"
        elif rsi15 <= 30 and v > 0:
            v = clamp(v + 0.25); rsi_note = f", RSI {rsi15:.0f} confirms oversold"
        elif (rsi15 >= 70 and v > 0) or (rsi15 <= 30 and v < 0):
            v = 0.0; rsi_note = f", RSI {rsi15:.0f} conflicts — fade zeroed"
    if v == 0:
        note = f"%B {pctb:.2f} inside bands — no fade setup{rsi_note}"
    else:
        note = (f"fade {'down' if v < 0 else 'up'}: %B {pctb:.2f} "
                f"{'above upper' if pctb > 1 else 'below lower' if pctb < 0 else 'near band edge'}"
                f"{rsi_note}")
    return _sig("meanrev_fade", v, note, {"pctb": round(pctb, 3)})

# ---------- volatility regime ----------
def atr_pct_series(candles, period=14):
    """ATR as % of price, Wilder smoothing, full series."""
    if len(candles) < period + 1:
        return []
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["h"], candles[i]["l"], candles[i-1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atr = sum(trs[:period]) / period
    out = [100 * atr / candles[period]["c"]]
    for i in range(period, len(trs)):
        atr = (atr * (period - 1) + trs[i]) / period
        out.append(100 * atr / candles[i+1]["c"])
    return out

def vol_regime_signal(candles15):
    series = atr_pct_series(candles15)
    if len(series) < 30:
        return _sig("vol_regime", None, "not enough candles for ATR regime")
    cur = series[-1]
    baseline = statistics.mean(series[-200:])
    ratio = cur / baseline if baseline else 1.0
    label = "storm" if ratio > 1.2 else "quiet" if ratio < 0.8 else "normal"
    gate = ("gate: do not fade extremes in storm tape" if label == "storm"
            else "gate: fade setups historically cleaner in quiet tape"
            if label == "quiet" else "gate: none")
    # No direction: value encodes regime only via extra fields.
    return _sig("vol_regime", 0.0,
                f"{label} tape — ATR {cur:.2f}% ({ratio:.2f}x 200-candle mean); {gate}",
                {"regime": label, "atr_pct": round(cur, 3),
                 "atr_ratio": round(ratio, 2)})

# ---------- crowding extremes (OKX long/short) ----------
# Thresholds fixed a priori (not fitted): ratio >=2.5 = crowded long,
# <=0.67 (~1/1.5) = crowded short. Graded between 1.8-2.5 / 0.67-0.8.
def crowding_signal(ls_entry):
    if not ls_entry or not ls_entry.get("ratio"):
        return _sig("crowding_extreme", None, "no OKX long/short data")
    ratio = ls_entry["ratio"]
    if ratio >= 2.5:
        v = -1.0
    elif ratio >= 1.8:
        v = -0.6 * (ratio - 1.8) / 0.7
    elif ratio <= 0.67:
        v = 1.0
    elif ratio <= 0.8:
        v = 0.6 * (0.8 - ratio) / 0.13
    else:
        v = 0.0
    chg = ""
    if ls_entry.get("ratio_1h_ago"):
        chg = f" (1h ago {ls_entry['ratio_1h_ago']:.2f})"
    if v == 0:
        note = f"OKX L/S {ratio:.2f}{chg} — no crowding extreme"
    else:
        note = (f"OKX L/S {ratio:.2f}{chg} — retail crowded "
                f"{'long, fade down' if v < 0 else 'short, squeeze fuel up'}")
    return _sig("crowding_extreme", v, note, {"ls_ratio": round(ratio, 2)})

# ---------- BTC spillover ----------
def spillover_signal(coin, btc_candles15):
    if coin == "BTC":
        return _sig("btc_spillover", None, "n/a for BTC itself")
    if not btc_candles15 or len(btc_candles15) < 3:
        return _sig("btc_spillover", None, "no BTC candles")
    closes = [c["c"] for c in btc_candles15]
    ret1 = closes[-1] / closes[-2] - 1
    ret4 = closes[-1] / closes[-5] - 1 if len(closes) > 4 else ret1
    # 730d backtest (SHADOW_BACKTEST.md): following BTC's last 15m move
    # graded 47.6% conditional on |BTC|>0.2% (lag-1 corr -0.0097) —
    # alts move WITH BTC contemporaneously and slightly revert after.
    # Shadow therefore FADES the BTC move (new hypothesis generated by
    # that backtest; paper log must validate on fresh data).
    v = -(clamp(ret1 / 0.003) * 0.7 + clamp(ret4 / 0.006) * 0.3)
    if abs(ret1) < 0.0005:
        v = 0.0
    note = (f"BTC last 15m {ret1*100:+.2f}%, last 1h {ret4*100:+.2f}% — "
            f"{'shadow fades it (730d backtest: following graded 47.6%)' if v else 'BTC flat, no spillover prior'}")
    return _sig("btc_spillover", v, note,
                {"btc_ret15_pct": round(ret1 * 100, 3)})

# ---------- Kalshi vs Polymarket gap ----------
def xvenue_signal(kalshi, polymarket):
    if not kalshi or not polymarket:
        return _sig("xvenue_gap", None,
                    "need both Kalshi + Polymarket same-window odds")
    gap_c = 100 * (polymarket["up_mid"] - kalshi["yes_mid"])
    # Direction toward Polymarket; 10c gap = full strength.
    v = clamp(gap_c / 10.0)
    if abs(gap_c) < 2:
        v = 0.0
        note = f"Kalshi/Polymarket agree within {abs(gap_c):.0f}c — no gap"
    else:
        note = (f"Polymarket UP {round(100*polymarket['up_mid'])}c vs Kalshi YES "
                f"{round(100*kalshi['yes_mid'])}c — gap {gap_c:+.0f}c, "
                f"shadow leans {'up' if v > 0 else 'down'} (toward Polymarket)")
    return _sig("xvenue_gap", v, note, {"gap_cents": round(gap_c, 1)})


# ---------- cross-venue mismatch value (the maintainer, 2026-12-26) ----------
def venue_entry(venue, label, bid, ask, end=None):
    """Normalized external-venue UP quote with sanity gate (crossed/
    thin/wide books excluded from consensus, labeled not faked)."""
    sane = bool(bid and ask and 0 < bid < ask < 1
                and 100 * (ask - bid) <= 20)
    return {"venue": venue, "label": label, "up_bid": bid, "up_ask": ask,
            "up_mid": round((bid + ask) / 2, 4),
            "spread_cents": round(100 * (ask - bid), 1),
            "sane": sane, "end": end,
            "note": None if sane else
                    ("crossed book — excluded" if bid and ask and bid >= ask
                     else "thin/wide book — excluded")}

def xvenue_mismatch_signal(kalshi, externals, minutes_left=None):
    """Cross-venue mismatch VALUE (shadow xvenue_mismatch_v2; mirrors
    worker xvenueMismatch). Consensus = median UP mid of sane
    same-window external venues (Polymarket global/US, Limitless).
    gap_c = 100*(consensus - Kalshi YES mid); quality 0..1 discounts
    single-venue, wide spreads, venue dispersion, early (<2m) and
    late (<3m left) window basis risk. mismatch_cents = gap*quality;
    shadow value = clamp(mismatch_cents/10), deadband |gap|<2c.
    Direction leans toward consensus. Gap != arbitrage: settlement
    source/timing/strike differ per venue, plus fees/spread."""
    sane = [v for v in (externals or []) if v and v.get("sane")]
    if not kalshi or kalshi.get("yes_mid") is None or not sane:
        return _sig("xvenue_mismatch_v2", None,
                    "no Kalshi book — mismatch can't be judged"
                    if not kalshi else
                    "no sane same-window external venue — mismatch "
                    "can't be judged",
                    {"gap_cents": None, "mismatch_cents": None,
                     "consensus_up": None, "n_venues": len(sane),
                     "quality": None, "dispersion_cents": None})
    mids = sorted(v["up_mid"] for v in sane)
    consensus = (mids[len(mids)//2] if len(mids) % 2
                 else (mids[len(mids)//2 - 1] + mids[len(mids)//2]) / 2)
    gap_c = 100 * (consensus - kalshi["yes_mid"])
    dispersion_c = 100 * (mids[-1] - mids[0]) if len(mids) > 1 else 0.0
    avg_spread = sum(v["spread_cents"] for v in sane) / len(sane)
    quality = ((1.0 if len(sane) >= 2 else 0.7)
               * max(0.4, min(1.0, 1 - max(0.0, avg_spread - 4) / 24))
               * max(0.4, min(1.0, 1 - max(0.0, dispersion_c - 4) / 24)))
    if minutes_left is not None:
        if 15 - minutes_left < 2:
            quality *= 0.7
        if minutes_left < 3:
            quality *= 0.5
    quality = round(quality, 3)
    mismatch_c = round(gap_c * quality, 1)
    v = 0.0 if abs(gap_c) < 2 else clamp(mismatch_c / 10.0)
    names = " + ".join(x["label"] for x in sane)
    if abs(gap_c) < 2:
        note = (f"Venues agree: consensus UP {round(100*consensus)}c "
                f"({names}) vs Kalshi YES {round(100*kalshi['yes_mid'])}c "
                f"— gap {gap_c:+.1f}c, no mismatch")
    else:
        note = (f"Consensus UP {round(100*consensus)}c ({names}) vs "
                f"Kalshi YES {round(100*kalshi['yes_mid'])}c — gap "
                f"{gap_c:+.1f}c, mismatch value {mismatch_c:+.1f}c after "
                f"quality discount (q={quality:.2f}); shadow leans "
                f"{'up' if v > 0 else 'down' if v < 0 else 'flat'} toward "
                f"other venues. Settlement basis differs; gap is information.")
    return _sig("xvenue_mismatch_v2", v, note,
                {"gap_cents": round(gap_c, 1),
                 "mismatch_cents": mismatch_c,
                 "consensus_up": round(consensus, 4),
                 "n_venues": len(sane), "quality": quality,
                 "dispersion_cents": round(dispersion_c, 1),
                 "avg_spread_cents": round(avg_spread, 1)})

# ---------- Coinbase order-book imbalance ----------
def fetch_coinbase_book(coin, timeout=8):
    """Top-of-book depth within 0.1% of mid, Coinbase USD (closer to
    Kalshi's BRTI index than Binance USDT). Free/keyless, all 9 coins
    verified 2026-12-26. Returns dict or None."""
    try:
        req = urllib.request.Request(
            f"https://api.exchange.coinbase.com/products/{coin}-USD/book?level=2",
            headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
        bids = [(float(p), float(s)) for p, s, *_ in d.get("bids", [])]
        asks = [(float(p), float(s)) for p, s, *_ in d.get("asks", [])]
        if not bids or not asks:
            return None
        mid = (bids[0][0] + asks[0][0]) / 2
        band = mid * 0.001
        bid_usd = sum(p * s for p, s in bids if p >= mid - band)
        ask_usd = sum(p * s for p, s in asks if p <= mid + band)
        return {"mid": mid, "bid_usd_01pct": bid_usd,
                "ask_usd_01pct": ask_usd,
                "imbalance": (bid_usd - ask_usd) / (bid_usd + ask_usd)
                if (bid_usd + ask_usd) else 0.0}
    except Exception:
        return None

def book_signal(book):
    if not book:
        return _sig("book_imbalance", None, "no Coinbase book data")
    imb = book["imbalance"]
    v = clamp(imb * 1.5)  # 67/33 depth split -> full strength
    if abs(imb) < 0.1:
        v = 0.0
    note = (f"Coinbase book {100*(0.5+imb/2):.0f}% bid-side within 0.1% "
            f"(${book['bid_usd_01pct']/1000:.0f}k bids vs "
            f"${book['ask_usd_01pct']/1000:.0f}k asks)"
            + ("" if v else " — balanced"))
    return _sig("book_imbalance", v, note,
                {"imbalance": round(imb, 3), "coinbase_mid": book["mid"]})

# ---------- VWAP reversion ----------
def vwap_reversion_signal(price, vwap):
    if not price or not vwap:
        return _sig("vwap_reversion", None, "no VWAP")
    dev = (price - vwap) / price
    # Fade only when stretched >0.3%; full at 0.8%.
    if abs(dev) <= 0.003:
        v = 0.0
    else:
        v = -clamp((abs(dev) - 0.003) / 0.005) * (1 if dev > 0 else -1)
        v = clamp(v * 0.8)
    note = (f"price {dev*100:+.2f}% vs rolling VWAP"
            + (" — stretched, fade toward VWAP" if v else " — not stretched"))
    return _sig("vwap_reversion", v, note, {"vwap_dev_pct": round(dev * 100, 3)})

# ---------- exhaustion / funding / session ----------
def exhaustion_signal(score):
    if abs(score) >= 0.35:
        return _sig("exhaustion", -clamp(score),
                    f"composite {score:+.2f} is extreme — backtest: extremes "
                    f"mark exhaustion, not strongest calls (shadow flip)",
                    {"flagged": True})
    return _sig("exhaustion", 0.0,
                f"composite {score:+.2f} not extreme", {"flagged": False})

def funding_signal(ctx):
    if not ctx:
        return _sig("funding_extreme", None, "no Hyperliquid funding data")
    f = ctx["funding_1h"]
    if abs(f) < 0.0001:  # 0.01%/h
        return _sig("funding_extreme", 0.0,
                    f"funding {f*100:+.4f}%/h — not extreme",
                    {"funding_1h": f})
    v = clamp(-f / 0.00025)
    return _sig("funding_extreme", v,
                f"funding {f*100:+.4f}%/h extreme — crowded "
                f"{'longs pay, fade down' if f > 0 else 'shorts pay, squeeze fuel'}",
                {"funding_1h": f})

def session_signal(now=None):
    now = now or datetime.now(timezone.utc)
    h = now.hour
    label = ("Asia" if h < 8 else "EU" if h < 13 else
             "US" if h < 21 else "late US/Asia-open")
    return _sig("session", 0.0, f"{label} session ({h:02d}:00 UTC) — "
                "descriptive only, no direction claimed",
                {"session": label, "utc_hour": h})

def prior_candle_fade_signal(candles15, metrics15):
    """Fade prior 15m candle sign, scaled by move size x taker-flow
    intensity (arXiv 2026, 183 pairs OOS: 15m reversal concentrates
    after aggressive taker flow; gross edge ~1.3bp — binary payout is
    the right instrument IF ask hasn't leaned already)."""
    closes = [c["c"] for c in candles15]
    if len(closes) < 2:
        return _sig("prior_candle_fade", None, "not enough candles")
    ret = closes[-1] / closes[-2] - 1
    taker = metrics15.get("taker_buy_ratio", 0.5)
    intensity = 0.5 + abs(taker - 0.5) * 2  # 0.5..1.5
    v = clamp(-ret / 0.003) * 0.7 * intensity
    if abs(ret) < 0.0005:
        v = 0.0
    note = (f"prior 15m candle {ret*100:+.2f}%, taker-buy {taker*100:.0f}% — "
            + ("fade it (reversal concentrates after aggressive flow)"
               if v else "move too small to fade"))
    return _sig("prior_candle_fade", v, note,
                {"prior_ret_pct": round(ret * 100, 3)})

def longshot_veto_signal(kalshi, score):
    """Favorite-longshot bias: cheap contracts (<20c) systematically
    historically overpriced (GWU 2026, 300k+ Kalshi contracts). Shadow
    veto: flag when model-favored side ask is a longshot."""
    if not kalshi or kalshi.get("yes_ask") is None or not kalshi.get("yes_bid"):
        return _sig("longshot_veto", None, "no Kalshi book to judge")
    ask = kalshi["yes_ask"] if score >= 0 else round(1 - kalshi["yes_bid"], 4)
    side = "YES" if score >= 0 else "NO"
    if ask < 0.20:
        return _sig("longshot_veto", 0.0,
                    f"VETO flag: BUY {side} ask {round(100*ask)}c is a "
                    f"longshot (<20c) — crowd overpays for lottery tickets "
                    f"shadow says skip buying here",
                    {"flagged": True, "favored_ask_cents": round(100 * ask)})
    return _sig("longshot_veto", 0.0,
                f"BUY {side} ask {round(100*ask)}c — not a longshot",
                {"flagged": False, "favored_ask_cents": round(100 * ask)})

def fetch_okx_liquidations(coin, timeout=8):
    """Recent filled liquidation orders, OKX public REST (keyless,
    verified 2026-12-26). Event/SIT-OUT flag only: cascades are
    coincident forced flow, not a leading signal."""
    try:
        req = urllib.request.Request(
            "https://www.okx.com/api/v5/public/liquidation-orders"
            f"?instType=SWAP&uly={coin}-USDT&state=filled&limit=20",
            headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
        details = []
        for row in d.get("data", []):
            details += row.get("details", [])
        import time as _t
        now_ms = _t.time() * 1000
        recent = [x for x in details
                  if now_ms - float(x.get("time", 0)) < 15 * 60 * 1000]
        long_liq = sum(float(x.get("sz", 0)) for x in recent
                       if x.get("posSide") == "long")
        short_liq = sum(float(x.get("sz", 0)) for x in recent
                        if x.get("posSide") == "short")
        return {"n_15m": len(recent), "long_liq_sz": long_liq,
                "short_liq_sz": short_liq}
    except Exception:
        return None

def liquidation_signal(liq):
    if liq is None:
        return _sig("liquidation_event", None, "no OKX liquidation data")
    n = liq["n_15m"]
    if n < 10:
        return _sig("liquidation_event", 0.0,
                    f"{n} liquidations last 15m — no cascade",
                    {"n_15m": n})
    # Post-cascade exhaustion hypothesis: heavy long liqs -> bounce fuel
    tot = liq["long_liq_sz"] + liq["short_liq_sz"]
    skew = (liq["long_liq_sz"] - liq["short_liq_sz"]) / tot if tot else 0
    return _sig("liquidation_event", clamp(skew),
                f"CASCADE: {n} liquidations last 15m, "
                f"{'long' if skew > 0 else 'short'}-side heavy — "
                f"volatility flag; shadow fades forced flow",
                {"n_15m": n, "flagged": True})

# Consensus = directional members with at least some evidence. Excluded
# on research grounds (logged, not consensed): crowding_extreme and
# funding_extreme (daily-horizon, sign-unstable), vwap_reversion
# (mechanical tests lose; same phenomenon as %B with worse tailoring).
CONSENSUS_MEMBERS = ("meanrev_fade", "prior_candle_fade", "btc_spillover",
                     "xvenue_gap", "xvenue_mismatch_v2", "book_imbalance")

def shadow_consensus(signals):
    # xvenue_mismatch_v2 supersedes xvenue_gap when present (same
    # phenomenon, better measured) — never double-count both.
    names = [s["name"] for s in signals if s["value"] is not None]
    vals = [s["value"] for s in signals
            if s["name"] in CONSENSUS_MEMBERS and s["value"] is not None
            and not (s["name"] == "xvenue_gap"
                     and "xvenue_mismatch_v2" in names)]
    if not vals:
        return {"value": None, "direction": "none", "n": 0,
                "note": "no shadow data"}
    v = sum(vals) / len(vals)
    return {"value": round(v, 3),
            "direction": "up" if v > 0.05 else "down" if v < -0.05 else "none",
            "n": len(vals),
            "note": f"mean of {len(vals)} directional shadow signals "
                    f"(experimental, not in live score)"}


# ---------- trade model: past-5-window simulator (the maintainer 2026-12-27) ----------
# "model of the trade... game out the 15 min window using the past 5
# windows to predict the future 15mins and have a set time to enter".
# Ridge-logistic on past-5-window features (lag returns, cum5, close
# location, range, volume z, streak/flips, vol regime, %B, RSI, VWAP5
# deviation), trailing-96 vol/volume normalisation. Walk-forward OOS
# 730d (trade_model_backtest.py): 52.2% all windows, AUC 0.531, Brier
# 0.2492; selective |p-.5|>=.05: 56.0% (9.4% of windows). Fade alone
# still stronger per call (54.6%, 16% call rate). Entry sim (BTC 1m
# 180d vs calibrated fair-market proxy): selective edge>=3c EV decays
# after minute 3 (+2.9c min1, +2.0c min3, negative min5+); forced entry
# loses at every minute; naive maker fills adversely selected.
# => plan entry ~minute 3, only if edge>=3c after fees, else SIT OUT.
# Shadow only: never in live score/reliability/edge.
TRADE_MODEL_INTERCEPT = -0.004619
TRADE_MODEL_COEF = [-0.029003, -0.066661, -0.030533, 0.003300, -0.020049, 0.003571, 0.006167, -0.119610, 0.021930, -0.013767, -0.017069, 0.008871, -0.030959, -0.001054, -0.052789, 0.018382, -0.051978, -0.083051, 0.010548, -0.020873]

def _phi_inv(p):
    # Acklam inverse-normal approximation
    p = min(max(p, 1e-6), 1 - 1e-6)
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    if p < 0.02425:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > 1 - 0.02425:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5; r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5]) * q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)

def _completed15(candles15, now_ms=None):
    """Completed 15m candles only (drop the in-progress window)."""
    import time as _time
    now_ms = now_ms if now_ms is not None else _time.time() * 1000
    done = [c for c in candles15 if c.get("t") is not None and c["t"] + 900000 <= now_ms + 5000]
    return done if len(done) >= 100 else candles15[:-1] if len(candles15) > 100 else candles15

def _past5_features(candles15):
    """Shared past-5 feature vector (trade_model_backtest.FEATURES order)
    for ridge trade model + LightGBM challenger. None if <100 completed."""
    done = _completed15(candles15)
    if len(done) < 100:
        return None
    closes = [c["c"] for c in done]
    j = len(done) - 1
    ret_cc = [0.0] + [math.log(closes[i] / closes[i-1]) for i in range(1, len(closes))]
    sigma = max(statistics.pstdev(ret_cc[-96:]), 1e-5)
    lags = [math.log(done[j-k]["c"] / done[j-k]["o"]) for k in range(5)]
    z = [math.tanh(x / sigma) for x in lags]
    cum5 = math.log(done[j]["c"] / done[j-4]["o"])
    cum5z = math.tanh(cum5 / (sigma * math.sqrt(5)))
    clvs = [((c["c"]-c["l"]) - (c["h"]-c["c"])) / (c["h"]-c["l"]) if c["h"] > c["l"] else 0.0
            for c in (done[j-k] for k in range(5))]
    clv_w = 0.40*clvs[0] + 0.25*clvs[1] + 0.15*clvs[2] + 0.10*clvs[3] + 0.10*clvs[4]
    signs = [1 if x > 0 else -1 if x < 0 else 0 for x in lags]
    upcount = sum(1 for s in signs if s > 0)
    streak = 0
    for s in signs:
        if s != 0 and (streak == 0 or (s > 0) == (streak > 0)):
            streak += s
        else:
            break
    flips = sum(1 for k in range(4) if signs[k] * signs[k+1] < 0)
    rv5 = math.sqrt(statistics.mean([x*x for x in ret_cc[-5:]]))
    rv96 = math.sqrt(statistics.mean([x*x for x in ret_cc[-96:]]))
    volreg = math.tanh(math.log(max(rv5, 1e-9) / max(rv96, 1e-9)))
    logqv = [math.log(max(c.get("qv") or (c["v"] * c["c"]), 1e-9)) for c in done]
    lq_mean = statistics.mean(logqv[-96:]); lq_sd = max(statistics.pstdev(logqv[-96:]), 1e-9)
    vz = [(logqv[j-k] - lq_mean) / lq_sd for k in range(5)]
    pctb = bollinger_pctb(closes) or 0.5
    # Wilder RSI on completed closes (mirrors backtest)
    gains = [max(closes[i]-closes[i-1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i-1]-closes[i], 0) for i in range(1, len(closes))]
    ag = statistics.mean(gains[:14]); al = statistics.mean(losses[:14])
    for i in range(14, len(gains)):
        ag = (ag * 13 + gains[i]) / 14; al = (al * 13 + losses[i]) / 14
    rsi_v = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    w5 = done[-5:]
    vwap5 = (sum(((c["h"]+c["l"]+c["c"])/3) * (c.get("qv") or c["v"]*c["c"]) for c in w5)
             / max(sum((c.get("qv") or c["v"]*c["c"]) for c in w5), 1e-9))
    feat = [z[0], z[1], z[2], z[3], z[4], cum5z, clv_w, clvs[0] * abs(z[0]),
            math.tanh((math.log(done[j]["h"]/max(done[j]["l"],1e-12)) / sigma - 1.5) / 1.5),
            math.tanh(vz[0]/2), math.tanh(statistics.mean(vz)/2),
            (upcount - 2.5) / 2.5, max(-3, min(3, streak)) / 3, (flips - 2) / 2,
            volreg * (-cum5z), volreg,
            max(-1.5, min(1.5, (pctb - 0.5) * 2)), (rsi_v - 50) / 50,
            math.tanh(math.log(done[j]["c"] / vwap5) / sigma),
            z[0] * math.tanh(vz[0]/2)]
    return {"feat": feat, "done": done, "sigma": sigma, "w5": w5}

def trade_model_signal(price, candles15, kalshi, minutes_left, fee_cents_fn=None):
    pf = _past5_features(candles15)
    if pf is None:
        return _sig("trade_model_5w", None, "not enough completed candles for past-5 model")
    feat, done, sigma, w5 = pf["feat"], pf["done"], pf["sigma"], pf["w5"]
    logit = TRADE_MODEL_INTERCEPT + sum(b * x for b, x in zip(TRADE_MODEL_COEF, feat))
    p_up = 1 / (1 + math.exp(-logit))
    drift_bp = 10000 * sigma * _phi_inv(p_up)
    past5 = [{"t": int(c["t"] // 1000), "o": c["o"], "h": c["h"], "l": c["l"], "c": c["c"],
              "ret_pct": round(100 * (c["c"]/c["o"] - 1), 3)} for c in w5]
    extra = {"p_up": round(p_up, 4), "past5": past5,
             "sigma15_bp": round(10000 * sigma, 1), "drift_bp": round(drift_bp, 1),
             "entry_minute_rec": 3}
    # Settlement fair with model drift + entry recommendation
    strike = (kalshi or {}).get("floor_strike")
    vol_min = har_parkinson_vol_per_min(done) or realized_vol_per_min(done)
    minute_now = None if minutes_left is None else max(0.0, 15 - minutes_left)
    extra["minute_now"] = None if minute_now is None else round(minute_now, 1)
    action, why = "SIT OUT", "no strike/time/book to judge entry"
    if price and strike and vol_min and minutes_left is not None and minutes_left > 0:
        t_eff = max(minutes_left - 2/3, 0.05) if minutes_left > 1 else max(minutes_left**3/3, 0.01)
        sd = math.sqrt(vol_min**2 * t_eff + BASIS_SD**2)
        mu_left = sigma * _phi_inv(p_up) * minutes_left / 15
        p_settle = _phi((math.log(price/strike) + mu_left) / sd)
        side = "YES" if p_settle >= 0.5 else "NO"
        fair_c = 100 * (p_settle if side == "YES" else 1 - p_settle)
        extra.update({"p_settle_up": round(p_settle, 4), "fair_cents": round(fair_c, 1),
                      "edge_side": side, "vol_bp_per_min": round(10000*vol_min, 2)})
        sane = bool(kalshi and kalshi.get("yes_bid") and kalshi.get("yes_ask")
                    and 0 < kalshi["yes_bid"] < kalshi["yes_ask"] < 1
                    and 100*(kalshi["yes_ask"]-kalshi["yes_bid"]) <= 20)
        if sane and fee_cents_fn:
            ask = kalshi["yes_ask"] if side == "YES" else round(1 - kalshi["yes_bid"], 4)
            edge = fair_c - 100*ask - fee_cents_fn(ask)
            extra.update({"ask_cents": round(100*ask, 1), "edge_cents": round(edge, 2)})
            selective = abs(p_up - 0.5) >= 0.05
            if minute_now > 10:
                action, why = "SIT OUT", f"minute {minute_now:.0f} — too late, settlement is mostly distance-to-strike now; wait for next window"
            elif minute_now < 2:
                action, why = "WAIT", "window just opened — plan entry ~minute 3 if the selective setup holds"
            elif minute_now <= 5 and selective:
                action = "ENTER NOW"
                why = f"minute {minute_now:.0f} in the planned ~minute-3 zone, selective setup P(up) {p_up*100:.0f}% — BUY {side} (paper-test, you tap)"
            elif minute_now < 3:
                action, why = "WAIT", f"P(up) {p_up*100:.0f}% not selective yet (|P-50|>=5pts) — recheck at ~minute 3"
            elif minute_now <= 5:
                action, why = "WAIT", f"P(up) {p_up*100:.0f}% under the selective bar — final recheck by minute 5, else SIT OUT"
            else:
                action, why = "SIT OUT", f"minute {minute_now:.0f} — entry window passed; wait for next window"
        elif not sane:
            action, why = "WAIT", "Kalshi book listing/thin — plan entry ~minute 3 once a sane book forms"
    extra["entry_action"] = action
    extra["entry_why"] = why
    note = (f"past-5 model P(up) {p_up*100:.1f}% (drift {drift_bp:+.1f}bp, vol {10000*sigma:.0f}bp/15m); "
            f"{action} — {why} (shadow, 52.2% OOS, selective 56%)")
    return _sig("trade_model_5w", 2 * p_up - 1, note, extra)



# ---------- LightGBM challenger: AI second voice on past-5 (2026-12-27) ----------
# the maintainer: AI complements our algo, does not replace it. Shallow
# LightGBM (depth2, 100 trees, strong reg) on the SAME past-5 features
# as the ridge trade model, walk-forward OOS 730d same folds
# (lgbm_challenger_backtest.py): acc 52.27% vs ridge 52.17%, Brier
# 0.24915 vs 0.24923, AUC 0.5330 vs 0.5313, selective |p-.5|>=.05
# 56.1% (9.0%) vs ridge 56.0% (9.4%); 50/50 blend selective 56.4%.
# Marginal - variance control matters more than model class at this
# signal size. Ships as shadow second voice: agreement with ridge =
# confidence display, disagreement = caution. NOT in consensus/score.
# Trees exported to nested arrays [feature,threshold,left,right] /
# [leaf]; pure traversal, zero runtime deps, Worker mirror identical.
LGBM_5W_TREES = [[18,-0.152582,[16,-0.852831,[0.00172],[-0.005121]],[16,0.58463,[-0.009881],[-0.015766]]],[18,-0.054602,[16,-0.799188,[0.009203],[0.002669]],[17,0.134366,[-0.001224],[-0.007305]]],[6,-0.096298,[17,-0.115825,[0.008016],[0.001651]],[16,0.562004,[-0.001],[-0.007214]]],[0,-0.293205,[18,-0.890068,[0.010887],[0.003335]],[18,0.474451,[-0.000249],[-0.00613]]],[18,-0.161763,[7,-0.155809,[0.006753],[0.001562]],[17,0.131762,[-0.000994],[-0.006085]]],[18,-0.161763,[17,-0.200698,[0.007385],[0.002009]],[17,0.134366,[-0.000889],[-0.005881]]],[18,0.082272,[18,-0.854829,[0.008056],[0.001921]],[7,0.000736,[-2.6e-05],[-0.005011]]],[18,-0.373435,[18,-0.910169,[0.009003],[0.003179]],[18,0.491816,[-0.00037],[-0.005164]]],[0,-0.301521,[1,-0.108047,[0.007065],[0.001687]],[16,0.494799,[-0.000446],[-0.005845]]],[7,-0.010862,[17,-0.141541,[0.006614],[0.001189]],[16,0.577014,[-0.000986],[-0.006778]]],[6,0.009945,[17,-0.115825,[0.005385],[0.000805]],[17,0.175919,[-0.001484],[-0.006201]]],[0,-0.277985,[18,-0.854829,[0.007626],[0.002048]],[18,0.474451,[-0.000134],[-0.004264]]],[7,-0.009127,[17,-0.115825,[0.005524],[0.001021]],[17,0.116633,[-0.000468],[-0.005537]]],[16,-0.03681,[18,-0.819208,[0.006064],[0.001414]],[12,0.5,[-0.000943],[-0.005393]]],[7,0.002399,[17,-0.115825,[0.004918],[0.000669]],[16,0.58463,[-0.001065],[-0.005648]]],[18,0.491816,[12,-0.833333,[0.005951],[0.000687]],[17,0.201684,[-0.001929],[-0.0063]]],[7,-0.040884,[18,-0.890068,[0.007359],[0.001658]],[17,0.134366,[-0.000695],[-0.004394]]],[7,-0.079928,[1,-0.154815,[0.005524],[0.001204]],[17,-0.194241,[0.002584],[-0.002372]]],[18,0.082272,[17,-0.214529,[0.004835],[0.000838]],[17,0.134366,[-0.00076],[-0.004234]]],[7,-0.040884,[18,-0.773798,[0.005547],[0.001204]],[1,-0.051696,[4.3e-05],[-0.003622]]],[18,-0.496516,[12,-0.5,[0.004467],[0.001068]],[18,0.623015,[-0.000235],[-0.003703]]],[12,0.5,[12,-0.833333,[0.004734],[0.000393]],[7,0.11908,[-0.001154],[-0.005134]]],[7,0.009022,[17,-0.115825,[0.003776],[0.000466]],[16,0.15839,[2.4e-05],[-0.003933]]],[7,-0.155809,[18,-0.890068,[0.006502],[0.001726]],[18,0.646835,[-9.4e-05],[-0.003421]]],[7,0.026482,[17,-0.200698,[0.004198],[0.000606]],[17,0.134366,[-0.000672],[-0.004448]]],[16,0.272273,[17,-0.232752,[0.003412],[0.000515]],[0,0.479283,[-0.0008],[-0.004085]]],[16,0.562004,[7,-0.150208,[0.002767],[-0.000103]],[12,-0.5,[0.006311],[-0.003406]]],[17,-0.200698,[10,0.484136,[0.004364],[-0.001179]],[12,-0.5,[0.002298],[-0.001409]]],[7,-0.009127,[12,-0.833333,[0.004532],[0.000879]],[17,0.185256,[-0.00062],[-0.004058]]],[1,-0.139254,[7,-0.191938,[0.004862],[0.000736]],[7,0.101179,[-9.8e-05],[-0.003944]]],[17,-0.197425,[10,0.492264,[0.004035],[-0.000995]],[12,-0.5,[0.002003],[-0.001255]]],[0,-0.301521,[12,-0.833333,[0.004815],[0.001094]],[17,0.175919,[-0.000212],[-0.003195]]],[18,0.491816,[16,-0.788997,[0.003421],[0.000344]],[17,0.201684,[-0.000835],[-0.003963]]],[17,-0.098707,[10,0.476069,[0.002664],[-0.002196]],[7,0.059259,[8.9e-05],[-0.002226]]],[17,-0.093705,[10,0.476069,[0.002271],[-0.001544]],[7,0.059259,[0.000202],[-0.002233]]],[1,-0.147433,[7,-0.224241,[0.004265],[0.000646]],[7,0.133026,[-0.000104],[-0.002899]]],[7,-0.124948,[18,-0.923605,[0.005034],[0.000919]],[1,-0.147433,[0.000319],[-0.001932]]],[17,-0.200698,[10,0.41625,[0.003434],[-0.000576]],[1,-0.147433,[0.000666],[-0.001488]]],[0,-0.388243,[12,-0.833333,[0.004355],[0.000866]],[1,-0.139254,[0.000474],[-0.001614]]],[7,-0.155809,[1,-0.154815,[0.003045],[0.000618]],[1,-0.170876,[0.000305],[-0.001584]]],[16,-0.627094,[15,-0.670922,[0.007055],[0.00164]],[17,0.201684,[-0.00013],[-0.002142]]],[0,-0.301521,[12,-0.833333,[0.003863],[0.000757]],[17,0.205136,[-0.000116],[-0.002763]]],[17,-0.115825,[10,0.492264,[0.00208],[-0.001862]],[3,0.994668,[-0.000718],[0.010495]]],[7,0.026482,[16,-0.627094,[0.002447],[0.000366]],[1,-0.076193,[0.000266],[-0.00242]]],[17,-0.115825,[10,0.476069,[0.002028],[-0.001729]],[12,0.833333,[-0.000249],[-0.002969]]],[7,0.065484,[8,0.710342,[0.000538],[0.004447]],[1,-0.147433,[0.00013],[-0.002257]]],[4,-0.303067,[13,-0.0,[-0.000772],[0.001843]],[12,-0.5,[0.001168],[-0.001213]]],[12,-0.833333,[0,-0.925859,[0.00777],[0.001888]],[3,0.998496,[-0.000242],[0.011684]]],[17,-0.200698,[10,0.484136,[0.002461],[-0.000978]],[3,-0.077152,[-0.001531],[0.00018]]],[17,-0.200698,[10,0.484136,[0.002331],[-0.001269]],[3,-0.247488,[-0.001582],[0.000256]]],[1,-0.147433,[7,-0.267611,[0.003099],[0.000506]],[16,0.494799,[5.7e-05],[-0.002126]]],[12,0.833333,[12,-0.833333,[0.001921],[-0.000152]],[7,-0.005655,[0.002376],[-0.003423]]],[16,0.200324,[3,-0.528171,[-0.000779],[0.001299]],[3,0.994668,[-0.001071],[0.008025]]],[0,-0.63986,[12,-0.833333,[0.003859],[0.001013]],[3,0.994668,[-0.000392],[0.008656]]],[1,-0.147433,[15,-0.840255,[0.007905],[0.000879]],[17,0.19826,[-0.000122],[-0.002333]]],[1,-0.147433,[7,0.482536,[0.001198],[-0.001459]],[7,0.101179,[-1.4e-05],[-0.002195]]],[1,-0.178582,[2,0.202455,[0.001864],[-0.000151]],[7,0.101179,[5.1e-05],[-0.002205]]],[17,-0.200698,[10,0.492264,[0.002309],[-0.001537]],[3,0.994668,[-0.00042],[0.00877]]],[17,0.19826,[2,0.326603,[0.000811],[-0.000656]],[10,0.636892,[-0.001955],[0.003468]]],[7,-0.155809,[19,0.244075,[0.001751],[-0.001178]],[3,0.998496,[-0.000449],[0.011834]]],[7,0.33679,[10,0.850555,[0.000254],[0.01156]],[1,-0.869,[0.001894],[-0.001866]]],[16,-0.03681,[10,-0.128894,[0.001964],[-7.5e-05]],[3,0.994668,[-0.000864],[0.007608]]],[7,-0.274925,[4,-0.679916,[0.004165],[0.001019]],[3,0.994668,[-0.000524],[0.007882]]],[1,-0.139254,[7,0.492081,[0.001236],[-0.001268]],[7,0.09707,[7.3e-05],[-0.001807]]],[18,-0.923605,[7,-0.134942,[0.003953],[-0.0027]],[3,-0.363888,[-0.001413],[0.000297]]],[17,-0.141541,[10,0.484136,[0.001609],[-0.001902]],[1,0.998681,[-0.000596],[0.010528]]],[5,0.521031,[3,-0.363888,[-0.000499],[0.000841]],[3,0.998496,[-0.001324],[0.009172]]],[17,-0.256893,[1,0.880137,[0.001923],[-0.007839]],[3,-0.208476,[-0.001106],[0.000189]]],[4,0.100087,[3,-0.363888,[-0.000328],[0.001214]],[19,0.478869,[-0.000438],[-0.004787]]],[4,-0.475207,[3,-0.464996,[-0.001152],[0.001578]],[1,-0.38866,[0.000681],[-0.000959]]],[4,-0.342042,[1,-0.892932,[0.00456],[0.000642]],[1,-0.147433,[0.000465],[-0.001081]]],[7,0.065484,[14,-0.560423,[0.006957],[0.000353]],[17,0.241744,[-0.000216],[-0.002597]]],[1,-0.068367,[6,0.191115,[0.000183],[0.002091]],[14,-0.609364,[0.005392],[-0.000804]]],[7,-0.267611,[3,0.467102,[0.001798],[-0.000539]],[3,0.998496,[-0.000414],[0.011003]]],[7,-0.124948,[15,-0.840255,[0.009006],[0.000715]],[14,0.222807,[-0.000146],[-0.002081]]],[7,-0.282358,[4,-0.97675,[0.009039],[0.00108]],[3,0.994668,[-0.000203],[0.007386]]],[18,-0.923605,[9,-0.291187,[-0.007086],[0.002439]],[4,0.934883,[-0.000127],[-0.003047]]],[16,-0.820307,[6,-0.096298,[0.002516],[-0.000755]],[4,0.926766,[-0.000145],[-0.002545]]],[7,-0.155809,[3,0.467102,[0.001551],[-0.000515]],[3,0.998496,[-0.000255],[0.011662]]],[18,-0.923605,[8,0.483413,[-0.000101],[0.004678]],[9,-0.06837,[0.000502],[-0.000754]]],[16,1.090234,[7,-0.267611,[0.001149],[-9.9e-05]],[3,0.958084,[-0.003676],[0.006293]]],[17,-0.256893,[3,0.895169,[0.001712],[-0.009307]],[3,-0.480997,[-0.001313],[0.000118]]],[12,0.833333,[3,-0.394692,[-0.000708],[0.000653]],[6,0.273638,[0.00092],[-0.003022]]],[17,-0.270139,[10,0.468382,[0.002413],[-0.001336]],[3,-0.208476,[-0.001119],[0.00024]]],[11,0.8,[0,0.998925,[5.7e-05],[-0.008189]],[19,-0.064985,[-0.010081],[-0.001707]]],[4,-0.303067,[6,-0.358827,[-0.001228],[0.001221]],[10,0.761428,[-0.000435],[0.005463]]],[2,0.998583,[16,1.138628,[0.000128],[-0.003053]],[0.009082]],[1,0.998681,[11,0.8,[5.6e-05],[-0.003575]],[0.008238]],[6,0.728325,[7,0.482536,[0.00019],[-0.001249]],[0.00717]],[4,-0.342042,[16,-1.122981,[0.004972],[0.000517]],[2,0.249789,[-1.3e-05],[-0.001217]]],[8,-0.574252,[4,0.495342,[-0.00123],[-0.007895]],[4,0.956741,[0.00022],[-0.002171]]],[14,-0.663583,[7,0.522344,[0.010718],[-0.006053]],[5,0.635159,[0.00017],[-0.001087]]],[16,1.401853,[14,-0.663583,[0.006614],[3.4e-05]],[9,0.864537,[-0.007649],[0.000831]]],[17,0.57177,[4,0.934883,[8e-06],[-0.002879]],[0,0.936371,[0.010111],[-0.000749]]],[1,-0.147433,[9,-0.06837,[0.0013],[-5.6e-05]],[8,-0.454625,[-0.002271],[-5e-05]]],[1,0.998681,[9,0.491521,[0.000319],[-0.001082]],[0.008148]],[19,-0.875647,[-0.007041],[17,-0.200698,[0.000869],[-0.000274]]],[8,0.986397,[10,0.850555,[-2.1e-05],[0.007906]],[1,0.318879,[-0.009638],[0.003128]]],[17,0.57177,[17,0.201684,[0.000217],[-0.001085]],[0,0.7807,[0.011176],[-0.000604]]],[2,0.998583,[1,-0.209007,[0.000558],[-0.000325]],[0.007282]]]

def _lgbm_p_up(feat):
    raw = 0.0
    for tree in LGBM_5W_TREES:
        node = tree
        while len(node) > 1:
            node = node[2] if feat[node[0]] <= node[1] else node[3]
        raw += node[0]
    return 1 / (1 + math.exp(-raw))

def lgbm_signal(candles15, ridge_p_up=None):
    pf = _past5_features(candles15)
    if pf is None:
        return _sig("lgbm_5w", None, "not enough completed candles for LightGBM past-5")
    p_up = _lgbm_p_up(pf["feat"])
    agree = None
    if ridge_p_up is not None and abs(ridge_p_up - 0.5) > 0.01 and abs(p_up - 0.5) > 0.01:
        agree = (p_up > 0.5) == (ridge_p_up > 0.5)
    blend = None if ridge_p_up is None else round(0.5 * p_up + 0.5 * ridge_p_up, 4)
    verdict = ("AGREES with ridge trade model - confidence +" if agree
               else "DISAGREES with ridge trade model - caution flag"
               if agree is False else "no clear agreement")
    note = (f"LightGBM second voice P(up) {p_up*100:.1f}%"
            + (f", blend {blend*100:.1f}%" if blend is not None else "")
            + f"; {verdict}. Complement only - zero score weight "
              f"(OOS Brier 0.24915 vs ridge 0.24923, marginal).")
    return _sig("lgbm_5w", 2 * p_up - 1, note,
                {"p_up": round(p_up, 4), "blend_p_up": blend,
                 "agree_ridge": agree, "model": "lightgbm_d2_l7_100"})


# ---------- AllAboutAI market-anchored correction (2026-12-27) ----------
# the maintainer: "integrate the all about ai prediction into our algo".
# Method credited to AllAboutAI-YT/kalshi-btc15-ml-experiment (MIT):
# leakage-safe features, offset logistic on market logit, 50% shrink
# back to market, purge/lockbox/day-clustered CI discipline.
# Clean-room reimplementation (allaboutai_backtest.py): pooled 8
# coins, minute-3 entry, proxy-mid backtest (no historical Kalshi
# book cached) — paper-forward vs REAL mid is the honest test.
# Shadow second voice: zero score weight until >=200 decided paper
# windows, accuracy bar. Not in consensus.
ALLABOUTAI_INTERCEPT = -0.078390
ALLABOUTAI_COEF = [-0.041822, -0.048039, 0.033398, 0.045772, 0.033352, -0.062799, -0.079370, -0.115143, 0.067027, -0.035386, 0.006758, -0.002663, -0.054805, 0.004428, -0.107595, -0.056088, -0.121681, -0.119576, -0.036457, -0.005033, -0.144721, 0.066907, -0.862632]
assert len(ALLABOUTAI_COEF) == 23, len(ALLABOUTAI_COEF)  # audit 2026-12-28: was *23 (529, zip-truncated)
ALLABOUTAI_SHRINK = 0.5

def allaboutai_signal(price, candles15, kalshi, minutes_left,
                      blend_p_up=None, fee_cents_fn=None):
    pf = _past5_features(candles15)
    mid = (kalshi or {}).get("yes_mid")
    strike = (kalshi or {}).get("floor_strike")
    if pf is None or mid is None or not (0 < mid < 1):
        return _sig("allaboutai_correction", None,
                    "need past-5 candles + Kalshi mid for market-anchored correction")
    if not price or not strike or minutes_left is None or minutes_left <= 0:
        return _sig("allaboutai_correction", None,
                    "need price/strike/time for settlement distance")
    vol_min = pf["sigma"] / math.sqrt(15)
    t_eff = max(minutes_left - 2/3, 0.05) if minutes_left > 1 else max(minutes_left**3/3, 0.01)
    sd = math.sqrt(vol_min**2 * t_eff + BASIS_SD**2)
    dist_z = math.log(price/strike) / sd
    feat = list(pf["feat"]) + [max(-3, min(3, dist_z)),
                               min(abs(dist_z), 3)/3,
                               max(-1, min(1, dist_z)) * pf["feat"][15]]
    delta = ALLABOUTAI_INTERCEPT + sum(b*x for b, x in zip(ALLABOUTAI_COEF, feat))
    logit_mid = math.log(mid/(1-mid))
    p_up = 1/(1+math.exp(-(logit_mid + ALLABOUTAI_SHRINK*delta)))
    corr_c = 100*(p_up-mid)
    agree = None
    if blend_p_up is not None and abs(corr_c) >= 1 and abs(blend_p_up-0.5) > 0.01:
        agree = (corr_c > 0) == (blend_p_up > 0.5)
    spread_c = None
    if kalshi.get("yes_ask") is not None and kalshi.get("yes_bid") is not None:
        spread_c = round(100*(kalshi["yes_ask"]-kalshi["yes_bid"]), 1)
    verdict = ("AGREES with ridge+LightGBM blend - confidence +" if agree
               else "DISAGREES with blend - caution flag" if agree is False
               else "correction too small to judge agreement")
    note = (f"AllAboutAI market-anchored: Kalshi mid {100*mid:.0f}c "
            f"{corr_c:+.1f}c correction -> P(up) {100*p_up:.1f}%; {verdict}. "
            f"Shadow 2nd voice, zero score weight (their lockbox CI crossed "
            f"zero; paper log vs real mid decides).")
    return _sig("allaboutai_correction", clamp(corr_c/10), note,
                {"p_up": round(p_up, 4), "market_mid": mid,
                 "correction_cents": round(corr_c, 2),
                 "agree_blend": agree, "spread_cents": spread_c,
                 "dist_bp": round(10000*math.log(price/strike), 1),
                 "model": "allaboutai_offset_ridge_pooled8"})


# ---------- AI-ENHANCED blend (the maintainer educated guess, 2026-12-27) ----------
# "it's proven itself can you just make an educated guess if we added
# its output into our algo. Use the ai ... to produce usable info
# from all the social media info and feed it to our algorithm"
# Educated-guess blend, weights sized by evidence strength:
#   logit(P_enh) = logit(Kalshi mid)
#     + AllAboutAI correction (already 50%-shrunk; market anchor is
#       the strongest prior — their lockbox + our proxy backtest)
#     + 0.20 * logit(ridge+LightGBM blend P(up))
#       (selective 56.4% OOS but same past-5 features as correction
#        => discounted for double-counting)
#     + social tilt 0.15 * CryptoBERT score (-1..1)
#       (stance != returns, sub-cost evidence => smallest weight;
#        x1.3 unusual-buzz spike + keyword agreement, x0.5 when AI
#        disagrees with keywords or fights the core call)
# Total delta capped +-1.2 logit. Core call/reliability UNCHANGED:
# this is how we test the maintainer's guess without betting the core on
# it. Paper-logged head-to-head vs core/market/AllAboutAI alone;
# promotion accuracy bar >=200 decided.
ENH_W_BLEND = 0.20  # backtest: w=0.2 best logloss; 0.35 neutral-negative vs AA alone
ENH_W_SOCIAL = 0.15

def ai_enhanced_signal(aa_sig, blend_p_up, ai_sig=None, buzz_level=None,
                       core_call=None, kalshi=None, fee_cents_fn=None):
    if not aa_sig or aa_sig.get("p_up") is None or aa_sig.get("market_mid") is None:
        return _sig("ai_enhanced", None,
                    "need AllAboutAI correction + Kalshi mid for AI-enhanced blend")
    mid, p_aa = aa_sig["market_mid"], aa_sig["p_up"]
    logit_mid = math.log(mid/(1-mid))
    delta = math.log(p_aa/(1-p_aa)) - logit_mid
    blend_term = 0.0
    if blend_p_up is not None and 0 < blend_p_up < 1:
        blend_term = ENH_W_BLEND * math.log(blend_p_up/(1-blend_p_up))
    tilt, tilt_note = 0.0, "no CryptoBERT read (Python scan only)"
    if ai_sig and ai_sig.get("value") is not None:
        tilt = ENH_W_SOCIAL * ai_sig["value"]
        mult = 1.0
        if ai_sig.get("agree_keyword") is False:
            mult *= 0.5
        if ai_sig.get("agree_call") is False:
            mult *= 0.5
        if buzz_level == "spike" and ai_sig.get("agree_keyword"):
            mult *= 1.3
        elif buzz_level == "watch" and ai_sig.get("agree_keyword"):
            mult *= 1.15
        tilt *= mult
        tilt_note = (f"CryptoBERT tilt {tilt:+.3f} logit "
                     f"(score {ai_sig['value']:+.2f} x{mult:.2f} buzz/agreement)")
    total = max(-1.2, min(1.2, delta + blend_term + tilt))
    p_up = 1/(1+math.exp(-(logit_mid + total)))
    corr_c = 100*(p_up-mid)
    agree_core = None
    if core_call in ("BUY UP", "BUY DOWN") and abs(corr_c) >= 1:
        agree_core = (corr_c > 0) == (core_call == "BUY UP")
    extra = {"p_up": round(p_up, 4), "market_mid": mid,
             "correction_cents": round(corr_c, 2),
             "aa_correction_cents": aa_sig.get("correction_cents"),
             "blend_p_up": blend_p_up, "social_tilt": round(tilt, 4),
             "agree_core": agree_core, "model": "ai_enhanced_v1_educated"}
    edge_note = ""
    if kalshi and fee_cents_fn and kalshi.get("yes_ask") is not None and kalshi.get("yes_bid"):
        yes_ask, no_ask = kalshi["yes_ask"], round(1-kalshi["yes_bid"], 4)
        side = "YES" if p_up >= 0.5 else "NO"
        ask = yes_ask if side == "YES" else no_ask
        edge = 100*(p_up if side == "YES" else 1-p_up) - 100*(mid if side == "YES" else 1-mid)
        extra.update({"edge_cents": round(edge, 2), "edge_side": side,
                      "ask_cents": round(100*ask, 1)})
        edge_note = f"; model vs market {edge:+.1f}pts on {side}"
    verdict = ("AGREES with core call" if agree_core
               else "DISAGREES with core call - caution" if agree_core is False
               else "no core call to agree with")
    note = (f"AI-ENHANCED P(up) {100*p_up:.1f}% (mid {100*mid:.0f}c "
            f"{corr_c:+.1f}c: AllAboutAI {aa_sig.get('correction_cents')}c + "
            f"blend term {blend_term:+.3f} + {tilt_note}); {verdict}{edge_note}. "
            f"Educated-guess blend, core call unchanged, paper-logged "
            f"head-to-head (accuracy bar: >=200 decided, significantly >50%, beat-the-mid).")
    return _sig("ai_enhanced", clamp(corr_c/10), note, extra)


def shift_watch_signal(signals, core_call, funding_1h):
    """⚡ SHIFT WATCH (the maintainer, 2026-12-28): against-crowd temporary
    momentum-shift UP setup — core is NOT calling BUY UP (trend/crowd
    bearish or undecided) but reversal voices say this 15m window may
    flip up. Paper-log investigation 2026-12-28 (731 graded windows,
    core-not-UP subset): ai_enhanced correction >=+2c & fade>0 caught
    42/70 = 60.0% UP (+14.45c/contract at logged ask+fee);
    fade>0 & funding<0 caught 28/45 = 62.2%; BOTH
    together 19/27 = 70.4%. Down-mirror FAILED on the
    same sample (42.0% / 35.3%), so this flag is UP-only until
    evidence says otherwise. Shadow only, zero scoring weight;
    promotion accuracy bar >=200 flagged, significantly >50%. Sample is
    one bearish stretch — in-sample candidate, paper-forward judges."""
    by_name = {s["name"]: s for s in signals}
    fade = (by_name.get("meanrev_fade") or {}).get("value")
    enh = by_name.get("ai_enhanced") or {}
    enh_corr = enh.get("correction_cents")
    if core_call == "BUY UP":
        return _sig("shift_watch", 0.0,
                    "core already BUY UP — not an against-crowd shift",
                    {"flagged": False, "tier": None})
    cond_enh = enh_corr is not None and enh_corr >= 2 and (fade or 0) > 0
    cond_fund = (fade or 0) > 0 and funding_1h is not None and funding_1h < 0
    if cond_enh and cond_fund:
        tier, value = "strong", 1.0
    elif cond_enh or cond_fund:
        tier, value = "watch", 0.6
    else:
        return _sig("shift_watch", 0.0,
                    f"no shift setup (fade {fade}, AI-enhanced correction "
                    f"{enh_corr}c, funding {funding_1h})",
                    {"flagged": False, "tier": None})
    why = []
    if cond_enh:
        why.append(f"AI-enhanced +{enh_corr:.1f}c vs market with fade "
                   f"{fade:+.2f} (oversold, crowd bearish)")
    if cond_fund:
        why.append(f"fade {fade:+.2f} with negative funding "
                   f"{funding_1h:+.4f}%/h (shorts paying)")
    return _sig("shift_watch", value,
                f"⚡ SHIFT WATCH ({tier}): against-crowd UP-reversal "
                f"setup while core says {core_call} — " + "; ".join(why)
                + ". Shadow only, paper-logged; bar >=200 flagged "
                  "windows, accuracy significantly >50%.",
                {"flagged": True, "tier": tier})


# ---------- Reddit/sources refinement shadows (2026-12-29) ----------
# REDDIT_REFINEMENT_RESEARCH.md. All zero scoring weight, pre-registered
# rules, promotion accuracy bar >=200 decided in-subset,
# significantly >50% + beat-the-mid (the maintainer 2026-12-29). Do not tune thresholds on paper rows.

def _adx14(candles, period=14):
    """Wilder ADX on completed candles; None if insufficient."""
    n = len(candles)
    if n < 2 * period + 2:
        return None
    tr = [0.0]*n; pdm = [0.0]*n; mdm = [0.0]*n
    for i in range(1, n):
        h, l = candles[i]["h"], candles[i]["l"]
        ph, pl, pc = candles[i-1]["h"], candles[i-1]["l"], candles[i-1]["c"]
        tr[i] = max(h-l, abs(h-pc), abs(l-pc))
        up, dn = h-ph, pl-l
        pdm[i] = up if up > dn and up > 0 else 0.0
        mdm[i] = dn if dn > up and dn > 0 else 0.0
    str_ = sum(tr[1:period+1]); sp = sum(pdm[1:period+1]); sm = sum(mdm[1:period+1])
    adx = None; dxs = []
    for i in range(period+1, n):
        str_ = str_ - str_/period + tr[i]
        sp = sp - sp/period + pdm[i]; sm = sm - sm/period + mdm[i]
        if str_ == 0:
            dx = 0.0
        else:
            pdi, mdi = 100*sp/str_, 100*sm/str_
            dx = 100*abs(pdi-mdi)/(pdi+mdi) if pdi+mdi > 0 else 0.0
        dxs.append(dx)
        if len(dxs) == period:
            adx = sum(dxs)/period
        elif len(dxs) > period:
            adx = adx + (dx-adx)/period
    return adx

def regime_fade_v2_signal(candles15):
    """Completed-candle fade (target-aligned: last completed extreme
    predicts CURRENT window) gated by regime. 730d backtest 2026-12-29
    (8 coins, Binance 15m, next-candle grading): fade extreme 55.2%
    n=59,715; quiet-ATR 55.7% n=18,558; quiet+ADX<25 55.6% n=13,334;
    first extreme 55.5% vs 2nd consecutive 54.8%; ADX alone weak
    (ranging 55.3 / trending 54.9); variance-ratio did NOT sort.
    Pre-registered flag: extreme AND first-extreme AND (quiet OR
    ADX<25). Direction accuracy only in backtest; paper grades c/ct."""
    done = _completed15(candles15)
    if len(done) < 220:
        return _sig("regime_fade_v2", None, "not enough completed candles")
    closes = [c["c"] for c in done]
    pctb = bollinger_pctb(closes)
    if pctb is None:
        return _sig("regime_fade_v2", None, "no Bollinger %B")
    v_dir = 1 if pctb < 0 else -1 if pctb > 1 else 0
    adx = _adx14(done)
    series = atr_pct_series(done)
    atr_ratio = (series[-1] / statistics.mean(series[-200:])
                 if len(series) >= 30 and statistics.mean(series[-200:]) else None)
    quiet = atr_ratio is not None and atr_ratio < 0.8
    moves = [abs(closes[j]-closes[j-1]) for j in range(len(closes)-20, len(closes))]
    er = abs(closes[-1]-closes[-21]) / sum(moves) if sum(moves) > 0 else 0.0
    prev_pctb = bollinger_pctb(closes[:-1])
    first = prev_pctb is not None and not (
        (v_dir > 0 and prev_pctb < 0) or (v_dir < 0 and prev_pctb > 1))
    last = done[-1]
    close_pos = ((last["c"]-last["l"]) / (last["h"]-last["l"])
                 if last["h"] > last["l"] else 0.5)
    extra = {"pctb": round(pctb, 3), "adx": round(adx, 1) if adx else None,
             "atr_ratio": round(atr_ratio, 2) if atr_ratio else None,
             "flagged": False, "tier": None}
    if v_dir == 0:
        return _sig("regime_fade_v2", 0.0,
                    f"completed %B {pctb:.2f} inside bands — no fade v2 setup",
                    extra)
    gated = bool(first and (quiet or (adx is not None and adx < 25)))
    extra.update({"flagged": gated,
                  "tier": "gated" if gated else "ungated"})
    val = 0.9 * v_dir if gated else 0.2 * v_dir
    note = (f"fade v2 {'UP' if v_dir>0 else 'DOWN'}: completed %B {pctb:.2f}, "
            f"{'first' if first else '2nd+'} extreme, ADX "
            f"{adx:.0f}" if adx else "fade v2: ADX n/a")
    note += (f", ATR ratio {atr_ratio:.2f}" if atr_ratio else "")
    note += (f", ER {er:.2f}, close-pos {close_pos:.2f} — "
             + ("REGIME GATE PASS (shadow)" if gated
                else "gate fail, logged ungated for comparison"))
    return _sig("regime_fade_v2", val, note, extra)

def sign_gate_signal(score, kalshi, fee_cents_fn=None):
    """Sign-agree vs sign-flip gate (community evidence 2026-12-29:
    stale-quote/favorite-side 50-80c won, model sign-flip underdog
    buys lost; edge >15c = winner's curse). Logs whether core side
    agrees with market favorite, ask bucket, vig burden, edge.
    Flagged = |score|>=0.22 AND sign-agree AND ask 50-80c AND
    edge<=15c AND spread<=3c. Value = core direction if flagged."""
    if not kalshi or kalshi.get("yes_ask") is None or not kalshi.get("yes_bid"):
        return _sig("sign_gate", None, "no Kalshi book to judge sign gate")
    up = score > 0
    ask = kalshi["yes_ask"] if up else round(1 - kalshi["yes_bid"], 4)
    mid = (kalshi["yes_ask"] + kalshi["yes_bid"]) / 2
    favorite_up = mid >= 0.5
    sign_agree = up == favorite_up
    spread_c = 100 * (kalshi["yes_ask"] - kalshi["yes_bid"])
    p_model = 1 / (1 + math.exp(-0.95 * score))
    p_side = p_model if up else 1 - p_model
    fee = fee_cents_fn(ask) if fee_cents_fn else 0.0
    edge_c = 100 * p_side - 100 * ask - fee
    vig_c = (100 * ask - 100 * (mid if up else 1 - mid)) + fee
    bucket = ("<20" if ask < 0.20 else "20-50" if ask < 0.50 else
              "50-60" if ask < 0.60 else "60-70" if ask < 0.70 else
              "70-80" if ask <= 0.80 else "80+")
    flagged = bool(abs(score) >= 0.22 and sign_agree
                   and 0.50 <= ask <= 0.80 and edge_c <= 15
                   and spread_c <= 3)
    extra = {"flagged": flagged, "tier": "sign_agree" if sign_agree else "sign_flip",
             "ask_cents": round(100 * ask, 1), "edge_cents": round(edge_c, 2),
             "spread_cents": round(spread_c, 1)}
    val = (0.9 if up else -0.9) if flagged else 0.0
    note = (f"{'SIGN-AGREE' if sign_agree else 'SIGN-FLIP'}: core "
            f"{'UP' if up else 'DOWN'} ask {100*ask:.0f}c bucket {bucket}, "
            f"model-vs-market {edge_c:+.1f}pts, spread {spread_c:.0f}c"
            + (" — gate PASS (shadow)" if flagged else " — no gate flag")
            + ("; EDGE>15c winner's-curse veto" if edge_c > 15 else "")
            + ("; LONGSHOT <20c veto zone" if ask < 0.20 else ""))
    return _sig("sign_gate", val, note, extra)

def shrink_to_mid_signal(enh_sig, kalshi, fee_cents_fn=None, w=0.5):
    """Shrinkage-to-mid (forecast-combination discipline): p_final =
    sigmoid(logit(mid) + w*(logit(p_enh)-logit(mid))), w=0.5 fixed
    pre-registered. Edge vs ask+fee; grader Briers vs mid + raw enh.
    If optimal w~0 in paper, AI-enhanced adds nothing beyond mid."""
    if not enh_sig or enh_sig.get("p_up") is None or not kalshi \
            or kalshi.get("yes_ask") is None or not kalshi.get("yes_bid"):
        return _sig("shrink_to_mid", None, "no AI-enhanced p / Kalshi book")
    mid = min(max((kalshi["yes_ask"] + kalshi["yes_bid"]) / 2, 0.01), 0.99)
    p = min(max(enh_sig["p_up"], 0.01), 0.99)
    logit = lambda x: math.log(x / (1 - x))
    p_final = 1 / (1 + math.exp(-(logit(mid) + w * (logit(p) - logit(mid)))))
    up = p_final >= 0.5
    ask = kalshi["yes_ask"] if up else round(1 - kalshi["yes_bid"], 4)
    fee = fee_cents_fn(ask) if fee_cents_fn else 0.0
    edge_c = 100 * (p_final if up else 1 - p_final) - 100 * ask - fee
    extra = {"p_up": round(p_final, 4), "market_mid": round(mid, 4),
             "edge_cents": round(edge_c, 2),
             "edge_side": "YES" if up else "NO",
             "flagged": bool(edge_c >= 3), "tier": "w0.5"}
    return _sig("shrink_to_mid", clamp((p_final - mid) * 10),
                f"shrink w=0.5: AI-enh {100*p:.0f}% -> {100*p_final:.0f}% "
                f"vs mid {100*mid:.0f}%, model-vs-market {edge_c:+.1f}pts "
                f"(shadow; grader Briers vs mid)", extra)

# ---------- named-project idea shadows (2026-12-27, clean-room) ----------
# the maintainer asked to check AllAboutAI-YT, SiddhaBasu, Julian-dev28,
# PublicDotCom, strawberryai-lab/berry-predictor. No code copied
# (most have no LICENSE file; see AI_PROJECTS_RESEARCH.md). Two
# standard-formula hypotheses reimplemented as shadow:
#  taker_flow_divergence — aggressive taker flow vs price direction
#    (berry-predictor / SiddhaBasu kalshi-bot feature idea).
#  late_favorite — buy the 80-90c favorite in final 2m baseline
#    (PublicDotCom 15m bot default + AllAboutAI convergence scalping;
#    both sources' own evidence says likely fee-eaten — falsifiable).
def taker_flow_signal(candles15):
    done = _completed15(candles15)
    rows = [c for c in done[-3:] if c.get("taker_buy_qv") is not None
            and c.get("qv")]
    if len(rows) < 3:
        return _sig("taker_flow_divergence", None,
                    "no taker-flow data (Coinbase candles in app; "
                    "Binance taker volume in Python scan)")
    ratios = [c["taker_buy_qv"] / c["qv"] for c in rows]
    ratio = sum(c["taker_buy_qv"] for c in rows) / sum(c["qv"] for c in rows)
    slope = ratios[-1] - ratios[0]
    price_ret = rows[-1]["c"] / rows[0]["o"] - 1
    flow_dir = 1 if ratio > 0.52 else -1 if ratio < 0.48 else 0
    divergence = bool(flow_dir and price_ret
                      and (flow_dir > 0) != (price_ret > 0))
    v = clamp((ratio - 0.5) * 4 + slope)
    if divergence:
        v = clamp(v * 1.25)
    note = (f"taker-buy {ratio*100:.0f}% of volume last 3 windows "
            f"(slope {slope*100:+.0f}pp), price {price_ret*100:+.2f}% — "
            + ("FLOW/PRICE DIVERGENCE: aggressive flow fights price, "
               "shadow leans with flow" if divergence
               else "flow and price aligned" if flow_dir
               else "flow balanced, no lean")
            + " (shadow hypothesis, unproven)")
    return _sig("taker_flow_divergence", v, note,
                {"taker_ratio": round(ratio, 3),
                 "taker_slope_pp": round(slope * 100, 1),
                 "divergence": divergence})

def late_favorite_signal(kalshi, minutes_left, fee_cents_fn=None):
    if not kalshi or kalshi.get("yes_ask") is None or not kalshi.get("yes_bid") \
            or minutes_left is None:
        return _sig("late_favorite", None, "no Kalshi book/time to judge")
    yes_ask, no_ask = kalshi["yes_ask"], round(1 - kalshi["yes_bid"], 4)
    side, ask = ("YES", yes_ask) if yes_ask >= no_ask else ("NO", no_ask)
    if minutes_left > 2 or not (0.80 <= ask <= 0.90):
        return _sig("late_favorite", 0.0,
                    f"favorite BUY {side} {round(100*ask)}c, "
                    f"{minutes_left:.1f}m left — outside 80-90c/final-2m "
                    f"baseline zone, no call",
                    {"fav_ask_cents": round(100 * ask), "flagged": False})
    fee = fee_cents_fn(ask) if fee_cents_fn else 0.0
    breakeven = 100 * ask + fee
    v = 0.8 if side == "YES" else -0.8
    note = (f"LATE FAVORITE baseline: BUY {side} {round(100*ask)}c with "
            f"{minutes_left:.1f}m left; breakeven win rate "
            f"{breakeven:.1f}% after est. fees — shadow grades whether "
            f"convergence beats that bar (sources suggest fee-eaten)")
    return _sig("late_favorite", v, note,
                {"fav_ask_cents": round(100 * ask), "flagged": True,
                 "breakeven_pct": round(breakeven, 1)})

def compute_shadow(coin, candles15, metrics15, score, kalshi, polymarket,
                   ls_entry, hl_ctx, btc_candles15, book, fee_cents_fn,
                   minutes_left, rti=None, venues=None,
                   eth_candles15=None, buzz_z=None, stale_sec=None):
    """All shadow signals for one coin. Pure except caller-supplied
    book/ls data. Settlement price prefers Coinbase USD mid (closer to
    BRTI) over Binance USDT last."""
    price = metrics15["price"]
    settle_price, source = price, "Binance USDT last"
    if book and book.get("mid"):
        settle_price, source = book["mid"], "Coinbase USD mid"
    strike = (kalshi or {}).get("floor_strike")
    signals = [
        settlement_signal(settle_price, strike,
                          realized_vol_per_min(candles15), minutes_left,
                          kalshi=kalshi, fee_cents_fn=fee_cents_fn,
                          price_source=source),
        meanrev_signal(candles15, metrics15.get("rsi")),
        vol_regime_signal(candles15),
        crowding_signal(ls_entry),
        spillover_signal(coin, btc_candles15),
        xvenue_signal(kalshi, polymarket),
        xvenue_mismatch_signal(kalshi, venues, minutes_left),
        book_signal(book),
        vwap_reversion_signal(price, metrics15.get("vwap")),
        exhaustion_signal(score),
        funding_signal(hl_ctx),
        prior_candle_fade_signal(candles15, metrics15),
        longshot_veto_signal(kalshi, score),
        session_signal(),
    ]
    # Deep-dive additions (RESEARCH_DEEP_DIVE.md): shadow only.
    har_sig = settlement_har_signal(settle_price, strike, candles15,
                                    minutes_left, kalshi=kalshi,
                                    fee_cents_fn=fee_cents_fn,
                                    price_source=source)
    signals.append(har_sig)
    signals.append(calibration_shrink_signal(
        har_sig.get("p_settle_up"), kalshi, fee_cents_fn))
    signals.append(fade_clv_signal(candles15))
    signals.append(tie_rounding_signal(coin, settle_price,
                                       realized_vol_per_min(candles15),
                                       minutes_left))
    signals.append(spread_lifecycle_signal(kalshi, minutes_left))
    signals.append(rti_dispersion_signal(rti, strike))
    tm_sig = trade_model_signal(settle_price, candles15, kalshi,
                                minutes_left, fee_cents_fn)
    signals.append(tm_sig)
    lg_sig = lgbm_signal(candles15, tm_sig.get("p_up"))
    signals.append(lg_sig)
    signals.append(allaboutai_signal(settle_price, candles15, kalshi,
                                     minutes_left, lg_sig.get("blend_p_up"),
                                     fee_cents_fn))
    signals.append(taker_flow_signal(candles15))
    signals.append(late_favorite_signal(kalshi, minutes_left, fee_cents_fn))
    signals.append(regime_fade_v2_signal(candles15))
    signals.append(sign_gate_signal(score, kalshi, fee_cents_fn))
    signals.append(settle_v1_signal(har_sig, kalshi, rti, minutes_left))
    # FANGWIRE 2.0 Part B: regime + 4 strategies + selector + cross-asset
    # (regime_strategies.py). Shadow only, NOT in CONSENSUS_MEMBERS,
    # zero scoring weight; failure-isolated inside shadow_signal.
    try:
        import regime_strategies
        signals.append(regime_strategies.shadow_signal(
            coin, candles15, btc_candles15=btc_candles15,
            eth_candles15=eth_candles15,
            funding_1h=(hl_ctx or {}).get("funding_1h"),
            buzz_z=buzz_z, kalshi=kalshi, stale_sec=stale_sec))
    except Exception as e:
        signals.append(_sig("regime_selector", None,
                            f"regime/strategy shadow unavailable: {e}"[:160]))
    return {"signals": signals, "consensus": shadow_consensus(signals)}

def compact_for_log(shadow):
    """Small dict for paper_log.jsonl: value per signal + key extras."""
    out = {}
    for s in shadow["signals"]:
        out[s["name"]] = s["value"]
        for k in ("p_settle_up", "settle_edge_cents", "settle_edge_side",
                  "dist_bp", "minutes_left", "regime", "atr_ratio",
                  "gap_cents", "mismatch_cents", "consensus_up",
                  "n_venues", "quality", "dispersion_cents",
                  "pctb", "p_cal", "kalshi_mid", "edge_cents",
                  "clv", "tie_bias_pp", "spread_cents", "dispersion_bp",
                  "flagged", "p_up", "fair_cents", "ask_cents",
                  "entry_action", "entry_minute_rec", "minute_now",
                  "drift_bp", "sigma15_bp", "word", "n_posts", "n_authors",
                  "n_stream_only", "mean_conf", "model", "agree_keyword",
                  "agree_call", "blend_p_up", "agree_ridge", "taker_ratio",
                  "taker_slope_pp", "divergence", "fav_ask_cents",
                  "breakeven_pct", "correction_cents",
                  "agree_blend", "market_mid", "aa_correction_cents", "strength",
                  "social_tilt", "agree_core", "tier", "edge_side",
                  "entry_minute", "entry_state", "entry_at",
                  "window_close", "adx", "confidence", "n_venues",
                  # FANGWIRE 2.0 Part B regime_selector compact fields
                  # Chart Intelligence compact fields
                  "pattern", "pattern_state", "pattern_confidence",
                  "trend", "confluence", "formations",
                  "regime_p", "regime_runner", "transitioning", "strategy",
                  "mom_prob", "mom_p_up", "mr_prob", "mr_p_up",
                  "bo_prob", "bo_p_up", "bo_triggered", "no_trade_p",
                  "spillover", "corr_btc", "beta_btc", "lag_corr",
                  "rel_mom16_z", "atr_ratio", "autocorr",
                  # ChartScanAI realtime strategy plan (2026-12-29)
                  "plan_state", "setup_type", "entry_ref",
                  "target_level", "inval_level"):
            if k in s:
                out[f"{s['name']}.{k}"] = s[k]
    out["consensus"] = shadow["consensus"]["value"]
    return out

# ---------- deep-dive additions (2026-12-26, RESEARCH_DEEP_DIVE.md) ----------
def har_parkinson_vol_per_min(candles15):
    """HAR15 (RV 1h/6h/24h from 15m returns) blended 50/50 in variance
    with Parkinson-16 range vol. Backtest (deep_backtest.py, BTC 1m
    180d): Brier min5 test 0.1966 vs current estimator 0.1991;
    min10 0.1359 vs 0.1372. Shadow v2 only; v1 kept for comparison."""
    closes = [c["c"] for c in candles15]
    if len(closes) < 97:
        return None
    rets = [math.log(closes[i] / closes[i-1]) for i in range(1, len(closes))]
    def rvpm(r): return sum(x * x for x in r) / len(r) / 15
    har_var = 0.5 * rvpm(rets[-4:]) + 0.3 * rvpm(rets[-24:]) + 0.2 * rvpm(rets[-96:])
    pk = []
    for c in candles15[-16:]:
        if c["l"] > 0:
            pk.append(math.log(c["h"] / c["l"]) ** 2 / (4 * math.log(2)))
    if not pk:
        return max(math.sqrt(har_var), 0.00005)
    park_var = statistics.mean(pk) / 15
    return max(math.sqrt(0.5 * har_var + 0.5 * park_var), 0.00005)

def settlement_har_signal(price, strike, candles15, minutes_left,
                          kalshi=None, fee_cents_fn=None, price_source="proxy"):
    """Settlement prob v2: HAR/Parkinson vol + exact TWAP variance
    sigma^2*(tau-40s) for tau>60s (60s averaging window), collapsing
    faster inside final minute. Shadow; graded on Brier vs v1 + market."""
    vol = har_parkinson_vol_per_min(candles15)
    if not price or not strike or not vol or minutes_left is None or minutes_left <= 0:
        return _sig("settlement_prob_har", None,
                    "no strike/vol/time — cannot model settlement (HAR v2)")
    if minutes_left > 1.0:
        t_eff = max(minutes_left - 2 / 3, 0.05)
    else:
        t_eff = max(minutes_left ** 3 / 3.0, 0.01)
    var = vol ** 2 * t_eff + BASIS_SD ** 2
    p_up = _phi(math.log(price / strike) / math.sqrt(var))
    dist_bp = 10000 * math.log(price / strike)
    extra = {"p_settle_up": round(p_up, 4), "strike": strike,
             "dist_bp": round(dist_bp, 1), "minutes_left": round(minutes_left, 1),
             "vol_bp_per_min": round(10000 * vol, 2), "price_source": price_source}
    note = (f"HAR/Parkinson vol {10000*vol:.1f}bp/min, TWAP variance — "
            f"P(settle up) {p_up*100:.0f}% (shadow v2, Brier-graded vs v1)")
    if kalshi and fee_cents_fn and kalshi.get("yes_ask") is not None and kalshi.get("yes_bid"):
        _mid = kalshi.get("yes_mid") or (kalshi["yes_bid"] + kalshi["yes_ask"]) / 2
        yes_edge = 100 * p_up - 100 * _mid
        no_edge = 100 * (1 - p_up) - 100 * (1 - _mid)
        side = "YES" if p_up >= 0.5 else "NO"
        edge = yes_edge if side == "YES" else no_edge
        extra.update({"settle_edge_cents": round(edge, 2), "settle_edge_side": side})
        note += f"; edge {edge:+.1f}c on BUY {side} after est. fees"
    return _sig("settlement_prob_har", 2 * p_up - 1, note, extra)

def calibration_shrink_signal(p_model, kalshi, fee_cents_fn=None, w=0.5):
    """Shrink model p toward Kalshi mid (crypto calibration slope ~1.0
    at <1h: do not extremize; practitioner models repeatedly lose to
    naive mid). w=0.5 placeholder until paper log fits w OOS.
    Graded on Brier vs market mid itself — beating 50% is meaningless."""
    if p_model is None or not kalshi or kalshi.get("yes_mid") is None:
        return _sig("calibration_shrink", None, "need model p + Kalshi mid")
    mid = kalshi["yes_mid"]
    p_cal = w * p_model + (1 - w) * mid
    extra = {"p_cal": round(p_cal, 4), "p_model": round(p_model, 4),
             "kalshi_mid": mid, "w": w}
    note = (f"model {p_model*100:.0f}% shrunk w={w} toward Kalshi mid "
            f"{mid*100:.0f}% -> {p_cal*100:.0f}% (shadow; Brier vs market)")
    if fee_cents_fn and kalshi.get("yes_ask") is not None and kalshi.get("yes_bid"):
        yes_ask, no_ask = kalshi["yes_ask"], round(1 - kalshi["yes_bid"], 4)
        yes_edge = 100 * p_cal - (100 * yes_ask + fee_cents_fn(yes_ask))
        no_edge = 100 * (1 - p_cal) - (100 * no_ask + fee_cents_fn(no_ask))
        side = "YES" if p_cal >= 0.5 else "NO"
        edge = yes_edge if side == "YES" else no_edge
        extra.update({"edge_cents": round(edge, 2), "edge_side": side})
        note += f"; shrunk edge {edge:+.1f}c on BUY {side} after est. fees"
    return _sig("calibration_shrink", 2 * p_cal - 1, note, extra)

def fade_clv_signal(candles15):
    """Fade %B extreme only when close-location value aligns (close
    near high while fading down / near low fading up). 730d: aligned
    CLV>0.6 fade 56.2% train / 56.5% test vs 55.4/54.9 all fade;
    quiet+CLV 58.7% test (screened — magnitude is an upper bound)."""
    closes = [c["c"] for c in candles15]
    pctb = bollinger_pctb(closes)
    if pctb is None or not candles15:
        return _sig("fade_clv", None, "not enough candles")
    c = candles15[-1]
    clv = ((c["c"] - c["l"]) - (c["h"] - c["c"])) / (c["h"] - c["l"]) if c["h"] > c["l"] else 0
    pred = -1 if pctb > 1 else 1 if pctb < 0 else 0
    if not pred:
        return _sig("fade_clv", 0.0, f"%B {pctb:.2f} inside bands — no fade",
                    {"clv": round(clv, 3)})
    aligned = -pred * clv
    v = pred * clamp((aligned - 0.2) / 0.6) if aligned > 0.2 else 0.0
    note = (f"%B {pctb:.2f} extreme, CLV {clv:+.2f} "
            + ("aligned — fade with close-location confirmation" if v
               else "not aligned — fade unconfirmed, shadow sits out"))
    return _sig("fade_clv", v, note, {"clv": round(clv, 3), "pctb": round(pctb, 3)})

def tie_rounding_signal(coin, price, vol_per_min, minutes_left):
    """Tie/rounding YES bias: settlement avg rounded (2dp in rules
    text; some sources 4dp) and ties settle YES. Bucket/price is
    ~1bp for XRP, negligible BTC. Bias pp approx half-bucket density.
    Mechanism certain, magnitude unmeasured — shadow log only."""
    if not price or not vol_per_min or not minutes_left or minutes_left <= 0:
        return _sig("tie_rounding", None, "need price/vol/time")
    bucket = 0.01  # 2dp rounding per rules_secondary
    sd_price = price * vol_per_min * math.sqrt(max(minutes_left, 0.1))
    if sd_price <= 0:
        return _sig("tie_rounding", None, "zero vol")
    bias_pp = 100 * 0.5 * bucket / (math.sqrt(2 * math.pi) * sd_price)
    note = (f"rounding bucket {10000*bucket/price:.2f}bp of price; est. tie-YES "
            f"bias +{bias_pp:.3f}pp (shadow, unmeasured; largest XRP/NEAR)")
    return _sig("tie_rounding", clamp(bias_pp / 0.5) * 0.2, note,
                {"tie_bias_pp": round(bias_pp, 4)})

def spread_lifecycle_signal(kalshi, minutes_left):
    """Spread widens minute 1 (~2.2c) and final minute (~6.3c), tight
    minutes 2-9 (~1.7c) per vendor BTC sample. Gate: required edge
    must clear spread; flag wide-book windows. Shadow veto only."""
    if not kalshi or kalshi.get("yes_ask") is None or kalshi.get("yes_bid") is None \
            or minutes_left is None:
        return _sig("spread_lifecycle", None, "no Kalshi book/time")
    spread_c = 100 * (kalshi["yes_ask"] - kalshi["yes_bid"])
    minute = 15 - minutes_left
    expected = 2.2 if minute < 1 else 6.3 if minute >= 14 else 1.75
    wide = spread_c > max(3.0, 1.8 * expected)
    note = (f"spread {spread_c:.1f}c at minute {minute:.0f} (typical ~{expected:.1f}c)"
            + (" — WIDE book, shadow gate: demand extra edge / skip" if wide
               else " — normal book"))
    return _sig("spread_lifecycle", 0.0, note,
                {"spread_cents": round(spread_c, 1), "flagged": bool(wide)})

def fetch_rti_proxy(coin, timeout=8):
    """Synthetic RTI proxy: median spot across BRTI-constituent-like
    venues (Coinbase/Kraken/Bitstamp/Gemini public tickers, keyless,
    verified 2026-12-26) + cross-venue dispersion bp. Binance is NOT
    a BRTI constituent — single-venue reads flip close settlements."""
    venues = {}
    def _get(url):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    try:
        d = _get(f"https://api.exchange.coinbase.com/products/{coin}-USD/ticker")
        venues["coinbase"] = (float(d["bid"]) + float(d["ask"])) / 2
    except Exception: pass
    try:
        pair = "XBTUSD" if coin == "BTC" else f"{coin}USD"
        d = _get(f"https://api.kraken.com/0/public/Ticker?pair={pair}")
        v = next(iter(d["result"].values()))
        venues["kraken"] = (float(v["b"][0]) + float(v["a"][0])) / 2
    except Exception: pass
    try:
        d = _get(f"https://www.bitstamp.net/api/v2/ticker/{coin.lower()}usd/")
        venues["bitstamp"] = (float(d["bid"]) + float(d["ask"])) / 2
    except Exception: pass
    try:
        d = _get(f"https://api.gemini.com/v1/pubticker/{coin.lower()}usd")
        venues["gemini"] = (float(d["bid"]) + float(d["ask"])) / 2
    except Exception: pass
    if len(venues) < 2:
        return None
    vals = sorted(venues.values())
    med = statistics.median(vals)
    disp_bp = 10000 * (vals[-1] - vals[0]) / med if med else 0
    return {"median": med, "venues": venues, "dispersion_bp": disp_bp}

def rti_dispersion_signal(rti, strike=None):
    if not rti:
        return _sig("rti_dispersion", None, "need >=2 constituent venues")
    disp = rti["dispersion_bp"]
    wide = disp > 3.5
    note = (f"RTI proxy median {rti['median']:.4g} across "
            f"{len(rti['venues'])} venues, dispersion {disp:.1f}bp"
            + (" — venues disagree >3.5bp, shadow gate: settlement basis "
               "unreliable, skip close calls" if wide else " — venues agree"))
    return _sig("rti_dispersion", 0.0, note,
                {"dispersion_bp": round(disp, 2), "flagged": bool(wide),
                 "rti_median": rti["median"]})

def settle_v1_signal(har_sig, kalshi, rti, minutes_left):
    """settle-v1 shadow (external proposal via the maintainer 2026-12-29):
    P(finish above strike) = 0.75*Kalshi mid + 0.25*settlement model
    (HAR p_settle_up). Starting-guess weights; parts logged separately
    for refit. Spot basis = multi-exchange median (BRTI estimate, not
    BRTI; no Kalshi API key). Continuous minute 8-15 version lives in
    settle_predictor.py. Zero scoring weight; accuracy-only."""
    p_model = (har_sig or {}).get("p_settle_up")
    if p_model is None or not kalshi or kalshi.get("yes_mid") is None:
        return _sig("settle_v1", None, "need settlement model p + Kalshi mid")
    mid = kalshi["yes_mid"]
    p_up = 0.75 * mid + 0.25 * p_model
    conf = max(p_up, 1 - p_up)
    extra = {"p_up": round(p_up, 4), "p_model": round(p_model, 4),
             "market_mid": round(mid, 4), "confidence": round(conf, 4),
             "flagged": bool(conf >= 0.65),
             "tier": "65+" if conf >= 0.65 else "below65",
             "n_venues": len(rti["venues"]) if rti else 0,
             "dispersion_bp": round(rti["dispersion_bp"], 2) if rti else None,
             "minutes_left": round(minutes_left, 1) if minutes_left else None}
    return _sig("settle_v1", 2 * p_up - 1,
                f"settle-v1: 0.75*mid {100*mid:.0f}% + 0.25*model "
                f"{100*p_model:.0f}% = P(up) {100*p_up:.0f}% "
                f"({'CALL ' + ('UP' if p_up >= 0.5 else 'DOWN') if conf >= 0.65 else 'no call <65%'}) "
                f"(shadow, BRTI estimate not BRTI)", extra)
