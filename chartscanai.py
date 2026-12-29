"""ChartScanAI combo scoring — Python mirror of the app JS (csScore).

the maintainer (2026-12-28): ChartScanAI alerts must be paper-logged and
graded for accuracy alongside the core. The scan computes this on 5m
candles each paper scan and logs it as shadow signal `chartscanai`;
the grader reports hit rate by direction/tier. Client alerts in the app use
the identical logic plus live taker flow (flow_share), which the scan
cannot see — parity is tested with flow_share=None on both sides
(test_chartscanai.py). Zero scoring weight; setup strength, not a
proven win %. See CHARTSCANAI.md.
"""
import math
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# Display market only (the maintainer 2026-12-29: accuracy of UP/DOWN
# resolution only; no fee framing). Core Kalshi paper logging/
# grading unchanged.
MARKETS = {
    "kalshi": {"label": "Kalshi 15m", "short": "Kalshi", "binary": True},
    "polymarket": {"label": "Polymarket (global)", "short": "Polymarket",
                   "binary": True},
    "polymarket_us": {"label": "Polymarket US", "short": "Polymarket US",
                      "binary": True},
    "limitless": {"label": "Limitless", "short": "Limitless",
                  "binary": True},
    "spot_perp": {"label": "Spot / Perp", "short": "Spot/Perp",
                  "binary": False},
}


def market_action_word(direction, market="kalshi"):
    if market == "kalshi":
        return "BUY YES" if direction == "UP" else "BUY NO"
    if market == "spot_perp":
        return "LONG" if direction == "UP" else "SHORT"
    return "BUY UP" if direction == "UP" else "BUY DOWN"


ENTRY_MINUTE = 3          # planned entry: start of minute 3
ENTRY_ZONE = (2, 5)       # ENTER NOW zone, elapsed minutes 2..5
ENTER_STRENGTH = 55       # ENTER zone needs setup strength >= 55
LATE_STRENGTH = 75        # late entry only on a top-tier setup


def _fmt_ct(epoch):
    return datetime.fromtimestamp(epoch, ZoneInfo("America/Chicago")).strftime(
        "%-I:%M %p CT")


def _fmt_countdown(sec):
    sec = max(0, math.ceil(sec))
    m, s = divmod(sec, 60)
    return f"{m}m {s:02d}s" if m else f"{s}s"


def entry_timing(now=None, strength=None, market="kalshi"):
    """Exact 15m-window entry instruction (mirror of JS csEntryTiming).

    Windows align to quarter hours; minute = elapsed whole minutes
    (minute 3 starts 3:00 after the window opens). Entry research:
    plan minute 3, ENTER minutes 2-5 only with setup strength
    >= 55, late minutes 6-9 only with strength >= 75, sit out
    minutes 10-14. `now` may be epoch seconds or aware datetime.
    """
    if now is None:
        epoch = time.time()
    elif isinstance(now, datetime):
        epoch = now.timestamp()
    else:
        epoch = float(now)
    start = math.floor(epoch / 900) * 900
    close = start + 900
    elapsed = epoch - start
    minute = int(elapsed // 60)
    entry_at = start + ENTRY_MINUTE * 60
    next_entry_at = close + ENTRY_MINUTE * 60
    zone_end = start + 6 * 60  # minute 5 ends here
    mkt = MARKETS.get(market, MARKETS["kalshi"])
    if not mkt["binary"]:
        return {"minute": minute, "state": "CONTINUOUS",
                "action": "ENTER NOW", "entry_minute": ENTRY_MINUTE,
                "entry_at": int(epoch), "next_entry_at": int(close + 180),
                "window_start": int(start), "window_close": int(close),
                "seconds_to_entry": 0,
                "seconds_to_close": max(0, round(close - epoch)),
                "market": mkt["label"],
                "text": ("ENTER NOW — Spot/Perp is continuous, no 15m "
                         f"contract window: enter on setup confirmation "
                         f"(minute {minute} of 15 is chart context only) "
                         "· invalidation is your exit")}
    if minute < 2:
        state, action = "WAIT", "WAIT"
        text = (f"WAIT — ENTER at minute 3 ({_fmt_ct(entry_at)}) — "
                f"in {_fmt_countdown(entry_at - epoch)} · entry zone "
                f"opens minute 2 ({_fmt_ct(start + 120)}) · window "
                f"closes {_fmt_ct(close)}")
        seconds_to_entry = entry_at - epoch
    elif minute <= 5:
        state = "ENTER NOW"
        if strength is not None and strength < ENTER_STRENGTH:
            action = "WAIT"
            text = (f"WAIT — minute {minute} of 15, but setup strength "
                    f"{strength}/100 is under the {ENTER_STRENGTH} bar; "
                    f"recheck by minute 5 "
                    f"(zone ends {_fmt_ct(zone_end)}, in "
                    f"{_fmt_countdown(zone_end - epoch)}) · window "
                    f"closes {_fmt_ct(close)}")
        else:
            action = "ENTER NOW"
            cond = ("" if strength is not None else
                    f" only if setup strength ≥{ENTER_STRENGTH}")
            planned = (f"planned minute 3 at {_fmt_ct(entry_at)} in "
                       f"{_fmt_countdown(entry_at - epoch)} · "
                       if minute == 2 else
                       "planned entry minute · " if minute == 3 else "")
            text = (f"ENTER NOW{cond} — minute {minute} of 15 · "
                    f"{planned}last entry minute is minute 5, zone "
                    f"ends {_fmt_ct(zone_end)} in "
                    f"{_fmt_countdown(zone_end - epoch)} · window "
                    f"closes {_fmt_ct(close)}")
        seconds_to_entry = 0
    elif minute <= 9:
        state = "LATE"
        if strength is not None and strength >= LATE_STRENGTH:
            action = "ENTER NOW"
            text = (f"LATE — ENTER NOW only because setup strength "
                    f"{strength}/100 clears the {LATE_STRENGTH} late bar "
                    f"— minute {minute} of 15 "
                    f"· window closes {_fmt_ct(close)} in "
                    f"{_fmt_countdown(close - epoch)}")
            seconds_to_entry = 0
        else:
            action = "SIT OUT"
            why = (f"setup strength {strength}/100 is under the "
                   f"{LATE_STRENGTH} late bar"
                   if strength is not None else
                   f"only enter late on setup strength ≥{LATE_STRENGTH}")
            text = (f"LATE — SIT OUT this window — minute {minute} "
                    f"of 15 · {why} · WAIT for next window, ENTER "
                    f"minute 3 ({_fmt_ct(next_entry_at)}) in "
                    f"{_fmt_countdown(next_entry_at - epoch)} if "
                    f"setup holds")
            seconds_to_entry = next_entry_at - epoch
    else:
        state, action = "TOO LATE", "SIT OUT"
        text = (f"TOO LATE — SIT OUT — minute {minute} of 15 · "
                f"WAIT for next window, ENTER minute 3 "
                f"({_fmt_ct(next_entry_at)}) in "
                f"{_fmt_countdown(next_entry_at - epoch)} if setup "
                f"holds · this window closes {_fmt_ct(close)}")
        seconds_to_entry = next_entry_at - epoch
    return {"minute": minute, "state": state, "action": action,
            "entry_minute": ENTRY_MINUTE, "entry_at": int(entry_at),
            "next_entry_at": int(next_entry_at),
            "window_start": int(start), "window_close": int(close),
            "seconds_to_entry": max(0, round(seconds_to_entry)),
            "seconds_to_close": max(0, round(close - epoch)),
            "market": mkt["label"],
            "text": text}



def ema(vals, n):
    k = 2 / (n + 1)
    out, e = [], vals[0]
    for i, v in enumerate(vals):
        e = v * k + e * (1 - k) if i else v
        out.append(e)
    return out


def rsi(closes, n=14):
    """EMA-smoothed RSI (alpha=1/n, seeded 0) — matches app JS exactly.
    Not Wilder's SMA-seeded variant; documented in CHARTSCANAI.md."""
    out = [50.0] * len(closes)
    g = l = 0.0
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
        out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def sma(vals, n):
    out, s = [], 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def macd(closes):
    f, s = ema(closes, 12), ema(closes, 26)
    line = [a - b for a, b in zip(f, s)]
    sig = ema(line, 9)
    return line, sig, [a - b for a, b in zip(line, sig)]


def bollinger(closes, n=20, mult=2):
    mid = sma(closes, n)
    out = []
    for i, c in enumerate(closes):
        if mid[i] is None:
            out.append(None)
            continue
        w = closes[i - n + 1:i + 1]
        m = mid[i]
        sd = math.sqrt(sum((x - m) ** 2 for x in w) / n) or 1e-12
        out.append({"mid": m, "upper": m + mult * sd,
                    "lower": m - mult * sd,
                    "pctB": (c - (m - mult * sd)) / (2 * mult * sd)})
    return out


def vwap(candles, n=96):
    w = candles[-n:]
    pv = sum((k["h"] + k["l"] + k["c"]) / 3 * (k.get("v") or 0) for k in w)
    v = sum(k.get("v") or 0 for k in w)
    return pv / v if v > 0 else (w[-1]["c"] if w else None)


def atr(candles, n=14):
    if len(candles) < 2:
        return None
    vals = []
    for i in range(max(1, len(candles) - n), len(candles)):
        k, p = candles[i], candles[i - 1]
        vals.append(max(k["h"] - k["l"], abs(k["h"] - p["c"]),
                        abs(k["l"] - p["c"])))
    return sum(vals) / len(vals) if vals else None



def regime_strategy(ind, direction, against, strength):
    """FANGWIRE 2.0 Part C simplified regime/strategy tag.

    Mirror of app JS csRegimeStrategy. Display/logging only; never
    changes score, strength, entry timing, or flagged status.
    """
    mom = ind.get("mom1h") or 0
    rsi_v = ind.get("rsi", 50)
    pb = ind.get("pctB", 0.5)
    dev = ind.get("dev") or 0
    vol_z = ind.get("vol_z") or 0
    stretched_up = rsi_v >= 68 or pb >= 0.9 or dev >= 0.5
    stretched_down = rsi_v <= 32 or pb <= 0.1 or dev <= -0.5
    trending = abs(mom) >= 0.6
    if trending and vol_z > 1.5:
        regime = "volatile_trend_up" if mom > 0 else "volatile_trend_down"
        regime_label = "Volatile uptrend" if mom > 0 else "Volatile downtrend"
    elif trending:
        regime = "trending_up" if mom > 0 else "trending_down"
        regime_label = "Trending up" if mom > 0 else "Trending down"
    elif stretched_up:
        regime, regime_label = "stretched_up", "Stretched up (range)"
    elif stretched_down:
        regime, regime_label = "stretched_down", "Stretched down (range)"
    elif abs(mom) < 0.15 and vol_z < -0.5:
        regime, regime_label = "quiet_range", "Quiet range"
    else:
        regime, regime_label = "mixed_range", "Mixed range"
    if not direction or strength < 35:
        strategy, strategy_label = "sit_out", "Sit out / no edge"
    elif against:
        strategy, strategy_label = "shift", "Against-the-crowd shift"
    elif (direction == "UP" and stretched_down) or \
            (direction == "DOWN" and stretched_up):
        strategy, strategy_label = "fade", "Mean-reversion fade"
    else:
        strategy, strategy_label = "momentum", "Momentum continuation"
    return {"regime": regime, "regime_label": regime_label,
            "strategy": strategy, "strategy_label": strategy_label}


def score(candles5, flow_share=None):
    """Mirror of app csScore(). Returns dict or None if <40 candles."""
    if not candles5 or len(candles5) < 40:
        return None
    closes = [k["c"] for k in candles5]
    i = len(closes) - 1
    price = closes[i]
    e9, e21 = ema(closes, 9), ema(closes, 21)
    r = rsi(closes, 14)
    bb = bollinger(closes, 20, 2)
    _, _, hist = macd(closes)
    vw = vwap(candles5, 96)
    a = atr(candles5, 14)
    vols = [k.get("v") or 0 for k in candles5]
    prior = vols[-21:-1]
    v_mean = sum(prior) / 20
    v_sd = math.sqrt(sum((x - v_mean) ** 2 for x in prior) / 20) or 1e-12
    vol_z = (vols[i] - v_mean) / v_sd
    mom1h = (price / closes[i - 12] - 1) * 100 if closes[i - 12] else 0
    mom15 = (price / closes[i - 3] - 1) * 100 if closes[i - 3] else 0
    support = min(k["l"] for k in candles5[-48:])
    resistance = max(k["h"] for k in candles5[-48:])
    total, parts = 0.0, {}

    def add(k, v):
        nonlocal total
        total += v
        parts[k] = v

    pb = bb[i]["pctB"] if bb[i] else 0.5
    if pb < 0: add("bb", 26)
    elif pb < 0.1: add("bb", 19)
    elif pb < 0.25: add("bb", 9)
    elif pb > 1: add("bb", -26)
    elif pb > 0.9: add("bb", -19)
    elif pb > 0.75: add("bb", -9)
    else: parts["bb"] = 0

    rv, rp = r[i], r[i - 1]
    if rv < 30 and rv > rp: add("rsi", 20)
    elif rv < 35: add("rsi", 10)
    elif rv > 70 and rv < rp: add("rsi", -20)
    elif rv > 65: add("rsi", -10)
    else: parts["rsi"] = 0

    look = 10
    if closes[i] < closes[i - look] and r[i] > r[i - look] + 3:
        add("div", 14)
    elif closes[i] > closes[i - look] and r[i] < r[i - look] - 3:
        add("div", -14)
    else:
        parts["div"] = 0

    dev = (price / vw - 1) * 100 if vw else 0
    if dev < -0.6: add("vwap", 15)
    elif dev < -0.25: add("vwap", 8)
    elif dev > 0.6: add("vwap", -15)
    elif dev > 0.25: add("vwap", -8)
    else: parts["vwap"] = 0

    crossed = 0
    for j in range(3):
        x = i - j
        if e9[x] > e21[x] and e9[x - 1] <= e21[x - 1]:
            crossed = 1
        if e9[x] < e21[x] and e9[x - 1] >= e21[x - 1]:
            crossed = -1
    if crossed:
        add("ema", crossed * 18)
    else:
        add("ema", 5 if e9[i] > e21[i] else -5)

    h, hp = hist[i], hist[i - 1]
    if h > 0 and hp <= 0: add("macd", 14)
    elif h < 0 and hp >= 0: add("macd", -14)
    else: add("macd", 4 if h > hp else -4)

    if vol_z > 1.5:
        add("vol", 10 if closes[i] >= closes[i - 1] else -10)
    else:
        parts["vol"] = 0

    d_sup = (price / support - 1) * 100 if support else 99
    d_res = (resistance / price - 1) * 100 if resistance else 99
    if d_sup < 0.25 and closes[i] >= closes[i - 1]:
        add("sr", 14)
    elif d_res < 0.25 and closes[i] <= closes[i - 1]:
        add("sr", -14)
    else:
        parts["sr"] = 0

    if flow_share is not None:
        if flow_share > 0.62: add("flow", 10)
        elif flow_share < 0.38: add("flow", -10)
        else: parts["flow"] = 0
    else:
        parts["flow"] = 0

    against = (total > 0 and mom1h < -0.25) or (total < 0 and mom1h > 0.25)
    if against:
        add("shift", 10 if total > 0 else -10)

    total = max(-100, min(100, round(total)))
    direction = "UP" if total > 0 else "DOWN" if total < 0 else None
    inval = None
    if direction == "UP" and a:
        inval = min(support, price - a * 0.7)
    elif direction == "DOWN" and a:
        inval = max(resistance, price + a * 0.7)
    ind = {"rsi": rv, "pctB": pb, "vwap": vw, "dev": dev,
           "e9": e9[i], "e21": e21[i], "macd_hist": h,
           "vol_z": vol_z, "support": support,
           "resistance": resistance, "mom1h": mom1h, "mom15": mom15,
           "atr": a}
    rs = regime_strategy(ind, direction, against, abs(total))
    return {"score": total, "strength": abs(total), "dir": direction,
            "against": against, "price": price, "inval": inval,
            "regime": rs["regime"], "regime_label": rs["regime_label"],
            "strategy": rs["strategy"],
            "strategy_label": rs["strategy_label"],
            "parts": parts, "ind": ind}


# ---------- realtime strategy builder (the maintainer 2026-12-29) ----------
# ChartScanAI builds a full paper strategy from chart + algorithm:
# setup type, exact entry plan, exit plan, and a position state
# machine (WAITING -> ARMED -> ENTERED -> EXITED/EXPIRED) advanced
# tick by tick in the app. Mirror of JS csStrategyPlan/csAdvancePlan.
# Paper only: no orders are placed anywhere. Setup strength is
# indicator confluence, not a proven win probability.

def setup_type(s):
    """Classify the setup from regime + combo parts."""
    if not s or not s.get("dir") or s["strength"] < 35:
        return "sit_out", "Sit out — no setup"
    ind, parts = s["ind"], s["parts"]
    breakout = (ind.get("vol_z", 0) > 1.5
                and (abs(parts.get("ema", 0)) >= 18
                     or abs(parts.get("sr", 0)) >= 14)
                and not s["against"])
    if breakout:
        return "breakout", "Breakout"
    if s["strategy"] in ("shift", "fade"):
        return "mean_reversion", "Mean reversion (snap-back)"
    return "momentum", "Momentum continuation"


def _target_level(s):
    price, ind = s["price"], s["ind"]
    atr = ind.get("atr") or price * 0.001
    if s["dir"] == "UP":
        res = ind.get("resistance")
        if res and res > price + 0.5 * atr:
            return min(res, price + 2.0 * atr)
        return price + 1.2 * atr
    sup = ind.get("support")
    if sup and sup < price - 0.5 * atr:
        return max(sup, price - 2.0 * atr)
    return price - 1.2 * atr


def strategy_plan(s, now=None, market="kalshi", ask_cents=None, sens=55):
    """Build the realtime entry/exit plan for a score() dict."""
    epoch = time.time() if now is None else (
        now.timestamp() if isinstance(now, datetime) else float(now))
    t = entry_timing(epoch, strength=s["strength"] if s else None,
                     market=market)
    stype, slabel = setup_type(s)
    if not s or not s.get("dir"):
        return {"setup_type": stype, "setup_label": slabel,
                "state": "WAITING", "dir": None, "strength": 0,
                "entry_ref": None, "ask_cents": ask_cents,
                "target": None, "inval": None,
                "entry_at": t["entry_at"], "window_close": t["window_close"],
                "entry_text": t["text"],
                "conditions": ["No directional setup — waiting for the "
                               "indicator families to agree."],
                "exit_rules": [], "reasons": []}
    price, strength = s["price"], s["strength"]
    target, inval = _target_level(s), s.get("inval")
    if strength < sens:
        state = "WAITING"
    elif t["action"] == "ENTER NOW":
        state = "ENTERED"
    elif t["minute"] < 10 or not MARKETS[market]["binary"]:
        state = "ARMED"
    else:
        state = "WAITING"
    cond = []
    if strength < sens:
        cond.append(f"Wait: setup strength {strength}/100 is under "
                    f"your {sens} alert bar.")
    if t["action"] == "WAIT":
        cond.append("Wait for the entry minute — " + t["text"])
    elif t["action"] == "SIT OUT":
        cond.append("Sit out this window — " + t["text"])
    else:
        cond.append("Enter condition met: " + t["text"])
    if s["against"]:
        cond.append("Against-the-crowd shift: the 1h trend points the "
                    "other way, so this is a snap-back bet, not trend "
                    "following.")
    exits = []
    if target:
        exits.append(f"Target exit at {target:.6g} "
                     f"({'ceiling' if s['dir'] == 'UP' else 'floor'} / "
                     "swing-size projection).")
    if inval:
        exits.append(f"Invalidation exit {'below' if s['dir'] == 'UP' else 'above'} "
                     f"{inval:.6g} — the idea is dead past there.")
    exits.append("Time exit at window close "
                 f"({_fmt_ct(t['window_close'])}) — the contract "
                 "settles either way." if MARKETS[market]["binary"]
                 else "Time exit 15 minutes after paper entry.")
    exits.append("Reversal exit: if the combo flips hard against the "
                 "position (opposite direction, strength 65+), exit "
                 "and unlock — same rule as locked calls.")
    reasons = [f"{slabel} in a {s['regime_label'].lower()} regime.",
               f"Combo score {s['score']:+d}/100 "
               f"(strength {strength}/100, confluence not win %)."]
    return {"setup_type": stype, "setup_label": slabel, "state": state,
            "dir": s["dir"], "strength": strength, "score": s["score"],
            "regime": s["regime"], "regime_label": s["regime_label"],
            "entry_ref": price, "ask_cents": ask_cents,
            "target": target, "inval": inval,
            "entry_at": t["entry_at"], "window_close": t["window_close"],
            "entry_state": t["state"], "entry_action": t["action"],
            "entry_text": t["text"], "conditions": cond,
            "exit_rules": exits, "reasons": reasons,
            "entered_at": int(epoch) if state == "ENTERED" else None,
            "exit_reason": None, "outcome": None}


def advance_plan(plan, price, now=None, strength=None, direction=None):
    """Advance the paper position state machine one tick/evaluation.

    Mutates and returns plan. EXITED sets exit_reason + outcome
    (right/wrong vs paper entry reference)."""
    if not plan or plan["state"] in ("EXITED", "EXPIRED"):
        return plan
    epoch = time.time() if now is None else (
        now.timestamp() if isinstance(now, datetime) else float(now))
    if plan["state"] in ("WAITING", "ARMED"):
        if epoch >= plan["window_close"]:
            plan["state"] = "EXPIRED"
            plan["exit_reason"] = "window closed before entry"
        return plan
    # ENTERED: check exits in order target, invalidation, reversal, time
    up = plan["dir"] == "UP"
    reason = outcome = None
    if plan.get("target") and price is not None and (
            price >= plan["target"] if up else price <= plan["target"]):
        reason, outcome = "target hit", "right"
    elif plan.get("inval") and price is not None and (
            price <= plan["inval"] if up else price >= plan["inval"]):
        reason, outcome = "invalidation hit", "wrong"
    elif direction and direction != plan["dir"] and (strength or 0) >= 65:
        reason, outcome = "reversal unlock (combo flipped 65+)", "wrong"
    elif epoch >= plan["window_close"]:
        reason = "time exit at window close"
        if price is not None and plan.get("entry_ref"):
            outcome = "right" if (price > plan["entry_ref"]) == up \
                else "wrong"
    if reason:
        plan["state"] = "EXITED"
        plan["exit_reason"] = reason
        plan["outcome"] = outcome
        plan["exited_at"] = int(epoch)
        plan["exit_ref"] = price
    return plan


def signal(candles5, flow_share=None, now=None, market="kalshi",
           edge_by_dir=None):
    """Shadow-signal dict for the paper log (value = score/100)."""
    s = score(candles5, flow_share)
    if s is None:
        t = entry_timing(now, market=market)
        return {"name": "chartscanai", "market": market, "value": 0.0,
                "note": "ChartScanAI: insufficient 5m candles",
                "flagged": False, "tier": None,
                "entry_minute": t["entry_minute"],
                "entry_state": t["state"], "entry_action": t["action"],
                "entry_at": t["entry_at"],
                "window_close": t["window_close"],
                "entry_text": t["text"],
                "regime": None, "regime_label": None,
                "strategy": "sit_out",
                "strategy_label": "Sit out / no edge"}
    flagged = s["strength"] >= 55 and s["dir"] is not None
    t = entry_timing(now, strength=s["strength"], market=market)
    plan = strategy_plan(s, now=now, market=market)
    return {"name": "chartscanai", "market": market,
            "value": s["score"] / 100,
            "note": (f"ChartScanAI combo {s['score']:+d}/100 "
                     f"{s['dir'] or 'no setup'}"
                     f"{' ⚡SHIFT vs momentum' if s['against'] else ''} "
                     f"(setup strength, unproven)"),
            "flagged": flagged,
            "tier": "shift" if s["against"] else "with-momentum",
            "strength": s["strength"],
            "regime": s["regime"], "regime_label": s["regime_label"],
            "strategy": s["strategy"],
            "strategy_label": s["strategy_label"],
            "entry_minute": t["entry_minute"],
            "entry_state": t["state"], "entry_action": t["action"],
            "entry_at": t["entry_at"],
            "window_close": t["window_close"],
            "entry_text": t["text"],
            # realtime strategy plan (paper only, graded in grader)
            "plan_state": plan["state"], "setup_type": plan["setup_type"],
            "entry_ref": plan["entry_ref"],
            "target_level": plan["target"],
            "inval_level": plan["inval"]}
