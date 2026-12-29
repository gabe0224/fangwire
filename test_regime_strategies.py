#!/usr/bin/env python3
"""FANGWIRE 2.0 Part B tests: regime classifier, 4 strategies,
selector, cross-asset, shadow wiring. Run: python3
test_regime_strategies.py"""
import math, random
import regime_strategies as rs

random.seed(7)
T0 = 1735212600000

def mk_candles(closes, vol=1000.0, spread=0.001):
    out, prev = [], closes[0]
    for i, c in enumerate(closes):
        o = prev
        out.append({"t": T0 + i * 900000, "o": o,
                    "h": max(o, c) * (1 + spread),
                    "l": min(o, c) * (1 - spread), "c": c,
                    "v": vol, "qv": vol * c,
                    "taker_buy_qv": vol * c * 0.5})
        prev = c
    return out

def walk(n, drift, vol, start=100.0):
    p, out = start, []
    for _ in range(n):
        p *= math.exp(drift + random.gauss(0, vol))
        out.append(p)
    return out

# --- strong uptrend classifies bull-ish, momentum setup high ---
up = mk_candles(walk(300, 0.0012, 0.0015))
s = rs.Series(up)
r = rs.regime_at(s, s.n - 1)
assert abs(sum(r["probs"].values()) - 1) < 1e-9, r["probs"]
assert r["top"] in ("strong_bull", "weak_bull", "momentum_driven"), r["top"]
assert r["direction"] > 0.3, r["direction"]
assert r["evidence"], "evidence list must not be empty"
st = rs.strategies(r["features"], r)
assert st["momentum_continuation"]["direction"] == "up"
assert st["momentum_continuation"]["setup_prob"] > 0.45, st
for v in st.values():
    assert 0 <= v["setup_prob"] <= 1 and 0.35 <= v["p_up"] <= 0.65
    assert v["invalidation"]

# --- strong downtrend mirrors ---
dn = mk_candles(walk(300, -0.0012, 0.0015))
s = rs.Series(dn); r = rs.regime_at(s, s.n - 1)
assert r["top"] in ("strong_bear", "weak_bear", "momentum_driven"), r["top"]
assert r["direction"] < -0.3
st = rs.strategies(r["features"], r)
assert st["momentum_continuation"]["direction"] == "down"
assert st["momentum_continuation"]["p_up"] < 0.5

# --- flat tape: sideways/compression share beats strong trend ---
flat = mk_candles([100 + 0.05 * math.sin(i / 3) for i in range(300)])
s = rs.Series(flat); r = rs.regime_at(s, s.n - 1)
assert r["probs"]["sideways"] + r["probs"]["vol_compression"] > \
    r["probs"]["strong_bull"] + r["probs"]["strong_bear"], r["probs"]

# --- mean reversion requires >=2 exhaustion evidences (no auto-fade) ---
# mild drift up, no extreme: MR must stay low
mild = mk_candles(walk(300, 0.0002, 0.001))
s = rs.Series(mild); r = rs.regime_at(s, s.n - 1)
st = rs.strategies(r["features"], r)
if len(st["mean_reversion"]["exhaustion"]) < 2:
    assert st["mean_reversion"]["setup_prob"] <= 0.16, st["mean_reversion"]
# vertical spike at the end: exhaustion evidences stack, MR arms DOWN
closes = walk(290, 0.0, 0.001)
p = closes[-1]
for _ in range(6):
    p *= 1.012; closes.append(p)
spike = mk_candles(closes)
spike[-1]["qv"] *= 4; spike[-1]["v"] *= 4
spike[-1]["h"] = spike[-1]["c"] * 1.01  # rejection wick
s = rs.Series(spike); r = rs.regime_at(s, s.n - 1)
st = rs.strategies(r["features"], r)
assert len(st["mean_reversion"]["exhaustion"]) >= 2, st["mean_reversion"]
assert st["mean_reversion"]["direction"] == "down"
assert st["mean_reversion"]["setup_prob"] > 0.4, st["mean_reversion"]

# --- breakout: compression then close beyond 48h range on volume ---
closes = [100 + 0.03 * math.sin(i / 2) for i in range(290)]
closes += [100.05, 100.1, 100.15, 100.6]  # break up
bo_c = mk_candles(closes, spread=0.0004)
bo_c[-1]["qv"] *= 3; bo_c[-1]["v"] *= 3
s = rs.Series(bo_c); r = rs.regime_at(s, s.n - 1)
st = rs.strategies(r["features"], r)
assert st["breakout"]["triggered"] is True, st["breakout"]
assert st["breakout"]["direction"] == "up"
assert st["breakout"]["setup_prob"] > 0.45, st["breakout"]

# --- no-trade: wide spread + stale forces SIT OUT via selector ---
a = rs.analyze("BTC", up, spread_cents=9, stale_sec=600,
               perf_table={})
assert a["strategies"]["no_trade"]["setup_prob"] >= 0.55, a["strategies"]
assert a["selector"]["action"] == "SIT OUT"
assert a["selector"]["rejected"] and a["selector"]["competing"]
assert abs(sum(a["selector"]["competing"].values()) - 1) < 0.01

# --- selector picks momentum in clean uptrend, rejected reasons exist ---
a = rs.analyze("BTC", up, spread_cents=1, perf_table={})
if a["selector"]["selected"]:
    assert a["selector"]["direction"] == "up"
    assert a["selector"]["p_up"] > 0.5
for name, why in a["selector"]["rejected"].items():
    assert why, name

# --- hist factor: shrunk, capped, needs n>=1000 ---
assert rs._hist_factor({}, "breakout", "sideways") == 1.0
assert rs._hist_factor({"breakout": {"sideways": {"n": 10, "hit": 0.9}}},
                       "breakout", "sideways") == 1.0
f = rs._hist_factor({"breakout": {"sideways": {"n": 50000, "hit": 0.9}}},
                    "breakout", "sideways")
assert 1.0 < f <= 1.15, f

# --- cross-asset: coin = 1.5x BTC moves, lagged one candle ---
btc_closes = walk(300, 0.0, 0.002)
btc = mk_candles(btc_closes)
alt_closes = [50.0]
for i in range(1, 300):
    lag_ret = math.log(btc_closes[i-1] / btc_closes[i-2]) if i >= 2 else 0
    alt_closes.append(alt_closes[-1] * math.exp(1.5 * lag_ret))
alt = mk_candles(alt_closes)
x = rs.cross_asset_features("SOL", alt, btc_candles=btc)
lead = x["leaders"]["BTC"]
assert lead["lag_corr"] > 0.8, lead
assert lead["beta96"] is not None
assert x["spillover"] is not None
# BTC itself uses ETH leader; no leader -> None, never faked
assert rs.cross_asset_features("BTC", btc)["spillover"] is None
x2 = rs.cross_asset_features("BTC", btc, eth_candles=alt)
assert x2["spillover"] is not None and "ETH" in x2["leaders"]

# --- cross_series agrees with direct features (single leader) ---
cs_alt, cs_btc = rs.Series(alt), rs.Series(btc)
ser = rs.cross_series(cs_alt, cs_btc)
assert ser["lag_corr"][-1] > 0.8, ser["lag_corr"][-1]
assert ser["spillover"][-1] is not None

# --- no lookahead: features/regime at i unchanged by future candles ---
full = mk_candles(walk(400, 0.0005, 0.002))
s_full = rs.Series(full)
s_trunc = rs.Series(full[:301])
f1 = s_full.features_at(300); f2 = s_trunc.features_at(300)
for k in f1:
    if isinstance(f1[k], float):
        assert abs(f1[k] - f2[k]) < 1e-9, (k, f1[k], f2[k])

# --- shadow signal shape + compact log fields ---
sig = rs.shadow_signal("SOL", alt, btc_candles15=btc,
                       kalshi={"yes_bid": 0.48, "yes_ask": 0.50})
assert sig["name"] == "regime_selector"
assert sig["value"] is None or -1 <= sig["value"] <= 1
for k in ("regime", "regime_p", "transitioning", "strategy", "p_up",
          "mom_prob", "mr_prob", "bo_prob", "no_trade_p", "spillover"):
    assert k in sig, k
import shadow
assert "regime_selector" not in shadow.CONSENSUS_MEMBERS
compact = shadow.compact_for_log(
    {"signals": [sig], "consensus": {"value": None}})
assert compact["regime_selector"] == sig["value"]
assert "regime_selector.regime" in compact
assert "regime_selector.no_trade_p" in compact
assert "regime_selector.spillover" in compact

# --- short data degrades, never raises ---
sig = rs.shadow_signal("BTC", up[:30])
assert sig["value"] is None and "completed candles" in sig["note"]

# --- liquidation/news proxies stay labeled + low without spikes ---
s = rs.Series(mild); r = rs.regime_at(s, s.n - 1)
assert r["probs"]["liquidation_proxy"] < 0.1
assert r["probs"]["news_proxy"] < 0.1
r2 = rs.classify_regime(r["features"], funding_1h=0.001, buzz_z=6)
assert r2["probs"]["news_proxy"] > r["probs"]["news_proxy"]
assert any("PROXY" in e for e in r2["evidence"])

print("test_regime_strategies: ALL PASS")
