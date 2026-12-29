"""FANGWIRE Chart Intelligence Engine (2026-12-29).

Deterministic chart reading, separate from any LLM: pattern
recognition, candlestick formations, market structure, multi-
timeframe confluence, and a structured plain-English chart reader
generated only from those deterministic outputs. The Ask AI layer
is grounded in this output and must never invent a pattern that is
not listed here.

Rules (the maintainer): accuracy only, no fee framing, no emojis,
professional neon in the app, plain English. A developing pattern
is NEVER labeled confirmed. Confidence is a geometry-fit score
(how cleanly the shape matches its definition), NOT a win
probability. Targets are labeled estimates. Everything here is a
shadow signal with zero scoring weight until paper-forward graded
proof earns more (promotion bar: >=200 decided windows, >=55%
after the fact on direction; see CHART_INTELLIGENCE.md).

JS mirror: ciAnalyze / ciMultiTimeframe in app/index.html implement
the same detectors with the same thresholds; parity is tested in
test_chart_intelligence.py (pattern names + states on synthetic
shapes and on cached candles).
"""
import math

TF_ORDER = ["5m", "15m", "1h", "4h", "1d"]
TF_WEIGHT = {"5m": 1.0, "15m": 2.0, "1h": 3.0, "4h": 4.0, "1d": 5.0}
TF_LABEL = {"5m": "5 minute", "15m": "15 minute", "1h": "1 hour",
            "4h": "4 hour", "1d": "daily"}


# ------------------------------------------------------------------
# basics
# ------------------------------------------------------------------
def normalize(candles):
    """Accept dict candles {t,o,h,l,c,v} or list rows
    [t,o,h,l,c,v,...]. Returns clean list sorted by time."""
    out = []
    for c in candles or []:
        try:
            if isinstance(c, dict):
                t, o, h, l, cl = c["t"], c["o"], c["h"], c["l"], c["c"]
                v = c.get("v") or 0.0
            else:
                t, o, h, l, cl = c[0], c[1], c[2], c[3], c[4]
                v = c[5] if len(c) > 5 else 0.0
            o, h, l, cl, v = float(o), float(h), float(l), float(cl), float(v)
            if not all(math.isfinite(x) for x in (o, h, l, cl)) or cl <= 0:
                continue
            out.append({"t": int(t), "o": o, "h": max(h, o, cl),
                        "l": min(l, o, cl), "c": cl, "v": max(v, 0.0)})
        except Exception:
            continue
    out.sort(key=lambda x: x["t"])
    ded = []
    for c in out:
        if ded and ded[-1]["t"] == c["t"]:
            ded[-1] = c
        else:
            ded.append(c)
    return ded


def atr(candles, n=14):
    if len(candles) < 2:
        return None
    trs = []
    for i in range(1, len(candles)):
        c, p = candles[i], candles[i - 1]
        trs.append(max(c["h"] - c["l"], abs(c["h"] - p["c"]),
                       abs(c["l"] - p["c"])))
    w = trs[-n:]
    return sum(w) / len(w) if w else None


def ema_series(vals, period):
    k = 2.0 / (period + 1)
    out, prev = [], vals[0]
    for i, v in enumerate(vals):
        prev = v if i == 0 else v * k + prev * (1 - k)
        out.append(prev)
    return out


def swings(candles, k=2):
    """Fractal swing highs/lows, alternating, plateau-safe.
    Each: {idx, t, price, kind: 'H'|'L', label: HH/HL/LH/LL/EH/EL}."""
    raw = []
    n = len(candles)
    for i in range(k, n - k):
        hi = all(candles[i]["h"] >= candles[i + j]["h"]
                 for j in range(-k, k + 1) if j)
        lo = all(candles[i]["l"] <= candles[i + j]["l"]
                 for j in range(-k, k + 1) if j)
        # require strictly greater than at least one side so a flat
        # plateau does not emit a swing on every bar
        if hi and (candles[i]["h"] > candles[i - k]["h"]
                   or candles[i]["h"] > candles[i + k]["h"]):
            raw.append({"idx": i, "t": candles[i]["t"],
                        "price": candles[i]["h"], "kind": "H"})
        if lo and (candles[i]["l"] < candles[i - k]["l"]
                   or candles[i]["l"] < candles[i + k]["l"]):
            raw.append({"idx": i, "t": candles[i]["t"],
                        "price": candles[i]["l"], "kind": "L"})
    raw.sort(key=lambda s: (s["idx"], s["kind"]))
    # alternate: keep the more extreme of consecutive same-kind
    alt = []
    for s in raw:
        if alt and alt[-1]["kind"] == s["kind"]:
            prev = alt[-1]
            if (s["kind"] == "H" and s["price"] >= prev["price"]) or \
               (s["kind"] == "L" and s["price"] <= prev["price"]):
                alt[-1] = s
        else:
            alt.append(s)
    last = {}
    for s in alt:
        p = last.get(s["kind"])
        if p is None:
            s["label"] = "H" if s["kind"] == "H" else "L"
        elif s["kind"] == "H":
            s["label"] = "HH" if s["price"] > p else \
                "LH" if s["price"] < p else "EH"
        else:
            s["label"] = "HL" if s["price"] > p else \
                "LL" if s["price"] < p else "EL"
        last[s["kind"]] = s["price"]
    return alt


def _linfit(points):
    """points [(x,y)] -> (slope, intercept, r2)."""
    n = len(points)
    if n < 2:
        return 0.0, (points[0][1] if points else 0.0), 0.0
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    if sxx == 0:
        return 0.0, my, 0.0
    slope = sum((p[0] - mx) * (p[1] - my) for p in points) / sxx
    inter = my - slope * mx
    ss_tot = sum((p[1] - my) ** 2 for p in points)
    ss_res = sum((p[1] - (slope * p[0] + inter)) ** 2 for p in points)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 1.0
    return slope, inter, max(0.0, min(1.0, r2))


def trend_read(candles, sw, a):
    """Trend from EMA stack + swing sequence + regression slope.
    Returns dict with direction -1/0/1, strength 0..1, label, text."""
    closes = [c["c"] for c in candles]
    price = closes[-1]
    e9 = ema_series(closes, 9)[-1]
    e21 = ema_series(closes, 21)[-1]
    score = 0.0
    score += 0.35 if e9 > e21 else -0.35 if e9 < e21 else 0.0
    score += 0.2 if price > e9 else -0.2 if price < e9 else 0.0
    labels = [s["label"] for s in sw[-6:]]
    up_seq = sum(1 for x in labels if x in ("HH", "HL"))
    dn_seq = sum(1 for x in labels if x in ("LH", "LL"))
    if up_seq + dn_seq:
        score += 0.3 * (up_seq - dn_seq) / (up_seq + dn_seq)
    w = closes[-40:]
    slope, _, r2 = _linfit([(i, v) for i, v in enumerate(w)])
    if a:
        score += max(-0.15, min(0.15, slope / a * 0.5)) * (0.5 + 0.5 * r2)
    direction = 1 if score >= 0.25 else -1 if score <= -0.25 else 0
    strength = min(1.0, abs(score))
    label = ("uptrend" if direction > 0 else
             "downtrend" if direction < 0 else "sideways / no clear trend")
    seq = "/".join(labels[-4:]) if labels else "no clean swings"
    text = (f"{label.capitalize()} (EMA9 {'above' if e9 >= e21 else 'below'} "
            f"EMA21, price {'above' if price >= e9 else 'below'} EMA9, "
            f"recent swings {seq}).")
    return {"direction": direction, "strength": round(strength, 3),
            "score": round(score, 3), "label": label, "ema9": e9,
            "ema21": e21, "swing_seq": labels, "text": text}


def support_resistance(candles, sw, a):
    """Clustered swing levels (same approach as the app S/R):
    nearest two resistance above, two support below."""
    price = candles[-1]["c"]
    tol = max(0.4 * a, price * 0.0012) if a else price * 0.0012
    clusters = []
    for s in sorted(sw, key=lambda x: x["price"]):
        cl = next((c for c in clusters
                   if abs(c["price"] - s["price"]) <= tol), None)
        if cl:
            cl["price"] = (cl["price"] * cl["touches"] + s["price"]) / \
                (cl["touches"] + 1)
            cl["touches"] += 1
            cl["last_idx"] = max(cl["last_idx"], s["idx"])
        else:
            clusters.append({"price": s["price"], "touches": 1,
                             "last_idx": s["idx"]})
    n = len(candles)
    for c in clusters:
        c["score"] = c["touches"] + 0.4 * (c["last_idx"] / max(n, 1))
        c["dist_pct"] = (c["price"] / price - 1) * 100
    reach = max(14 * a, price * 0.03) if a else price * 0.03
    def pick(side):
        cand = [c for c in clusters
                if (c["price"] > price * 1.0005 if side == "R"
                    else c["price"] < price * 0.9995)
                and abs(c["price"] - price) <= reach]
        cand.sort(key=lambda c: -(c["score"]
                                   - 0.25 * abs(c["price"] - price) / (a or 1)))
        cand = cand[:4]
        cand.sort(key=lambda c: abs(c["price"] - price))
        return [{"price": c["price"], "side": side,
                 "touches": c["touches"], "dist_pct": c["dist_pct"]}
                for c in cand[:2]]
    res, sup = pick("R"), pick("S")
    return {"resistance": res, "support": sup, "levels": res + sup}


# ------------------------------------------------------------------
# pattern state helper
# ------------------------------------------------------------------
def _pattern_state(candles, end_idx, direction, trigger, invalidation, a):
    """developing / confirmed / failed / invalidated.
    Confirmed: a close after end_idx crosses trigger in direction.
    Failed: confirmed, then a close back through trigger by
    0.25 ATR. Invalidated: invalidation crossed before confirming.
    A developing pattern is never called confirmed."""
    buf = 0.1 * a if a else 0.0
    confirmed_at = None
    for i in range(end_idx + 1, len(candles)):
        cl = candles[i]["c"]
        if confirmed_at is None:
            if invalidation is not None and (
                    (direction > 0 and cl < invalidation) or
                    (direction < 0 and cl > invalidation)):
                return "invalidated", None
            if trigger is not None and (
                    (direction > 0 and cl > trigger + buf) or
                    (direction < 0 and cl < trigger - buf)):
                confirmed_at = i
        else:
            if trigger is not None and (
                    (direction > 0 and cl < trigger - 0.25 * (a or 0)) or
                    (direction < 0 and cl > trigger + 0.25 * (a or 0))):
                return "failed", confirmed_at
    if confirmed_at is not None:
        return "confirmed", confirmed_at
    return "developing", None


def _mk(name, label, direction, state, confidence, start_idx, end_idx,
        trigger, invalidation, target, lines, zones, text, candles):
    return {
        "name": name, "label": label, "direction": direction,
        "state": state, "confidence": int(round(max(0, min(100, confidence)))),
        "start_idx": start_idx, "end_idx": end_idx,
        "start_t": candles[start_idx]["t"] if 0 <= start_idx < len(candles) else None,
        "end_t": candles[end_idx]["t"] if 0 <= end_idx < len(candles) else None,
        "trigger": trigger, "invalidation": invalidation,
        "target_estimate": target, "lines": lines, "zones": zones,
        "text": text,
    }


def _line(candles, i1, p1, i2, p2, kind):
    return {"t1": candles[i1]["t"], "p1": p1, "t2": candles[i2]["t"],
            "p2": p2, "kind": kind}


# ------------------------------------------------------------------
# pattern detectors (swing-point based)
# ------------------------------------------------------------------
def _detect_double(candles, sw, a):
    out = []
    price = candles[-1]["c"]
    tol = max(0.6 * a, price * 0.003)
    highs = [s for s in sw if s["kind"] == "H"]
    lows = [s for s in sw if s["kind"] == "L"]
    # double top: last two swing highs near-equal, valley between
    if len(highs) >= 2:
        h1, h2 = highs[-2], highs[-1]
        valley = [s for s in lows if h1["idx"] < s["idx"] < h2["idx"]]
        if valley and h2["idx"] - h1["idx"] >= 5:
            v = min(valley, key=lambda s: s["price"])
            depth = min(h1["price"], h2["price"]) - v["price"]
            if abs(h1["price"] - h2["price"]) <= tol and depth >= 1.0 * a:
                top = max(h1["price"], h2["price"])
                state, _ = _pattern_state(candles, h2["idx"], -1,
                                          v["price"], top + 0.25 * a, a)
                conf = 45 + 20 * (1 - abs(h1["price"] - h2["price"]) / tol) \
                    + min(15, depth / a * 4)
                out.append(_mk(
                    "double_top", "Double top", -1, state, conf,
                    h1["idx"], h2["idx"], v["price"], top + 0.25 * a,
                    v["price"] - depth,
                    [_line(candles, h1["idx"], h1["price"], h2["idx"],
                           h2["price"], "pattern"),
                     _line(candles, h1["idx"], v["price"], len(candles) - 1,
                           v["price"], "neckline")],
                    [],
                    f"Two highs near the same level with a valley between "
                    f"them. {state.capitalize()}: a close below the valley "
                    f"(neckline) confirms it; a close above the highs "
                    f"invalidates it. Target is an estimate only.",
                    candles))
    if len(lows) >= 2:
        l1, l2 = lows[-2], lows[-1]
        peak = [s for s in highs if l1["idx"] < s["idx"] < l2["idx"]]
        if peak and l2["idx"] - l1["idx"] >= 5:
            pk = max(peak, key=lambda s: s["price"])
            depth = pk["price"] - max(l1["price"], l2["price"])
            if abs(l1["price"] - l2["price"]) <= tol and depth >= 1.0 * a:
                bot = min(l1["price"], l2["price"])
                state, _ = _pattern_state(candles, l2["idx"], 1,
                                          pk["price"], bot - 0.25 * a, a)
                conf = 45 + 20 * (1 - abs(l1["price"] - l2["price"]) / tol) \
                    + min(15, depth / a * 4)
                out.append(_mk(
                    "double_bottom", "Double bottom", 1, state, conf,
                    l1["idx"], l2["idx"], pk["price"], bot - 0.25 * a,
                    pk["price"] + depth,
                    [_line(candles, l1["idx"], l1["price"], l2["idx"],
                           l2["price"], "pattern"),
                     _line(candles, l1["idx"], pk["price"], len(candles) - 1,
                           pk["price"], "neckline")],
                    [],
                    f"Two lows near the same level with a peak between "
                    f"them. {state.capitalize()}: a close above the peak "
                    f"(neckline) confirms it; a close below the lows "
                    f"invalidates it. Target is an estimate only.",
                    candles))
    return out


def _detect_head_shoulders(candles, sw, a):
    out = []
    highs = [s for s in sw if s["kind"] == "H"]
    lows = [s for s in sw if s["kind"] == "L"]
    if len(highs) >= 3:
        s1, head, s2 = highs[-3], highs[-2], highs[-1]
        v1 = [s for s in lows if s1["idx"] < s["idx"] < head["idx"]]
        v2 = [s for s in lows if head["idx"] < s["idx"] < s2["idx"]]
        if v1 and v2 and head["price"] > max(s1["price"], s2["price"]) + 0.5 * a \
                and abs(s1["price"] - s2["price"]) <= 1.2 * a:
            n1 = min(v1, key=lambda s: s["price"])
            n2 = min(v2, key=lambda s: s["price"])
            neck_now = n2["price"]  # flat-neckline approximation, labeled
            height = head["price"] - min(n1["price"], n2["price"])
            state, _ = _pattern_state(candles, s2["idx"], -1, neck_now,
                                      max(s1["price"], s2["price"]) + 0.25 * a, a)
            conf = 45 + min(18, (head["price"] - max(s1["price"],
                           s2["price"])) / a * 8) \
                + 12 * (1 - abs(s1["price"] - s2["price"]) / (1.2 * a))
            out.append(_mk(
                "head_and_shoulders", "Head and shoulders", -1, state, conf,
                s1["idx"], s2["idx"], neck_now,
                max(s1["price"], s2["price"]) + 0.25 * a,
                neck_now - height,
                [_line(candles, s1["idx"], s1["price"], head["idx"],
                       head["price"], "pattern"),
                 _line(candles, head["idx"], head["price"], s2["idx"],
                       s2["price"], "pattern"),
                 _line(candles, n1["idx"], n1["price"], len(candles) - 1,
                       n2["price"], "neckline")],
                [],
                f"Three highs, the middle one highest, shoulders roughly "
                f"level. {state.capitalize()}: a close below the neckline "
                f"confirms it; a close above the right shoulder "
                f"invalidates it. Target is an estimate only.",
                candles))
    if len(lows) >= 3:
        s1, head, s2 = lows[-3], lows[-2], lows[-1]
        p1 = [s for s in highs if s1["idx"] < s["idx"] < head["idx"]]
        p2 = [s for s in highs if head["idx"] < s["idx"] < s2["idx"]]
        if p1 and p2 and head["price"] < min(s1["price"], s2["price"]) - 0.5 * a \
                and abs(s1["price"] - s2["price"]) <= 1.2 * a:
            n1 = max(p1, key=lambda s: s["price"])
            n2 = max(p2, key=lambda s: s["price"])
            neck_now = n2["price"]
            height = max(n1["price"], n2["price"]) - head["price"]
            state, _ = _pattern_state(candles, s2["idx"], 1, neck_now,
                                      min(s1["price"], s2["price"]) - 0.25 * a, a)
            conf = 45 + min(18, (min(s1["price"], s2["price"])
                           - head["price"]) / a * 8) \
                + 12 * (1 - abs(s1["price"] - s2["price"]) / (1.2 * a))
            out.append(_mk(
                "inverse_head_and_shoulders", "Inverse head and shoulders",
                1, state, conf, s1["idx"], s2["idx"], neck_now,
                min(s1["price"], s2["price"]) - 0.25 * a,
                neck_now + height,
                [_line(candles, s1["idx"], s1["price"], head["idx"],
                       head["price"], "pattern"),
                 _line(candles, head["idx"], head["price"], s2["idx"],
                       s2["price"], "pattern"),
                 _line(candles, n1["idx"], n1["price"], len(candles) - 1,
                       n2["price"], "neckline")],
                [],
                f"Three lows, the middle one lowest, shoulders roughly "
                f"level. {state.capitalize()}: a close above the neckline "
                f"confirms it; a close below the right shoulder "
                f"invalidates it. Target is an estimate only.",
                candles))
    return out


def _detect_trendline_shapes(candles, sw, a):
    """Triangles, wedges, channels from fitted swing boundary lines
    over the recent window. Slope unit: ATR per bar."""
    n = len(candles)
    win = [s for s in sw if s["idx"] >= n - 70]
    highs = [s for s in win if s["kind"] == "H"][-4:]
    lows = [s for s in win if s["kind"] == "L"][-4:]
    if len(highs) < 2 or len(lows) < 2 or not a:
        return []
    hs, hi_, hr2 = _linfit([(s["idx"], s["price"]) for s in highs])
    ls, li_, lr2 = _linfit([(s["idx"], s["price"]) for s in lows])
    hs_a, ls_a = hs / a, ls / a          # ATR per bar
    start = min(highs[0]["idx"], lows[0]["idx"])
    span = n - 1 - start
    if span < 15:
        return []
    top_now = hs * (n - 1) + hi_
    bot_now = ls * (n - 1) + li_
    height = max(top_now - bot_now, 0.0)
    if height < 0.8 * a:
        return []  # boundaries already crossed / degenerate
    flat = 0.012       # |slope| under this = flat (ATR/bar)
    rising = 0.02
    fit = (hr2 + lr2) / 2
    name = label = None
    direction = 0
    converging = (hs_a - ls_a) < -0.02
    if abs(hs_a) <= flat and ls_a >= rising:
        name, label, direction = "ascending_triangle", "Ascending triangle", 1
    elif abs(ls_a) <= flat and hs_a <= -rising:
        name, label, direction = "descending_triangle", "Descending triangle", -1
    elif hs_a <= -rising and ls_a >= rising:
        name, label, direction = "symmetrical_triangle", "Symmetrical triangle", 0
    elif hs_a >= rising and ls_a >= rising and converging:
        name, label, direction = "rising_wedge", "Rising wedge", -1
    elif hs_a <= -rising and ls_a <= -rising and (ls_a - hs_a) < -0.02:
        name, label, direction = "falling_wedge", "Falling wedge", 1
    elif hs_a >= rising and ls_a >= rising and abs(hs_a - ls_a) <= 0.02:
        name, label, direction = "ascending_channel", "Ascending channel", 1
    elif hs_a <= -rising and ls_a <= -rising and abs(hs_a - ls_a) <= 0.02:
        name, label, direction = "descending_channel", "Descending channel", -1
    elif abs(hs_a) <= flat and abs(ls_a) <= flat:
        name, label, direction = "range_channel", "Range / sideways channel", 0
    if not name:
        return []
    price = candles[-1]["c"]
    # state from boundary breaks in the last bars
    state, trigger, invalidation, target = "developing", None, None, None
    if direction > 0:
        trigger, invalidation = top_now, bot_now - 0.25 * a
        target = top_now + height
    elif direction < 0:
        trigger, invalidation = bot_now, top_now + 0.25 * a
        target = bot_now - height
    else:
        # neutral shape: direction is whichever boundary breaks first
        up_break = price > top_now + 0.1 * a
        dn_break = price < bot_now - 0.1 * a
        if up_break or dn_break:
            direction = 1 if up_break else -1
            state = "confirmed"
            trigger = top_now if up_break else bot_now
            invalidation = bot_now if up_break else top_now
            target = (top_now + height) if up_break else (bot_now - height)
        else:
            trigger, invalidation = top_now, bot_now
            # neutral shape: both projections, labeled estimates;
            # target_estimate stays None until a boundary breaks
            target = None
    if state == "developing" and direction != 0:
        # check closes since the last defining swing
        end_idx = max(highs[-1]["idx"], lows[-1]["idx"])
        state, _ = _pattern_state(candles, end_idx, direction,
                                  trigger, invalidation, a)
    conf = 40 + 30 * fit + min(12, span / 5)
    lines = [
        _line(candles, start, hs * start + hi_, n - 1, top_now, "boundary"),
        _line(candles, start, ls * start + li_, n - 1, bot_now, "boundary"),
    ]
    dir_txt = {1: "upward", -1: "downward", 0: "either way"}[direction]
    text = (f"Boundary lines fitted to recent swing highs and lows form "
            f"a {label.lower()}. {state.capitalize()}: it resolves "
            f"{dir_txt} only on a close through the "
            f"{'upper' if direction >= 0 else 'lower'} boundary; until "
            f"then it is a shape, not a signal. Target is an estimate "
            f"only (pattern height projected from the break).")
    pat = _mk(name, label, direction, state, conf, start, n - 1,
                trigger, invalidation, target, lines,
                [{"t1": candles[start]["t"], "t2": candles[-1]["t"],
                  "lo": bot_now, "hi": top_now, "kind": "pattern_zone"}],
                text, candles)
    pat["target_up_estimate"] = top_now + height
    pat["target_down_estimate"] = bot_now - height
    return [pat]


def _detect_flag(candles, a):
    """Impulse leg then tight counter-drift consolidation."""
    n = len(candles)
    if n < 30 or not a:
        return []
    closes = [c["c"] for c in candles]
    best = None
    for cons_len in range(3, 16):
        end = n - 1
        cons_start = end - cons_len + 1
        for imp_len in range(3, 11):
            imp_start = cons_start - imp_len
            if imp_start < 0:
                continue
            move = closes[cons_start - 1] - closes[imp_start]
            if abs(move) < 2.5 * a:
                continue
            direction = 1 if move > 0 else -1
            cons = candles[cons_start:]
            cons_range = max(c["h"] for c in cons) - min(c["l"] for c in cons)
            if cons_range > 0.45 * abs(move):
                continue
            drift = closes[end] - closes[cons_start - 1]
            if direction * drift > 0.15 * abs(move):
                continue  # consolidation must not extend the impulse
            score = abs(move) / a - cons_range / a
            if best is None or score > best[0]:
                best = (score, direction, imp_start, cons_start, move,
                        cons_range)
    if not best:
        return []
    _, direction, imp_start, cons_start, move, cons_range = best
    cons = candles[cons_start:]
    hi = max(c["h"] for c in cons)
    lo = min(c["l"] for c in cons)
    trigger = hi if direction > 0 else lo
    invalidation = lo - 0.25 * a if direction > 0 else hi + 0.25 * a
    # confirmed only if a close after consolidation start breaks out
    # in the impulse direction (last candle may be that break)
    state = "developing"
    for i in range(cons_start, n):
        if (direction > 0 and closes[i] > hi + 0.1 * a) or \
           (direction < 0 and closes[i] < lo - 0.1 * a):
            state = "confirmed"
        if (direction > 0 and closes[i] < lo - 0.25 * a) or \
           (direction < 0 and closes[i] > hi + 0.25 * a):
            state = "failed" if state == "confirmed" else "invalidated"
    name = "bull_flag" if direction > 0 else "bear_flag"
    label = "Bull flag" if direction > 0 else "Bear flag"
    conf = 45 + min(20, abs(move) / a * 4) + \
        12 * max(0.0, 1 - cons_range / (0.45 * abs(move)))
    target = trigger + move if direction > 0 else trigger + move
    return [_mk(name, label, direction, state, conf, imp_start, n - 1,
                trigger, invalidation, target,
                [_line(candles, imp_start, closes[imp_start],
                       cons_start - 1, closes[cons_start - 1], "impulse"),
                 _line(candles, cons_start, hi, n - 1, hi, "boundary"),
                 _line(candles, cons_start, lo, n - 1, lo, "boundary")],
                [{"t1": candles[cons_start]["t"], "t2": candles[-1]["t"],
                  "lo": lo, "hi": hi, "kind": "pattern_zone"}],
                f"A sharp {'up' if direction > 0 else 'down'} impulse "
                f"followed by a tight, drifting pause. "
                f"{state.capitalize()}: continuation is confirmed only "
                f"by a close out of the pause in the impulse direction. "
                f"Target is an estimate only (impulse height projected).",
                candles)]


def _detect_breakout(candles, sr, a):
    """Breakout / failed breakout vs prior 20-bar range and S/R."""
    n = len(candles)
    if n < 30 or not a:
        return []
    prior = candles[-21:-1]
    hi = max(c["h"] for c in prior)
    lo = min(c["l"] for c in prior)
    last, prev = candles[-1], candles[-2]
    out = []
    for direction, level, side in ((1, hi, "above"), (-1, lo, "below")):
        broke = (last["c"] > level + 0.1 * a if direction > 0
                 else last["c"] < level - 0.1 * a)
        wicked = (last["h"] > level + 0.25 * a and last["c"] <= level
                  if direction > 0 else
                  last["l"] < level - 0.25 * a and last["c"] >= level)
        prev_broke = (prev["c"] > level + 0.1 * a if direction > 0
                      else prev["c"] < level - 0.1 * a)
        rng = hi - lo
        if broke and not prev_broke:
            out.append(_mk(
                "breakout_up" if direction > 0 else "breakout_down",
                "Breakout " + ("up" if direction > 0 else "down"),
                direction, "confirmed", 65, n - 21, n - 1, level,
                level - direction * 0.5 * a,
                last["c"] + direction * rng,
                [_line(candles, n - 21, level, n - 1, level, "boundary")],
                [],
                f"Price closed {side} the prior 20-candle range. "
                f"Confirmed as a break; whether it holds is unproven — "
                f"a close back inside the range makes it a failed "
                f"breakout. Target is an estimate only.",
                candles))
        elif wicked or (prev_broke and not broke):
            out.append(_mk(
                "failed_breakout_up" if direction > 0
                else "failed_breakout_down",
                "Failed breakout " + ("up" if direction > 0 else "down"),
                -direction, "confirmed", 60, n - 21, n - 1, level,
                level + direction * 0.5 * a,
                last["c"] - direction * rng * 0.5,
                [_line(candles, n - 21, level, n - 1, level, "boundary")],
                [],
                f"Price pushed {side} the prior 20-candle range and "
                f"closed back inside — buyers/sellers who chased the "
                f"break are trapped, which often fuels a move the other "
                f"way. Target is an estimate only.",
                candles))
    return out


# ------------------------------------------------------------------
# candlestick formations (context-aware)
# ------------------------------------------------------------------
def candlestick_formations(candles, trend_dir, sr, a):
    if len(candles) < 5 or not a:
        return []
    c = candles[-1]
    p = candles[-2]
    price = c["c"]
    body = abs(c["c"] - c["o"])
    rng = max(c["h"] - c["l"], 1e-12)
    upper = c["h"] - max(c["o"], c["c"])
    lower = min(c["o"], c["c"]) - c["l"]
    near_sup = any(abs(price - l["price"]) <= 0.75 * a
                   for l in sr["support"])
    near_res = any(abs(price - l["price"]) <= 0.75 * a
                   for l in sr["resistance"])
    ctx_bits = []
    if near_sup:
        ctx_bits.append("at support")
    if near_res:
        ctx_bits.append("at resistance")
    if trend_dir > 0:
        ctx_bits.append("in an uptrend")
    elif trend_dir < 0:
        ctx_bits.append("in a downtrend")
    ctx = ", ".join(ctx_bits) if ctx_bits else "mid-range, no strong context"

    def conf(base, direction):
        v = base
        if direction > 0 and near_sup:
            v += 15
        if direction < 0 and near_res:
            v += 15
        if direction > 0 and trend_dir < 0:
            v += 8   # reversal context
        if direction < 0 and trend_dir > 0:
            v += 8
        if not near_sup and not near_res:
            v -= 12  # formations mid-range mean little
        return max(5, min(95, v))

    out = []
    p_body = abs(p["c"] - p["o"])
    # engulfing
    if p["c"] < p["o"] and c["c"] > c["o"] and c["c"] >= p["o"] \
            and c["o"] <= p["c"] and body >= p_body \
            and p_body >= 0.25 * a and body >= 0.35 * a:
        out.append(("bullish_engulfing", "Bullish engulfing", 1, 62,
                    "A green candle fully covers the prior red candle's "
                    "body — buyers took the whole prior move back."))
    if p["c"] > p["o"] and c["c"] < c["o"] and c["c"] <= p["o"] \
            and c["o"] >= p["c"] and body >= p_body \
            and p_body >= 0.25 * a and body >= 0.35 * a:
        out.append(("bearish_engulfing", "Bearish engulfing", -1, 62,
                    "A red candle fully covers the prior green candle's "
                    "body — sellers took the whole prior move back."))
    # hammer / shooting star
    if lower >= 2 * max(body, 0.05 * rng) and upper <= 0.35 * rng \
            and body <= 0.4 * rng:
        out.append(("hammer", "Hammer", 1, 55,
                    "Long lower wick, small body at the top — price was "
                    "pushed down and bought back up within the candle."))
    if upper >= 2 * max(body, 0.05 * rng) and lower <= 0.35 * rng \
            and body <= 0.4 * rng:
        out.append(("shooting_star", "Shooting star", -1, 55,
                    "Long upper wick, small body at the bottom — price "
                    "was pushed up and sold back down within the candle."))
    # doji
    if body <= 0.08 * rng and rng >= 0.5 * a \
            and min(upper, lower) >= 0.25 * rng:
        out.append(("doji", "Doji", 0, 45,
                    "Open and close nearly equal — buyers and sellers "
                    "finished the candle in a standoff. Indecision, "
                    "not a direction by itself."))
    # harami
    if p_body >= 0.6 * a and body <= 0.5 * p_body \
            and max(c["o"], c["c"]) <= max(p["o"], p["c"]) \
            and min(c["o"], c["c"]) >= min(p["o"], p["c"]):
        d = 1 if p["c"] < p["o"] else -1
        out.append(("bullish_harami" if d > 0 else "bearish_harami",
                    "Bullish harami" if d > 0 else "Bearish harami", d, 50,
                    "A small candle inside the prior large candle's body "
                    "— momentum stalled; needs a confirming close."))
    # morning / evening star (last 3)
    if len(candles) >= 3:
        a1, a2, a3 = candles[-3], candles[-2], candles[-1]
        b1, b2, b3 = (abs(x["c"] - x["o"]) for x in (a1, a2, a3))
        if a1["c"] < a1["o"] and b1 >= 0.6 * a and b2 <= 0.4 * b1 \
                and a3["c"] > a3["o"] and b3 >= 0.6 * a \
                and a3["c"] >= (a1["o"] + a1["c"]) / 2:
            out.append(("morning_star", "Morning star", 1, 68,
                        "Big red candle, small stalled candle, then a big "
                        "green candle recovering past the midpoint — a "
                        "three-candle bottoming sequence."))
        if a1["c"] > a1["o"] and b1 >= 0.6 * a and b2 <= 0.4 * b1 \
                and a3["c"] < a3["o"] and b3 >= 0.6 * a \
                and a3["c"] <= (a1["o"] + a1["c"]) / 2:
            out.append(("evening_star", "Evening star", -1, 68,
                        "Big green candle, small stalled candle, then a "
                        "big red candle giving back past the midpoint — "
                        "a three-candle topping sequence."))
    return [{"name": name, "label": label, "direction": d,
             "confidence": int(conf(base, d)), "context": ctx,
             "near_support": near_sup, "near_resistance": near_res,
             "idx": len(candles) - 1, "t": c["t"],
             "text": f"{text} Context: {ctx}. The last candle may "
                     f"still be forming, so this can change before "
                     f"the close."}
            for name, label, d, base, text in out]


# ------------------------------------------------------------------
# market structure: BOS / CHoCH / FVG / supply-demand
# ------------------------------------------------------------------
def market_structure(candles, sw, trend_dir, a):
    n = len(candles)
    price = candles[-1]["c"]
    events = []
    highs = [s for s in sw if s["kind"] == "H"]
    lows = [s for s in sw if s["kind"] == "L"]
    # BOS / CHoCH: most recent close through a prior swing, last 10 bars
    for i in range(max(1, n - 10), n):
        cl, pcl = candles[i]["c"], candles[i - 1]["c"]
        prior_h = [s for s in highs if s["idx"] < i - 1]
        prior_l = [s for s in lows if s["idx"] < i - 1]
        if prior_h:
            lvl = prior_h[-1]["price"]
            if pcl <= lvl < cl:
                kind = "BOS" if trend_dir >= 0 else "CHoCH"
                events.append({
                    "kind": kind, "direction": 1, "idx": i,
                    "t": candles[i]["t"], "level": lvl,
                    "text": (f"{'Break of structure' if kind == 'BOS' else 'Change of character'} "
                             f"up: close above the prior swing high. "
                             f"{'Trend continuation evidence.' if kind == 'BOS' else 'First sign the downtrend structure is breaking.'}")})
        if prior_l:
            lvl = prior_l[-1]["price"]
            if pcl >= lvl > cl:
                kind = "BOS" if trend_dir <= 0 else "CHoCH"
                events.append({
                    "kind": kind, "direction": -1, "idx": i,
                    "t": candles[i]["t"], "level": lvl,
                    "text": (f"{'Break of structure' if kind == 'BOS' else 'Change of character'} "
                             f"down: close below the prior swing low. "
                             f"{'Trend continuation evidence.' if kind == 'BOS' else 'First sign the uptrend structure is breaking.'}")})
    events = events[-3:]
    # fair value gaps (3-candle imbalance), unfilled only, last 60 bars
    fvgs = []
    for i in range(max(2, n - 60), n):
        c0, c2 = candles[i - 2], candles[i]
        if c2["l"] > c0["h"] + 0.05 * a:      # bullish gap
            lo, hi = c0["h"], c2["l"]
            filled = any(candles[j]["l"] <= lo for j in range(i + 1, n))
            if not filled:
                fvgs.append({"kind": "bullish_fvg", "direction": 1,
                             "idx": i - 1, "t": candles[i - 1]["t"],
                             "lo": lo, "hi": hi,
                             "text": "Bullish fair value gap: price moved "
                                     "up so fast a price band was skipped; "
                                     "price often revisits it. Unfilled."})
        elif c2["h"] < c0["l"] - 0.05 * a:    # bearish gap
            lo, hi = c2["h"], c0["l"]
            filled = any(candles[j]["h"] >= hi for j in range(i + 1, n))
            if not filled:
                fvgs.append({"kind": "bearish_fvg", "direction": -1,
                             "idx": i - 1, "t": candles[i - 1]["t"],
                             "lo": lo, "hi": hi,
                             "text": "Bearish fair value gap: price moved "
                                     "down so fast a price band was "
                                     "skipped; price often revisits it. "
                                     "Unfilled."})
    fvgs = fvgs[-3:]
    # supply / demand zones: tight base before an impulse >= 2 ATR
    zones = []
    closes = [c["c"] for c in candles]
    for i in range(3, n - 3):
        base = candles[i - 2:i + 1]
        base_range = max(c["h"] for c in base) - min(c["l"] for c in base)
        if base_range > 1.0 * a:
            continue
        move = closes[min(i + 4, n - 1)] - closes[i]
        if abs(move) < 2.0 * a:
            continue
        direction = 1 if move > 0 else -1
        lo = min(c["l"] for c in base)
        hi = max(c["h"] for c in base)
        broken = price < lo - 0.25 * a if direction > 0 else \
            price > hi + 0.25 * a
        if broken:
            continue
        tested = any(lo <= candles[j]["l"] <= hi or
                     lo <= candles[j]["h"] <= hi
                     for j in range(i + 5, n))
        zones.append({"kind": "demand" if direction > 0 else "supply",
                      "direction": direction, "idx": i,
                      "t": candles[i]["t"], "lo": lo, "hi": hi,
                      "state": "tested" if tested else "fresh",
                      "text": (f"{'Demand' if direction > 0 else 'Supply'} "
                               f"zone: a tight base price launched "
                               f"{'up' if direction > 0 else 'down'} from. "
                               f"{'Already revisited once.' if tested else 'Not yet revisited — fresher zones tend to react more.'}")})
    # keep nearest fresh/tested zone each side
    zones.sort(key=lambda z: abs((z["lo"] + z["hi"]) / 2 - price))
    kept, seen = [], set()
    for z in zones:
        if z["kind"] in seen:
            continue
        seen.add(z["kind"])
        kept.append(z)
    seq = [s["label"] for s in sw[-6:]]
    return {"swing_seq": seq, "events": events, "fvgs": fvgs,
            "zones": kept}


# ------------------------------------------------------------------
# volume read
# ------------------------------------------------------------------
def volume_read(candles):
    if len(candles) < 25:
        return {"label": "unknown", "ratio": None,
                "text": "Not enough candles for a volume read."}
    vols = [c["v"] for c in candles]
    recent = sum(vols[-5:]) / 5
    base = sum(vols[-25:-5]) / 20
    ratio = recent / base if base > 0 else None
    if ratio is None:
        return {"label": "unknown", "ratio": None,
                "text": "Volume data unavailable."}
    label = "expanding" if ratio >= 1.4 else \
        "quiet" if ratio <= 0.65 else "normal"
    text = (f"Volume is {label}: the last 5 candles traded "
            f"{ratio:.1f}x the prior 20-candle average. "
            + ("Breaks on expanding volume hold more often than "
               "breaks on quiet volume." if label == "expanding"
               else "Quiet volume makes any break less trustworthy."
               if label == "quiet" else
               "Nothing unusual — volume neither confirms nor "
               "contradicts the move."))
    return {"label": label, "ratio": round(ratio, 2), "text": text}


# ------------------------------------------------------------------
# analyze one timeframe
# ------------------------------------------------------------------
def analyze(candles_in, tf="15m"):
    candles = normalize(candles_in)
    if len(candles) < 40:
        return {"tf": tf, "ok": False, "n": len(candles),
                "text": "Not enough candles to read this chart."}
    a = atr(candles) or (candles[-1]["c"] * 0.002)
    sw = swings(candles)
    trend = trend_read(candles, sw, a)
    sr = support_resistance(candles, sw, a)
    patterns = []
    patterns += _detect_double(candles, sw, a)
    patterns += _detect_head_shoulders(candles, sw, a)
    patterns += _detect_trendline_shapes(candles, sw, a)
    patterns += _detect_flag(candles, a)
    patterns += _detect_breakout(candles, sr, a)
    # drop invalidated noise unless it is the only read; sort by
    # state quality then confidence
    rank = {"confirmed": 0, "developing": 1, "failed": 2, "invalidated": 3}
    patterns.sort(key=lambda p: (rank[p["state"]], -p["confidence"]))
    patterns = [p for p in patterns if p["state"] != "invalidated"][:5]
    formations = candlestick_formations(candles, trend["direction"], sr, a)
    structure = market_structure(candles, sw, trend["direction"], a)
    vol = volume_read(candles)
    price = candles[-1]["c"]

    # shadow vote: confirmed patterns weigh most, developing less,
    # failed patterns vote against their original direction.
    vote, weight = 0.0, 0.0
    for p in patterns:
        w = {"confirmed": 1.0, "developing": 0.45, "failed": 0.7}.get(
            p["state"], 0.3) * (p["confidence"] / 100)
        d = -p["direction"] if p["state"] == "failed" else p["direction"]
        vote += d * w
        weight += w
    for f in formations:
        w = 0.35 * f["confidence"] / 100
        vote += f["direction"] * w
        weight += w
    for e in structure["events"]:
        vote += e["direction"] * 0.4
        weight += 0.4
    vote += trend["direction"] * 0.5 * trend["strength"]
    weight += 0.5
    value = max(-1.0, min(1.0, vote / weight)) if weight else 0.0

    annotations = []
    for p in patterns[:3]:
        for ln in p["lines"]:
            annotations.append({**ln, "label": p["label"],
                                "state": p["state"],
                                "direction": p["direction"]})
        for z in p["zones"]:
            annotations.append({**z, "label": p["label"],
                                "state": p["state"],
                                "direction": p["direction"]})
    for z in structure["zones"]:
        annotations.append({"t1": z["t"], "t2": candles[-1]["t"],
                            "lo": z["lo"], "hi": z["hi"],
                            "kind": z["kind"] + "_zone",
                            "label": z["kind"].capitalize() + " zone",
                            "direction": z["direction"]})
    for g in structure["fvgs"]:
        annotations.append({"t1": g["t"], "t2": candles[-1]["t"],
                            "lo": g["lo"], "hi": g["hi"], "kind": "fvg",
                            "label": "Fair value gap",
                            "direction": g["direction"]})

    result = {
        "tf": tf, "ok": True, "n": len(candles), "price": price,
        "atr": a, "trend": trend, "sr": sr, "patterns": patterns,
        "formations": formations, "structure": structure,
        "volume": vol, "swings": sw[-12:], "annotations": annotations,
        "value": round(value, 3),
        "direction": 1 if value >= 0.15 else -1 if value <= -0.15 else 0,
    }
    result["reader"] = chart_reader(result)
    return result


def _fmt(p):
    if p is None:
        return "n/a"
    if abs(p) >= 1000:
        return f"${p:,.0f}"
    if abs(p) >= 10:
        return f"${p:,.2f}"
    if abs(p) >= 0.1:
        return f"${p:,.4f}"
    return f"${p:,.6f}"


def chart_reader(r, mtf=None):
    """Structured plain-English explanation generated ONLY from the
    deterministic outputs above. This is the text Ask AI is grounded
    in; the LLM may rephrase it but must not add patterns."""
    if not r.get("ok"):
        return {"sections": {}, "text": r.get("text", "No read available."),
                "watch": [], "invalidation": None}
    tf = r["tf"]
    sections = {}
    sections["trend"] = f"{TF_LABEL.get(tf, tf)} chart: {r['trend']['text']}"
    st = r["structure"]
    bits = [f"Swing sequence {'/'.join(st['swing_seq'][-4:]) or 'unclear'} "
            f"(HH/HL = higher highs/lows, LH/LL = lower highs/lows)."]
    for e in st["events"]:
        bits.append(e["text"])
    for z in st["zones"]:
        bits.append(f"{z['kind'].capitalize()} zone {_fmt(z['lo'])}-"
                    f"{_fmt(z['hi'])} ({z['state']}).")
    for g in st["fvgs"]:
        bits.append(f"{'Bullish' if g['direction'] > 0 else 'Bearish'} "
                    f"fair value gap {_fmt(g['lo'])}-{_fmt(g['hi'])}, "
                    f"unfilled.")
    sections["structure"] = " ".join(bits)
    if r["patterns"]:
        pb = []
        for p in r["patterns"]:
            pb.append(
                f"{p['label']} — {p['state'].upper()}"
                + (" (not confirmed; do not treat it as a signal yet)"
                   if p["state"] == "developing" else "")
                + f", geometry fit {p['confidence']}/100 (shape match, "
                  f"not a win rate)"
                + (f", trigger {_fmt(p['trigger'])}"
                   if p["trigger"] is not None else "")
                + (f", invalidation {_fmt(p['invalidation'])}"
                   if p["invalidation"] is not None else "")
                + (f", target estimate {_fmt(p['target_estimate'])} "
                   f"(estimate only)" if p["target_estimate"] is not None
                   else f", target estimates "
                        f"{_fmt(p.get('target_up_estimate'))} up / "
                        f"{_fmt(p.get('target_down_estimate'))} down "
                        f"(estimates only, direction unconfirmed)")
                + ".")
        sections["patterns"] = " ".join(pb)
    else:
        sections["patterns"] = ("No chart pattern detected by the "
                                "deterministic detectors on this "
                                "timeframe. None should be claimed.")
    if r["formations"]:
        sections["candlesticks"] = " ".join(
            f"{f['label']} ({f['context']}, fit {f['confidence']}/100)."
            for f in r["formations"])
    else:
        sections["candlesticks"] = ("No named candlestick formation on "
                                    "the latest candle.")
    sr = r["sr"]
    srb = []
    for l in sr["resistance"]:
        srb.append(f"Resistance {_fmt(l['price'])} "
                   f"({l['dist_pct']:+.2f}%, defended {l['touches']}x)")
    for l in sr["support"]:
        srb.append(f"Support {_fmt(l['price'])} "
                   f"({l['dist_pct']:+.2f}%, defended {l['touches']}x)")
    sections["support_resistance"] = ("; ".join(srb) + "."
                                      if srb else
                                      "No clean support/resistance "
                                      "levels in range.")
    sections["volume"] = r["volume"]["text"]
    watch, invalidation = [], None
    for p in r["patterns"]:
        if p["state"] == "developing" and p["trigger"] is not None:
            watch.append(f"{p['label']}: a close "
                         f"{'above' if p['direction'] >= 0 else 'below'} "
                         f"{_fmt(p['trigger'])} would confirm it; "
                         f"{_fmt(p['invalidation'])} invalidates it.")
        elif p["state"] == "confirmed":
            watch.append(f"{p['label']} is confirmed; a close back "
                         f"through {_fmt(p['trigger'])} would make it a "
                         f"failed pattern.")
            if invalidation is None:
                invalidation = p["invalidation"]
    if sr["resistance"]:
        watch.append(f"Ceiling to beat: {_fmt(sr['resistance'][0]['price'])}.")
    if sr["support"]:
        watch.append(f"Floor to hold: {_fmt(sr['support'][0]['price'])}.")
    sections["what_to_watch"] = " ".join(watch) if watch else \
        "No trigger levels active; wait for structure to form."
    if mtf and mtf.get("ok"):
        sections["confluence"] = mtf["text"]
    order = ["trend", "structure", "patterns", "candlesticks",
             "support_resistance", "volume", "confluence",
             "what_to_watch"]
    text = "\n".join(f"{k.replace('_', ' ').title()}: {sections[k]}"
                     for k in order if k in sections)
    text += ("\nHonesty: pattern confidence is geometry fit, not a "
             "proven win rate. Developing patterns are not confirmed. "
             "Chart intelligence is a shadow read with zero scoring "
             "weight until paper-graded proof earns more.")
    return {"sections": sections, "text": text, "watch": watch,
            "invalidation": invalidation}


# ------------------------------------------------------------------
# multi-timeframe confluence
# ------------------------------------------------------------------
def multi_timeframe(candles_by_tf):
    """candles_by_tf: {tf: candles}. Per-TF trend/pattern/structure,
    weighted confluence score -100..100, conflicts shown plainly."""
    per_tf = {}
    for tf in TF_ORDER:
        if tf in candles_by_tf and candles_by_tf[tf]:
            r = analyze(candles_by_tf[tf], tf)
            if r.get("ok"):
                top = r["patterns"][0] if r["patterns"] else None
                per_tf[tf] = {
                    "trend": r["trend"]["label"],
                    "trend_dir": r["trend"]["direction"],
                    "value": r["value"], "direction": r["direction"],
                    "pattern": (f"{top['label']} ({top['state']})"
                                if top else "none detected"),
                    "pattern_dir": top["direction"] if top else 0,
                    "structure": "/".join(r["structure"]["swing_seq"][-4:]),
                    "analysis": r,
                }
    if not per_tf:
        return {"ok": False, "per_tf": {}, "confluence": 0,
                "text": "No timeframe data available."}
    wsum = sum(TF_WEIGHT[tf] for tf in per_tf)
    score = sum(TF_WEIGHT[tf] * per_tf[tf]["value"]
                for tf in per_tf) / wsum
    direction = 1 if score >= 0.15 else -1 if score <= -0.15 else 0
    agree_w = sum(TF_WEIGHT[tf] for tf in per_tf
                  if direction and per_tf[tf]["direction"] == direction)
    conflicts = []
    for tf in per_tf:
        d = per_tf[tf]["direction"]
        if direction and d and d != direction:
            conflicts.append(
                f"{tf} leans {'up' if d > 0 else 'down'} against the "
                f"overall {'up' if direction > 0 else 'down'} read "
                f"({per_tf[tf]['trend']}, {per_tf[tf]['pattern']}).")
        td = per_tf[tf]["trend_dir"]
        if direction and td and td != direction and d == direction:
            conflicts.append(
                f"{tf} trend is {per_tf[tf]['trend']} even though its "
                f"pattern vote leans the other way.")
    rows = "; ".join(
        f"{tf}: {per_tf[tf]['trend']}, {per_tf[tf]['pattern']}, "
        f"structure {per_tf[tf]['structure'] or 'unclear'}, "
        f"vote {per_tf[tf]['value']:+.2f}"
        for tf in TF_ORDER if tf in per_tf)
    confluence = int(round(score * 100))
    agree_pct = int(round(100 * agree_w / wsum)) if direction else 0
    text = (f"Multi-timeframe confluence {confluence:+d}/100 "
            f"({'up' if direction > 0 else 'down' if direction < 0 else 'mixed / no agreement'}"
            + (f", {agree_pct}% of timeframe weight agrees"
               if direction else "") + f"). {rows}. "
            + ("Conflicts: " + " ".join(conflicts) if conflicts
               else "No timeframe conflicts."))
    return {"ok": True, "per_tf": {tf: {k: v for k, v in d.items()
                                        if k != "analysis"}
                                   for tf, d in per_tf.items()},
            "analyses": {tf: d["analysis"] for tf, d in per_tf.items()},
            "confluence": confluence, "direction": direction,
            "agree_pct": agree_pct, "conflicts": conflicts,
            "text": text}


# ------------------------------------------------------------------
# shadow signal (paper-logged, zero weight)
# ------------------------------------------------------------------
def shadow_signal(candles15, candles_by_tf=None):
    """Shadow-signal dict in the shadow.py shape. Value in [-1, 1]
    from the 15m read, blended with multi-timeframe confluence when
    candles_by_tf is supplied. Zero scoring weight."""
    try:
        r = analyze(candles15, "15m")
        if not r.get("ok"):
            return {"name": "chart_intelligence", "value": None,
                    "direction": "flat",
                    "note": "chart intelligence: not enough candles"}
        value = r["value"]
        mtf = None
        if candles_by_tf:
            mtf = multi_timeframe(candles_by_tf)
            if mtf.get("ok"):
                value = max(-1.0, min(1.0,
                                      0.6 * value + 0.4 * mtf["confluence"] / 100))
        top = r["patterns"][0] if r["patterns"] else None
        note = (f"chart intelligence 15m {r['trend']['label']}, "
                + (f"{top['label']} {top['state']} "
                   f"(fit {top['confidence']}/100)"
                   if top else "no pattern detected")
                + (f", confluence {mtf['confluence']:+d}/100"
                   if mtf and mtf.get("ok") else "")
                + " — shadow, zero weight, developing is not confirmed")
        return {"name": "chart_intelligence", "value": round(value, 3),
                "direction": "up" if value > 0.05 else
                "down" if value < -0.05 else "flat",
                "note": note[:240],
                "pattern": top["name"] if top else None,
                "pattern_state": top["state"] if top else None,
                "pattern_confidence": top["confidence"] if top else None,
                "trend": r["trend"]["label"],
                "confluence": mtf["confluence"] if mtf and mtf.get("ok")
                else None,
                "formations": ",".join(f["name"]
                                       for f in r["formations"]) or None}
    except Exception as e:  # failure-isolated like other shadows
        return {"name": "chart_intelligence", "value": None,
                "direction": "flat",
                "note": f"chart intelligence unavailable: {e}"[:160]}


# ------------------------------------------------------------------
# historical performance: walk-forward backtest on cached candles
# ------------------------------------------------------------------
def backtest(candles_in, tf="15m", horizon=16, step=4, window=120):
    """Walk forward: analyze the trailing window, record each
    pattern (deduped per pattern+state within `horizon` bars), then
    grade direction over the next `horizon` bars and whether the
    target estimate was reached before invalidation.

    Honest limits: overlapping windows, one market regime per
    series, detection uses the last (possibly forming) candle the
    same way the live read does. Developing patterns are graded on
    their expected direction even though they never triggered —
    that is the point: it measures anticipatory value, and it is
    reported separately from confirmed patterns."""
    candles = normalize(candles_in)
    stats = {}
    baseline = [0, 0]
    last_seen = {}
    a_full = atr(candles) or 1.0
    for i in range(window, len(candles) - horizon, step):
        r = analyze(candles[i - window:i], tf)
        if not r.get("ok"):
            continue
        entry = candles[i - 1]["c"]
        exit_c = candles[i - 1 + horizon]["c"]
        baseline[1] += 1
        baseline[0] += int(exit_c > entry)
        fut = candles[i:i + horizon]
        for p in r["patterns"]:
            if p["direction"] == 0:
                continue
            key = (p["name"], p["state"])
            if i - last_seen.get(key, -10 ** 9) < horizon:
                continue
            last_seen[key] = i
            hit = (exit_c > entry) == (p["direction"] > 0)
            move_atr = p["direction"] * (exit_c - entry) / a_full
            race = None
            if p["target_estimate"] is not None and \
                    p["invalidation"] is not None:
                race = 0
                for c in fut:
                    if p["direction"] > 0:
                        if c["l"] <= p["invalidation"]:
                            race = -1
                            break
                        if c["h"] >= p["target_estimate"]:
                            race = 1
                            break
                    else:
                        if c["h"] >= p["invalidation"]:
                            race = -1
                            break
                        if c["l"] <= p["target_estimate"]:
                            race = 1
                            break
            s = stats.setdefault(key, {"n": 0, "hits": 0, "move_atr": 0.0,
                                       "race_win": 0, "race_loss": 0,
                                       "race_none": 0})
            s["n"] += 1
            s["hits"] += int(hit)
            s["move_atr"] += move_atr
            if race == 1:
                s["race_win"] += 1
            elif race == -1:
                s["race_loss"] += 1
            elif race == 0:
                s["race_none"] += 1
    rows = []
    for (name, state), s in sorted(stats.items(),
                                   key=lambda kv: -kv[1]["n"]):
        rows.append({"pattern": name, "state": state, "n": s["n"],
                     "hit_pct": round(100 * s["hits"] / s["n"], 1)
                     if s["n"] else None,
                     "avg_move_atr": round(s["move_atr"] / s["n"], 3)
                     if s["n"] else None,
                     "target_first": s["race_win"],
                     "invalidation_first": s["race_loss"],
                     "neither": s["race_none"]})
    return {"tf": tf, "horizon_bars": horizon, "step": step,
            "windows": baseline[1],
            "baseline_up_pct": round(100 * baseline[0] / baseline[1], 1)
            if baseline[1] else None,
            "rows": rows}


def pattern_monitor(paper_rows):
    """Aggregate paper-log rows by logged chart_intelligence pattern
    and state. Rows need shadow dict + moved_up bool (grader adds
    the outcome). Returns hit-rate rows with n; empty until the
    shadow has matured windows."""
    stats = {}
    for r in paper_rows or []:
        sh = r.get("shadow") or {}
        name = sh.get("chart_intelligence.pattern")
        state = sh.get("chart_intelligence.pattern_state")
        v = sh.get("chart_intelligence")
        if not name or v is None or "moved_up" not in r:
            continue
        key = (name, state)
        s = stats.setdefault(key, [0, 0])
        s[1] += 1
        s[0] += int(bool(r["moved_up"]) == (v > 0))
    return [{"pattern": k[0], "state": k[1], "wins": v[0], "n": v[1],
             "hit_pct": round(100 * v[0] / v[1], 1) if v[1] else None}
            for k, v in sorted(stats.items(), key=lambda kv: -kv[1][1])]
