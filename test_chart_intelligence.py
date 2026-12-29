"""Chart Intelligence tests: synthetic known shapes, states,
candlestick formations, market structure, multi-timeframe
confluence, reader grounding, shadow shape, random-walk
false-positive rate (reported), JS/Python parity.
Run: python3 test_chart_intelligence.py  (node required for parity)"""
import json, math, random, subprocess
import chart_intelligence as ci


def path(points, wick=0.15, vol=100):
    """Piecewise-linear closes: [(0, start), (bars, end), ...]"""
    closes = [points[0][1]]
    for bars, end in points[1:]:
        start = closes[-1]
        for i in range(1, bars + 1):
            closes.append(start + (end - start) * i / bars)
    return [{"t": i * 900000, "o": closes[i - 1] if i else c,
             "h": max(closes[i - 1] if i else c, c) + wick,
             "l": min(closes[i - 1] if i else c, c) - wick,
             "c": c, "v": vol} for i, c in enumerate(closes)]


def find(r, name):
    return next((p for p in r["patterns"] if p["name"] == name), None)


SHAPES = {
    "double_top": [(0, 90), (15, 110), (12, 100), (12, 110), (8, 104)],
    "double_bottom": [(0, 110), (15, 90), (12, 100), (12, 90), (10, 96)],
    "head_and_shoulders": [(0, 95), (10, 108), (8, 100), (10, 115),
                           (8, 100), (10, 108), (8, 103)],
    "inverse_head_and_shoulders": [(0, 105), (10, 92), (8, 100),
                                   (10, 85), (8, 100), (10, 92), (8, 97)],
    "bull_flag": [(0, 100), (30, 101), (6, 115), (10, 112)],
    "bear_flag": [(0, 115), (30, 114), (6, 100), (10, 103)],
    "breakout_up": [(0, 100), (40, 101), (3, 108)],
    "breakout_down": [(0, 100), (40, 99), (3, 92)],
}
_tri = [(0, 100)]
for i in range(4):
    _tri += [(8, 110), (8, 100 + i * 2.5)]
SHAPES["ascending_triangle"] = _tri
_tri = [(0, 110)]
for i in range(4):
    _tri += [(8, 100), (8, 110 - i * 2.5)]
SHAPES["descending_triangle"] = _tri
_tri = [(0, 105)]
for i in range(4):
    _tri += [(8, 112 - i * 2), (8, 98 + i * 2)]
SHAPES["symmetrical_triangle"] = _tri
_w = [(0, 100)]
for i in range(4):
    _w += [(8, 108 + i * 2), (8, 100 + i * 3.2)]
SHAPES["rising_wedge"] = _w
_w = [(0, 112)]
for i in range(4):
    _w += [(8, 104 - i * 3.2), (8, 112 - i * 2)]
SHAPES["falling_wedge"] = _w
_ch = [(0, 100)]
for i in range(4):
    _ch += [(8, 108 + i * 3), (8, 100 + i * 3)]
SHAPES["ascending_channel"] = _ch
_ch = [(0, 112)]
for i in range(4):
    _ch += [(8, 104 - i * 3), (8, 112 - i * 3)]
SHAPES["descending_channel"] = _ch

for name, pts in SHAPES.items():
    r = ci.analyze(path(pts), "15m")
    p = find(r, name)
    assert p is not None, (name, [(x["name"], x["state"])
                                  for x in r["patterns"]])
    assert 0 <= p["confidence"] <= 100
    assert p["trigger"] is not None and p["invalidation"] is not None
    assert p["target_estimate"] is not None or (
        p.get("target_up_estimate") is not None
        and p.get("target_down_estimate") is not None)
    assert p["lines"], name
    if name.startswith("breakout"):
        assert p["state"] == "confirmed", (name, p["state"])
    else:
        # developing shapes must NEVER be labeled confirmed
        assert p["state"] == "developing", (name, p["state"])
    print(f"shape ok: {name} {p['state']} fit {p['confidence']}")

# confirmed vs failed double top
r = ci.analyze(path([(0, 90), (15, 110), (12, 100), (12, 110),
                     (12, 96)]), "15m")
assert find(r, "double_top")["state"] == "confirmed"
r = ci.analyze(path([(0, 90), (15, 110), (12, 100), (12, 110),
                     (10, 97), (8, 103)]), "15m")
p = find(r, "double_top")
assert p is None or p["state"] in ("failed", "confirmed"), p
# invalidated double top (close above highs) is dropped, not confirmed
r = ci.analyze(path([(0, 90), (15, 110), (12, 100), (12, 110),
                     (6, 114)]), "15m")
p = find(r, "double_top")
assert p is None or p["state"] != "confirmed", p

# failed breakout: wick above range, close back inside
cs = path([(0, 100), (45, 101)])
cs.append({"t": len(cs) * 900000, "o": 101, "h": 106, "l": 100.5,
           "c": 100.8, "v": 300})
r = ci.analyze(cs, "15m")
assert find(r, "failed_breakout_up") is not None, r["patterns"]

# ---- candlestick formations (context-aware) ----
base = path([(0, 110), (40, 100)])
def with_last(extra):
    cs = [dict(c) for c in base]
    for e in extra:
        cs.append({"t": len(cs) * 900000, "v": 150, **e})
    return ci.analyze(cs, "15m")

cases = {
    "bullish_engulfing": [{"o": 100, "h": 100.4, "l": 97.5, "c": 98},
                          {"o": 97.8, "h": 101, "l": 97.6, "c": 100.6}],
    "hammer": [{"o": 100, "h": 100.6, "l": 95, "c": 100.4}],
    "shooting_star": [{"o": 100, "h": 105, "l": 99.6, "c": 99.8}],
    "doji": [{"o": 100, "h": 102, "l": 98, "c": 100.05}],
    "morning_star": [{"o": 104, "h": 104.3, "l": 99.7, "c": 100},
                     {"o": 99.9, "h": 100.4, "l": 99.5, "c": 100.1},
                     {"o": 100.2, "h": 103.4, "l": 100, "c": 103}],
    "bullish_harami": [{"o": 104, "h": 104.3, "l": 99.7, "c": 100},
                       {"o": 101, "h": 101.6, "l": 100.6, "c": 101.4}],
}
for name, extra in cases.items():
    r = with_last(extra)
    got = [f["name"] for f in r["formations"]]
    assert name in got, (name, got)
    f = next(x for x in r["formations"] if x["name"] == name)
    assert f["context"] and "forming" in f["text"]
    print(f"formation ok: {name} ({f['context']}, fit {f['confidence']})")

# ---- market structure ----
r = ci.analyze(path([(0, 100), (20, 110), (12, 104), (8, 112)]), "15m")
assert any(e["kind"] == "BOS" and e["direction"] > 0
           for e in r["structure"]["events"]), r["structure"]
cs = path([(0, 100), (45, 100.5)])
cs += [{"t": len(cs) * 900000, "o": 100.5, "h": 101, "l": 100.2,
        "c": 100.8, "v": 100},
       {"t": (len(cs) + 1) * 900000, "o": 100.8, "h": 104, "l": 100.8,
        "c": 103.8, "v": 400},
       {"t": (len(cs) + 2) * 900000, "o": 103.8, "h": 104.5, "l": 103,
        "c": 104.2, "v": 200}]
r = ci.analyze(cs, "15m")
assert any(g["kind"] == "bullish_fvg" for g in r["structure"]["fvgs"])
assert any(z["kind"] == "demand" for z in r["structure"]["zones"])
assert r["annotations"], "annotations for chart overlay"
print("structure ok: BOS, bullish FVG, demand zone, annotations",
      len(r["annotations"]))

# swing labels HH/HL in an uptrend staircase
r = ci.analyze(path([(0, 100), (10, 108), (6, 104), (10, 114),
                     (6, 110), (10, 120)]), "15m")
seq = r["structure"]["swing_seq"]
assert "HH" in seq and "HL" in seq, seq
assert r["trend"]["direction"] > 0

# ---- multi-timeframe confluence + conflicts ----
up = path([(0, 100), (60, 120)])
dn = path([(0, 120), (60, 100)])
m = ci.multi_timeframe({"5m": up, "15m": up, "1h": up, "4h": up,
                        "1d": up})
assert m["ok"] and m["direction"] > 0 and m["confluence"] > 15
assert not m["conflicts"], m["conflicts"]
m = ci.multi_timeframe({"5m": up, "15m": up, "1h": dn, "4h": dn,
                        "1d": dn})
assert m["direction"] < 0 and m["conflicts"], m["text"]
assert set(m["per_tf"]) == {"5m", "15m", "1h", "4h", "1d"}
print("mtf ok: confluence", m["confluence"], "conflicts",
      len(m["conflicts"]))

# ---- reader grounding ----
r = ci.analyze(path(SHAPES["double_top"]), "15m")
txt = r["reader"]["text"]
assert "DEVELOPING" in txt and "not confirmed" in txt
assert "geometry fit" in txt and "not a proven win rate" in txt
assert "estimate only" in txt
for section in ("Trend", "Structure", "Patterns", "Candlesticks",
                "Support Resistance", "Volume", "What To Watch"):
    assert section + ":" in txt, section
# no pattern claimed when none detected
flat = [{"t": i * 900000, "o": 100, "h": 100.1, "l": 99.9, "c": 100,
         "v": 100} for i in range(80)]
r = ci.analyze(flat, "15m")
if not r["patterns"]:
    assert "No chart pattern detected" in r["reader"]["text"]
print("reader ok")

# ---- shadow signal + monitor ----
sig = ci.shadow_signal(path(SHAPES["double_top"]),
                       {"5m": up, "15m": path(SHAPES["double_top"])})
assert sig["name"] == "chart_intelligence"
assert -1 <= sig["value"] <= 1
assert sig["pattern"] == "double_top"
assert sig["pattern_state"] == "developing"
assert "zero weight" in sig["note"]
rows = [{"shadow": {"chart_intelligence": -0.5,
                    "chart_intelligence.pattern": "double_top",
                    "chart_intelligence.pattern_state": "developing"},
         "moved_up": False},
        {"shadow": {"chart_intelligence": -0.5,
                    "chart_intelligence.pattern": "double_top",
                    "chart_intelligence.pattern_state": "developing"},
         "moved_up": True}]
mon = ci.pattern_monitor(rows)
assert mon == [{"pattern": "double_top", "state": "developing",
                "wins": 1, "n": 2, "hit_pct": 50.0}], mon
print("shadow + monitor ok:", sig["value"], sig["note"][:90])

# ---- random-walk false positives (reported, loosely bounded) ----
random.seed(7)
N, any_pat, any_conf, counts = 200, 0, 0, {}
for _ in range(N):
    p, cs = 100.0, []
    for i in range(120):
        o = p
        p *= math.exp(random.gauss(0, 0.004))
        cs.append({"t": i * 900000, "o": o, "h": max(o, p) * 1.0012,
                   "l": min(o, p) * 0.9988, "c": p, "v": 100})
    r = ci.analyze(cs, "15m")
    any_pat += bool(r["patterns"])
    any_conf += any(x["state"] == "confirmed" for x in r["patterns"])
    for x in r["patterns"]:
        counts[(x["name"], x["state"])] = \
            counts.get((x["name"], x["state"]), 0) + 1
print(f"random walk FP: any pattern {any_pat}/{N} "
      f"({any_pat / N:.0%}), any confirmed {any_conf}/{N} "
      f"({any_conf / N:.0%}) — descriptive detectors fire on noise; "
      f"that is why weight is zero until graded proof")
for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:8]:
    print(f"  FP {k[0]} [{k[1]}]: {v}/{N}")
assert any_conf / N < 0.6  # sanity bound, not a quality claim

# ---- backtest smoke on cached candles ----
d = json.load(open("kline_cache/BTC_15m_730d.json"))
cs = [{"t": c[0], "o": c[1], "h": c[2], "l": c[3], "c": c[4],
       "v": c[5]} for c in d["candles"][-6000:]]
bt = ci.backtest(cs, "15m", horizon=16, step=8)
assert bt["windows"] > 500 and bt["rows"]
assert all(0 <= row["hit_pct"] <= 100 for row in bt["rows"])
print(f"backtest smoke: {bt['windows']} windows, baseline up "
      f"{bt['baseline_up_pct']}%, {len(bt['rows'])} pattern/state rows")

# ---- JS/Python parity (pattern names + states) ----
html = open("app/index.html").read()
start = html.index("/*CI-START*/")
end = html.index("/*CI-END*/") + len("/*CI-END*/")
core = html[start:end]
fixtures = {name: path(pts) for name, pts in SHAPES.items()}
fixtures["btc_cached"] = [{"t": c[0], "o": c[1], "h": c[2], "l": c[3],
                           "c": c[4], "v": c[5]}
                          for c in d["candles"][-120:]]
node_src = core + """
const fixtures = JSON.parse(process.argv[1]);
const out = {};
for (const [name, cs] of Object.entries(fixtures)) {
  const r = ciAnalyze(cs, "15m");
  out[name] = {patterns: r.patterns.map(p => p.name + ":" + p.state),
               formations: r.formations.map(f => f.name),
               trend: r.trend.label, value: r.value};
}
const mtf = ciMultiTimeframe({"5m": fixtures.bull_flag,
  "15m": fixtures.double_top, "1h": fixtures.breakout_up,
  "4h": fixtures.breakout_down, "1d": fixtures.breakout_down});
out.__mtf = {confluence: mtf.confluence, direction: mtf.direction,
             conflicts: mtf.conflicts.length};
console.log(JSON.stringify(out));
"""
proc = subprocess.run(["node", "-e", node_src, json.dumps(fixtures)],
                      capture_output=True, text=True, timeout=60)
assert proc.returncode == 0, proc.stderr
js = json.loads(proc.stdout)
for name, cs in fixtures.items():
    r = ci.analyze(cs, "15m")
    py_pats = [p["name"] + ":" + p["state"] for p in r["patterns"]]
    assert js[name]["patterns"] == py_pats, (name, js[name], py_pats)
    assert js[name]["formations"] == [f["name"] for f in r["formations"]], name
    assert js[name]["trend"] == r["trend"]["label"], name
    assert abs(js[name]["value"] - r["value"]) < 0.01, name
m = ci.multi_timeframe({"5m": fixtures["bull_flag"],
                        "15m": fixtures["double_top"],
                        "1h": fixtures["breakout_up"],
                        "4h": fixtures["breakout_down"],
                        "1d": fixtures["breakout_down"]})
assert js["__mtf"]["confluence"] == m["confluence"], (js["__mtf"], m)
assert js["__mtf"]["direction"] == m["direction"]
assert js["__mtf"]["conflicts"] == len(m["conflicts"])
print("JS/Python parity ok on", len(fixtures), "fixtures + MTF")

print("ALL CHART INTELLIGENCE TESTS PASS")
