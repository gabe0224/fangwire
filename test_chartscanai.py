"""ChartScanAI tests: reference math, JS/Python parity, candle building.
Run: python3 test_chartscanai.py  (node required for parity)"""
import json, math, subprocess, sys
import chartscanai as cs

# --- reference values (hand-computed) ---
assert cs.ema([1, 1, 1], 9) == [1, 1, 1]
e = cs.ema([0, 10], 9)  # k=0.2 -> 2.0
assert abs(e[1] - 2.0) < 1e-12, e
up = [100 + i for i in range(60)]
assert cs.rsi(up)[-1] > 99
dn = [200 - i for i in range(60)]
assert cs.rsi(dn)[-1] < 1
# RSI reference: alternating +2/-1, alpha=1/14 seeded 0, manual iterate
closes = [100]
for i in range(30):
    closes.append(closes[-1] + (2 if i % 2 == 0 else -1))
g = l = 0.0
for i in range(1, len(closes)):
    d = closes[i] - closes[i - 1]
    g = (g * 13 + max(d, 0)) / 14
    l = (l * 13 + max(-d, 0)) / 14
ref = 100 - 100 / (1 + g / l)
assert abs(cs.rsi(closes)[-1] - ref) < 1e-9
bb = cs.bollinger([10.0] * 25, 20, 2)
assert bb[-1]["mid"] == 10.0 and abs(bb[-1]["pctB"] - 0.5) < 0.01
candles = [{"h": 12, "l": 10, "c": 11, "v": 100},
           {"h": 22, "l": 20, "c": 21, "v": 300}]
assert abs(cs.vwap(candles) - (11 * 100 + 21 * 300) / 400) < 1e-9
assert cs.atr([{"h": 10, "l": 9, "c": 9.5},
               {"h": 11, "l": 10, "c": 10.5}]) == 1.5
line, sig, hist = cs.macd(up)
assert hist[-1] > 0 and line[-1] > 0

# --- synthetic shift setup scores UP strong (mirrors JS harness) ---
def mk(sign):
    arr, p = [], 100.0 if sign > 0 else 50.0
    for i in range(140):
        drift = (-0.06 if i < 120 else -0.34 if i < 138 else 0.12) * sign
        o = p
        p = max(20, p + drift + math.sin(i / 3) * 0.08 * sign)
        arr.append({"t": i * 300000, "o": o, "h": max(o, p) + 0.1,
                    "l": min(o, p) - 0.1, "c": p,
                    "v": 900 if i > 132 else 200})
    return arr

s_up = cs.score(mk(1), flow_share=0.7)
s_dn = cs.score(mk(-1), flow_share=0.3)
assert s_up["dir"] == "UP" and s_up["strength"] >= 55, s_up
assert s_dn["dir"] == "DOWN" and s_dn["strength"] >= 55, s_dn
assert cs.score(mk(1)[:30]) is None

# --- JS/Python parity on identical candles, flow None both sides ---
js = open("app/index.html").read()
start = js.index("function csEma")
end = js.index("/* ---- seeding")
core = js[start:end]
market_js = js[js.index("const MARKETS={"):js.index("/* ---------------- detail")]
node_src = """
const COINS=["BTC","ETH","SOL","XRP","DOGE","HYPE","NEAR","BNB","ZEC"];
const COIN_NAMES={BTC:"Bitcoin",ETH:"Ethereum"};
const esc=x=>String(x);const livePrices={};let lastSignals=null,venueData=null;
const fmtPrice=p=>p.toFixed(2);
const sgn=(v,d=2)=>(v>=0?"+":"")+Number(v).toFixed(d);
const cs={candles:{BTC:{"5m":CANDLES}},flow:{}};
""" + market_js + core + """
const s=csScore("BTC");
console.log(JSON.stringify({score:s.score,dir:s.dir,against:s.against,
  rsi:s.ind.rsi,pctB:s.ind.pctB,parts:s.parts}));
"""
candles = mk(1)
node_src = node_src.replace("CANDLES", json.dumps(candles))
out = subprocess.run(["node", "-e", node_src], capture_output=True,
                     text=True, timeout=30)
assert out.returncode == 0, out.stderr
js_res = json.loads(out.stdout.strip().splitlines()[-1])
py_res = cs.score(candles, flow_share=None)
assert js_res["score"] == py_res["score"], (js_res, py_res["score"])
assert js_res["dir"] == py_res["dir"]
assert abs(js_res["rsi"] - py_res["ind"]["rsi"]) < 1e-9
assert abs(js_res["pctB"] - py_res["ind"]["pctB"]) < 1e-9
print("parity JS/Python score:", js_res["score"], js_res["dir"])

# --- candle building from trades (JS csTick) vs expected buckets ---
tick_js = js[js.index("function csTick"):js.index("/* ---- websocket")]
node_src2 = """
const cs={candles:{BTC:{"1m":[],"5m":[],"15m":[]}},flow:{},price:{}};
""" + tick_js + """
// seed one 5m candle then trades across bucket boundary
cs.candles.BTC["5m"]=[{t:0,o:100,h:100,l:100,c:100,v:10}];
csTick("BTC",101,2,"BUY",60000);
csTick("BTC",99,3,"SELL",120000);
csTick("BTC",102,1,"BUY",300000);
console.log(JSON.stringify(cs.candles.BTC["5m"]));
"""
out = subprocess.run(["node", "-e", node_src2], capture_output=True,
                     text=True, timeout=30)
assert out.returncode == 0, out.stderr
built = json.loads(out.stdout.strip().splitlines()[-1])
assert built[0] == {"t": 0, "o": 100, "h": 101, "l": 99, "c": 99, "v": 15}, built
assert built[1]["t"] == 300000 and built[1]["c"] == 102, built
print("candle building ok:", built)
# --- exact entry timing boundaries (the maintainer 2026-12-28) ---
from datetime import datetime
from zoneinfo import ZoneInfo
base = datetime(2026, 12, 28, 9, 30,
                tzinfo=ZoneInfo("America/Chicago")).timestamp()
cases = [(0,0,"WAIT"),(61,1,"WAIT"),(119,1,"WAIT"),
         (120,2,"ENTER NOW"),(180,3,"ENTER NOW"),(300,5,"ENTER NOW"),
         (359,5,"ENTER NOW"),(360,6,"LATE"),(540,9,"LATE"),
         (599,9,"LATE"),(600,10,"TOO LATE"),(899,14,"TOO LATE"),
         (900,0,"WAIT")]
for off, minute, state in cases:
    t = cs.entry_timing(base + off, strength=70)
    assert t["minute"] == minute and t["state"] == state, (off, t)
    assert t["entry_minute"] == 3
t = cs.entry_timing(base + 78, strength=70)
assert "ENTER at minute 3 (9:33 AM CT) — in 1m 42s" in t["text"], t
t = cs.entry_timing(base + 180, strength=70)
assert t["action"] == "ENTER NOW" and "minute 3 of 15" in t["text"]
assert "window closes 9:45 AM CT" in t["text"], t
# strength bars: >=55 in zone, >=75 late (the maintainer 2026-12-29)
assert cs.entry_timing(base+180,54)["action"] == "WAIT"
assert cs.entry_timing(base+180,55)["action"] == "ENTER NOW"
assert cs.entry_timing(base+420,74)["action"] == "SIT OUT"
assert cs.entry_timing(base+420,75)["action"] == "ENTER NOW"
assert cs.entry_timing(base+420,None)["action"] == "SIT OUT"
t = cs.entry_timing(base + 660, strength=70)
assert "ENTER minute 3 (9:48 AM CT)" in t["text"], t
sig = cs.signal(mk(1), now=base + 180)
assert sig["entry_minute"] == 3 and sig["entry_state"] == "ENTER NOW", sig
assert sig["window_close"] == int(base + 900), sig

# JS timing parity at every boundary
timing_js = js[js.index("const CS_ENTRY_MINUTE"):
               js.index("/* ---- combo scoring")]
node_src3 = """
const COINS=["BTC","ETH","SOL","XRP","DOGE","HYPE","NEAR","BNB","ZEC"];
const COIN_NAMES={BTC:"Bitcoin"};const esc=x=>String(x);
const fmtPrice=p=>p.toFixed(2);const livePrices={};
let lastSignals=null,venueData=null;
""" + market_js + timing_js + """
const base=%d000, out=[];
for(const off of [0,61,119,120,180,300,359,360,420,540,599,600,899,900]){
  const t=csEntryTiming(base+off*1000,70);
  out.push({off,minute:t.minute,state:t.state,action:t.action,
            entryMinute:t.entryMinute,text:t.text});}
console.log(JSON.stringify(out));
""" % int(base)
out = subprocess.run(["node", "-e", node_src3], capture_output=True,
                     text=True, timeout=30)
assert out.returncode == 0, out.stderr
for row in json.loads(out.stdout.strip().splitlines()[-1]):
    py = cs.entry_timing(base + row["off"], strength=70)
    assert row["minute"] == py["minute"], (row, py)
    assert row["state"] == py["state"] and row["action"] == py["action"]
    assert row["entryMinute"] == 3 and row["text"] == py["text"], (row, py)
print("entry timing boundaries + JS/Python parity ok")

# --- market selector: wording, coverage, disagreement, chat parse ---
assert cs.market_action_word("UP", "kalshi") == "BUY YES"
assert cs.market_action_word("DOWN", "kalshi") == "BUY NO"
assert cs.market_action_word("UP", "polymarket_us") == "BUY UP"
assert cs.market_action_word("DOWN", "spot_perp") == "SHORT"
spot = cs.entry_timing(base + 660, 70, market="spot_perp")
assert spot["state"] == "CONTINUOUS" and "no 15m contract window" in spot["text"]
pm = cs.entry_timing(base + 180, None, market="polymarket")
assert "only if setup strength" in pm["text"], pm

market_node = """
const COINS=["BTC","ETH","SOL","XRP","DOGE","HYPE","NEAR","BNB","ZEC"];
const COIN_NAMES={BTC:"Bitcoin",ETH:"Ethereum",NEAR:"NEAR Protocol"};
const esc=x=>String(x);const fmtPrice=p=>Number(p).toFixed(2);
const sgn=(v,d=2)=>(v>=0?"+":"")+Number(v).toFixed(d);
const livePrices={BTC:50000};
let lastSignals={generated_at:Date.now()/1000,signals:[
 {coin:"BTC",price:50000,score:0.5,call:"BUY UP",
  kalshi:{yes_bid:.49,yes_ask:.51,yes_mid:.50,ticker:"KXBTC15M-X"},
  edge:{model_prob_up:.60}},
 {coin:"NEAR",price:2,score:.5,call:"BUY UP",kalshi:null,
  edge:{model_prob_up:.60}}]};
let venueData={coins:{BTC:{venues:[
 {venue:"polymarket",label:"Polymarket",up_bid:.48,up_ask:.50,up_mid:.49,sane:true,slug:"btc-updown-15m-1"},
 {venue:"polymarket_us",label:"Polymarket US",up_bid:.48,up_ask:.50,up_mid:.49,sane:true},
 {venue:"limitless",label:"Limitless",up_bid:.48,up_ask:.50,up_mid:.49,sane:true}]},
 NEAR:{venues:[]}}};
const store={};const localStorage={getItem:k=>store[k]||null,
 setItem:(k,v)=>store[k]=v};
const document={querySelectorAll:()=>[],getElementById:()=>null};
""" + market_js + """
const out={};
out.words=[marketActionWord("UP","kalshi"),marketActionWord("DOWN","kalshi"),
 marketActionWord("UP","polymarket"),marketActionWord("DOWN","spot_perp")];
fwMarket="polymarket";
out.pmEdge=marketEdge("BTC","UP");
out.pmLine=marketLineHTML(lastSignals.signals[0]);
fwMarket="polymarket_us";
out.nearQuote=marketQuote("NEAR");
fwMarket="limitless";
out.solQuote=marketQuote("SOL");
fwMarket="spot_perp";
out.spotEdge=marketEdge("BTC","UP");
out.spotLine=marketLineHTML(lastSignals.signals[0]);
out.link=marketLink("BTC","polymarket");
console.log(JSON.stringify(out));
"""
out = subprocess.run(["node", "-e", market_node], capture_output=True,
                     text=True, timeout=30)
assert out.returncode == 0, out.stderr
m = json.loads(out.stdout.strip().splitlines()[-1])
assert m["words"] == ["BUY YES", "BUY NO", "BUY UP", "SHORT"], m
# model 60% vs PM mid 49% -> disagreement +11pts
assert abs(m["pmEdge"]["edgeCents"] - 11.0) < 1e-9, m
assert "BUY UP 50¢" in m["pmLine"] and "Polymarket" in m["pmLine"], m
assert m["nearQuote"]["available"] is False
assert "no NEAR" in m["nearQuote"]["reason"], m
assert m["solQuote"]["available"] is False
assert "BTC/ETH" in m["solQuote"]["reason"], m
assert m["spotEdge"] is None and "LONG BTC" in m["spotLine"], m
assert m["link"] == "https://polymarket.com/event/btc-updown-15m-1", m
print("market selector wording/coverage/disagreement ok")

# chat commands parse to set_market (aliases consts + parser only)
chat_js = js[js.index("const CHAT_GROUP_ALIASES"):
             js.index("/* ===== In-chat chart generation")]
parse_js = js[js.index("function parseChatCommands"):
              js.index("function executeChatActions")]
acc_js = js[js.index("function isAccuracyChartIntent"):
            js.index("function ccAccuracySVG")]
chat_node = ("const selCoin='BTC';\n" + chat_js + acc_js + parse_js + """
console.log(JSON.stringify([
 parseChatCommands("use Polymarket"),
 parseChatCommands("set market to Polymarket US"),
 parseChatCommands("switch to Kalshi"),
 parseChatCommands("use spot/perp"),
 parseChatCommands("what is polymarket?"),
]));""")
out = subprocess.run(["node", "-e", chat_node], capture_output=True,
                     text=True, timeout=30)
assert out.returncode == 0, out.stderr
cmds = json.loads(out.stdout.strip().splitlines()[-1])
assert cmds[0][0] == {"type": "set_market", "market": "polymarket"}, cmds
assert cmds[1][0] == {"type": "set_market", "market": "polymarket_us"}, cmds
assert cmds[2][0] == {"type": "set_market", "market": "kalshi"}, cmds
assert cmds[3][0] == {"type": "set_market", "market": "spot_perp"}, cmds
assert not any(a.get("type") == "set_market" for a in cmds[4]), cmds
print("chat market commands ok")

# --- realtime strategy builder: plan + state machine + parity ---
plan = cs.strategy_plan(cs.score(mk(1), flow_share=0.7), now=base + 180)
assert plan["state"] == "ENTERED" and plan["dir"] == "UP", plan
assert plan["setup_type"] in ("mean_reversion", "breakout", "momentum")
assert plan["target"] > plan["entry_ref"] > plan["inval"], plan
assert cs.advance_plan(dict(plan), plan["target"] + 1,
                       now=base + 300)["outcome"] == "right"
assert cs.advance_plan(dict(plan), plan["inval"] - 1,
                       now=base + 300)["exit_reason"] == "invalidation hit"
rev = cs.advance_plan(dict(plan), plan["entry_ref"], now=base + 300,
                      strength=70, direction="DOWN")
assert "reversal" in rev["exit_reason"] and rev["outcome"] == "wrong"
timed = cs.advance_plan(dict(plan), plan["entry_ref"] + 1, now=base + 900)
assert timed["exit_reason"] == "time exit at window close"
armed = cs.strategy_plan(cs.score(mk(1), flow_share=0.7), now=base + 30)
assert armed["state"] == "ARMED", armed
assert cs.advance_plan(dict(armed), armed["entry_ref"],
                       now=base + 900)["state"] == "EXPIRED"
sig = cs.signal(mk(1), now=base + 180, edge_by_dir={"UP": 1.0})
assert sig["plan_state"] == "ENTERED" and sig["setup_type"], sig
plan_node = ("""
const COINS=["BTC"];const COIN_NAMES={BTC:"Bitcoin"};
const esc=x=>String(x);const fmtPrice=p=>Number(p).toFixed(2);
const sgn=(v,d=2)=>(v>=0?"+":"")+Number(v).toFixed(d);
const livePrices={};let lastSignals=null,venueData=null;
const cs={candles:{BTC:{"5m":CANDLES}},flow:{BTC:{buy:70,sell:30}},
  sens:55,plans:{},planHistory:[],watched:new Set(["BTC"]),coin:"BTC",
  price:{},lastEval:{},alerts:[]};
const localStorage={getItem:()=>null,setItem:()=>{}};
""" + market_js + core + """
const s=csScore("BTC");
const p=csStrategyPlan(s,BASEMS,"kalshi",null,55);
const ex=csAdvancePlan({...p},p.target+1,BASEMS+120000,null,null);
console.log(JSON.stringify({state:p.state,setupType:p.setupType,
  dir:p.dir,target:p.target,inval:p.inval,entryRef:p.entryRef,
  exit:ex.exitReason,outcome:ex.outcome}));
""").replace("CANDLES", json.dumps(mk(1))).replace(
    "BASEMS", str(int((base + 180) * 1000)))
out = subprocess.run(["node", "-e", plan_node], capture_output=True,
                     text=True, timeout=30)
assert out.returncode == 0, out.stderr
jp = json.loads(out.stdout.strip().splitlines()[-1])
assert jp["state"] == plan["state"] and jp["dir"] == plan["dir"], jp
assert jp["setupType"] == plan["setup_type"], (jp, plan)
assert abs(jp["target"] - plan["target"]) < 1e-9, (jp, plan)
assert abs(jp["inval"] - plan["inval"]) < 1e-9, (jp, plan)
assert jp["exit"] == "target hit" and jp["outcome"] == "right", jp
print("strategy plan builder + state machine + JS/Python parity ok")

print("ALL CHARTSCANAI TESTS PASS")
