"""FANGWIRE 2.0 Part C harness: quant section, ChartScanAI
regime/strategy + accuracy monitor, experiment registry.
Run: python3 test_part_c.py  (node required)"""
import json
import subprocess

import chartscanai as cs

app = open("app/index.html").read()
worker = open("app/worker.template.js").read()

# --- registry sync ---
reg = json.load(open("experiments.json"))
md = open("EXPERIMENTS.md").read()
ids = [e["id"] for e in reg["experiments"]]
assert len(ids) == len(set(ids)), "duplicate experiment ids"
for e in reg["experiments"]:
    assert f"`{e['id']}`" in md, e["id"]
    assert e["status"] in md
    if e["id"] != "core_call":
        assert e["scoring_weight"] == 0, e["id"]
crit = reg["promotion_criteria"]
assert crit["min_decided"] >= 200
assert "cluster" in crit["hit_rate"] and "beat" in crit["beat_the_mid"]
assert "calibration" in crit
assert any("silently" in x for x in reg["no_silent_production_changes"])
print("registry ok:", len(ids), "experiments")

# --- python ChartScanAI regime/strategy ---
rs = cs.regime_strategy({"mom1h": -1.0, "rsi": 25, "pctB": 0.05,
                         "dev": -0.7, "vol_z": 0}, "UP", True, 70)
assert rs["strategy"] == "shift" and rs["regime"] == "trending_down", rs
rs = cs.regime_strategy({"mom1h": 0.1, "rsi": 25, "pctB": 0.05,
                         "dev": -0.7, "vol_z": 0}, "UP", False, 70)
assert rs["strategy"] == "fade" and rs["regime"] == "stretched_down", rs
rs = cs.regime_strategy({"mom1h": 0.0, "rsi": 50, "pctB": 0.5,
                         "dev": 0, "vol_z": -1}, None, False, 10)
assert rs["strategy"] == "sit_out" and rs["regime"] == "quiet_range", rs
print("python regime/strategy ok")

# --- node: worker quant + app quant/monitor ---
wblock = worker[worker.index("// ---------- FANGWIRE 2.0 Part C"):
                worker.index("// ---------- signal computation")]
ablock = app[app.index("/* ===== FANGWIRE 2.0 Part C: quantitative"):
             app.index("function detailHTML")]
csblock = app[app.index("/* ---- FANGWIRE 2.0 Part C: ChartScanAI"):
              app.index("/* ---- combo scoring")]
node_src = """
const clamp=(x,lo=-1,hi=1)=>Math.max(lo,Math.min(hi,x));
const esc=x=>String(x==null?"":x).replace(/&/g,"&amp;").replace(/</g,"&lt;");
const sgn=(v,d=2)=>(v>=0?"+":"")+Number(v).toFixed(d);
const term=(n,l)=>l||n;
let lastSignals=null;
const CHAT_ACCURACY_SNAPSHOT={voices:[{label:"Core call",n:521}]};
""" + wblock + ablock + csblock + """
const mk=(coin,score,f15,f1h,soc)=>({coin,call:score>=0.22?"BUY UP":score<=-0.22?"BUY DOWN":"SIT OUT",
  score,threshold:0.22,fund_15m:f15,fund_1h:f1h,social:soc,agree:soc==null?null:Math.sign(soc)===Math.sign(f15),
  metrics_15m:{rsi:72,vwap_dev_pct:0.6},metrics_1h:{rsi:60},
  social_detail:{authors:12,posts:40},kalshi_status:"live",
  kalshi:{yes_mid:0.58},edge:{model_prob_up:0.64,edge_cents:6,favored_side:"YES",mispriced:true},
  reliability:{score:7},buzz:{level:"none",directional:false},funding_1h:0.0001});
const all=[mk("BTC",0.4,0.5,0.45,0.3),mk("ETH",0.3,0.4,0.3,0.2),
  mk("SOL",-0.1,-0.2,0.3,-0.1),mk("DOGE",0.05,0.05,0.02,null)];
const candles=Array.from({length:30},(_,i)=>({o:100,h:100.3,l:99.8,c:100.1,v:1}));
const q=quantAnalysis(all[0],all,candles);
const qConflict=quantAnalysis(all[2],all,candles);
const html=quantHTML({...all[0],quant:q});
const derived=fwQuantDerived(all[0]);
const alerts=[];
for(let i=0;i<30;i++)alerts.push({coin:i%2?"BTC":"ETH",
  strategy:i%3?"shift":"fade",regime:i%2?"trending_down":"stretched_down",
  strength:55+(i%4)*8,outcome:i<20?(i%4?"right":"wrong"):(i%2?"right":"wrong"),ts:i});
alerts.push({coin:"BTC",strategy:"shift",regime:"trending_down",strength:70,outcome:null});
const mon=csAccuracyMonitor(alerts);
const csrs=csRegimeStrategy({mom1h:-1,rsi:25,pctB:0.05,dev:-0.7,volZ:0},"UP",true,70);
console.log(JSON.stringify({q,qConflict,htmlLen:html.length,
  htmlHas:["Regime","relative support","Contradictory evidence",
    "Why is this prediction better than alternatives?",
    "Cross-asset","Uncertainty","Sample size"].map(x=>html.includes(x)),
  derivedSum:derived.strategies.reduce((a,x)=>a+x.support_pct,0),
  mon,csrs,ctx:quantContextLine({...all[0],quant:q})}));
"""
out = subprocess.run(["node", "-e", node_src], capture_output=True,
                     text=True, timeout=30)
assert out.returncode == 0, out.stderr
r = json.loads(out.stdout.strip().splitlines()[-1])
q = r["q"]
assert sum(x["support_pct"] for x in q["strategies"]) == 100, q
assert len(q["strategies"]) == 4 and q["selected_strategy"] == q["strategies"][0]["id"]
assert q["regime"]["id"] in ("trending_up", "volatile_trend_up", "stretched_up"), q["regime"]
assert q["multi_timeframe"]["of"] == 3
assert q["cross_asset"]["of"] == 3 and q["cross_asset"]["btc_direction"] == "UP"
assert q["model_vs_market"]["disagreement_pts"] == 6
assert q["uncertainty"]["sample"]["social_authors"] == 12
assert q["why"] and q["contradictory"]
assert r["qConflict"]["regime"]["id"] == "transition", r["qConflict"]["regime"]
assert all(r["htmlHas"]), r["htmlHas"]
assert r["derivedSum"] == 100
assert "quant=[" in r["ctx"] and "alternative" in r["ctx"]
print("worker+app quant ok:", q["regime"]["label"], q["selected_strategy"],
      [x["support_pct"] for x in q["strategies"]])

mon = r["mon"]
assert mon["coverage"]["fired"] == 31 and mon["coverage"]["graded"] == 30
assert mon["coverage"]["pending"] == 1
assert {x["key"] for x in mon["byCoin"]} == {"BTC", "ETH"}
assert {x["key"] for x in mon["byStrategy"]} == {"shift", "fade"}
assert {x["key"] for x in mon["byRegime"]} == {"trending_down", "stretched_down"}
assert mon["calibration"], mon
assert mon["drift"]["recent_n"] == 20 and "label" in mon["drift"]
assert r["csrs"] == {"regime": "trending_down", "regimeLabel": "Trending down",
                     "strategy": "shift",
                     "strategyLabel": "Against-the-crowd shift"}, r["csrs"]
print("accuracy monitor ok:", mon["overall"], "drift", mon["drift"]["drift_pts"])

# --- wiring present, no fee framing in new UI strings ---
for needle in ["Why is this prediction better than alternatives?",
               "quantHTML(s)", "csAccuracyMonitor", "regimeLabel",
               "strategyLabel"]:
    assert needle in app, needle
assert "quantAnalysis(s,signals" in worker
assert "s.quant=quantAnalysis" in worker
for bad in ["fee-adjusted", "after fees", "breakeven"]:
    assert bad not in ablock and bad not in csblock and bad not in wblock, bad
print("wiring ok")
print("ALL PART C TESTS PASS")
