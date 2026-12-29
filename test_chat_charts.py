#!/usr/bin/env python3
"""In-chat chart accuracy tests (the maintainer 2026-12-29: "I want the
in-app Fangwire AI to be able to produce accurate charts" + chart
requests must render an actual visual, never a text description).

Extracts the real chart functions from app/index.html and the
caption verifier from app/worker.template.js, runs them in Node
against known data, and asserts math/labels/intent exactly.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
html = open(os.path.join(HERE, "app", "index.html")).read()
worker = open(os.path.join(HERE, "app", "worker.template.js")).read()


def extract(src, start, end):
    i = src.index(start)
    j = src.index(end, i)
    return src[i:j]


js = r"""
const esc=s=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;");
let selCoin="BTC", lastSignals=null, momData=null;
let __fetch=null;
async function getJSON(url){ return __fetch(url); }
"""
js += extract(html, "const CC_COLORS=", "function parseChatCommands")
js += extract(worker, "const CHAT_FACTS=", "function chatFallback")
js += extract(worker, "function ccNumbersIn", "async function handleChat")

js += r"""
let fails=0;
function eq(name,got,want){
  const g=JSON.stringify(got), w=JSON.stringify(want);
  if(g!==w){ console.log("FAIL",name,"got",g,"want",w); fails++; }
  else console.log("ok",name);
}
function has(name,text,sub){
  if(!String(text).includes(sub)){ console.log("FAIL",name,"missing",JSON.stringify(sub),"in",String(text).slice(0,300)); fails++; }
  else console.log("ok",name);
}
function hasnt(name,text,sub){
  if(String(text).includes(sub)){ console.log("FAIL",name,"should not contain",JSON.stringify(sub)); fails++; }
  else console.log("ok",name);
}

/* --- intent parsing: the maintainer's exact phrasings --- */
eq("picks vs resolution", parseChatChart("Make me a chart with all of our picks against market resolution").type, "accuracy");
eq("chip picks", parseChatChart("Chart our picks vs resolution").type, "accuracy");
eq("btc momentum today", parseChatChart("BTC momentum chart today"),
   {type:"momentum",tf:"15m",today:true,coins:["BTC"]});
eq("momentium typo", parseChatChart("Make a momentium chart for BTC today").type, "momentum");
eq("eth 4h price", parseChatChart("ETH 4h price chart"),
   {type:"price",tf:"4h",today:false,coins:["ETH"]});
eq("compare momentum", parseChatChart("Compare BTC vs SOL momentum").coins, ["BTC","SOL"]);
eq("funding", parseChatChart("Funding chart").type, "funding");
eq("btc volume", parseChatChart("BTC volume chart").type, "volume");
eq("bitcoin name", parseChatChart("show me a bitcoin price chart").coins, ["BTC"]);
eq("dogecoin name", parseChatChart("dogecoin daily chart"),
   {type:"price",tf:"1d",today:false,coins:["DOGE"]});
eq("15 minute tf", parseChatChart("SOL 15 minute chart").tf, "15m");
eq("theory no chart", parseChatChart("what is momentum"), null);
eq("bare chart no default coin", parseChatChart("make me a chart"), null);
eq("bare chart is unparsed request", isUnparsedChartRequest("make me a chart"), true);
eq("theory not unparsed", isUnparsedChartRequest("explain what a chart is"), false);

/* --- price formatting by magnitude + span --- */
eq("btc price", ccFmtPrice(48758.4), "$48,758");
eq("eth price", ccFmtPrice(3412.5), "$3,412.50");
eq("xrp price", ccFmtPrice(2.1234), "$2.123");
eq("doge price", ccFmtPrice(0.04683), "$0.0468");
eq("sub-cent", ccFmtPrice(0.004321), "$0.004321");
eq("axis span btc wide", ccFmtPrice(48758.4, 120), "$48,758");
eq("axis span btc tight", ccFmtPrice(48758.4, 12), "$48,758.4");
eq("axis span doge", ccFmtPrice(0.04683, 0.003), "$0.0468");

/* --- CT timestamps: 2026-12-29T09:49Z = 3:49 AM CT --- */
eq("ct time", ccFmtT(Date.UTC(2026,11,29,9,49), "15m"), "3:49 AM");
has("long span gets date", ccFmtT(Date.UTC(2026,11,29,9,49), "1d"), "Dec 29");

(async()=>{
  const H=3600000, t0=Date.UTC(2026,11,26,0,0);
  // price: first open 100 -> last close 110 = +10.00% exactly
  const candles=Array.from({length:72},(_,i)=>({
    t:t0+i*H, o:100+i*0.1, h:101+i*0.13, l:99+i*0.1,
    c:i===71?110:100.5+i*0.1, v:10, qv:1e6, src:"binance"}));
  __fetch=async()=>({candles, generated_at:Date.now()/1000});
  let r=await buildChatChart({type:"price",tf:"1h",today:false,coins:["BTC"]});
  has("price pct from first open", r.read, "+10.00% from the first candle open");
  has("price source is binance fallback", r.read, "Binance USDT (fallback");
  hasnt("price source not mislabeled coinbase", r.read, "(Coinbase");
  has("price period label", r.read, "last 3 days (72 x 1h candles");
  has("price svg rendered", r.html, "<svg");
  has("price summary grounded", r.summary, "change 10.00%");

  // volume: latest candle must be inside the bars (bucket sums)
  const vc=candles.map((c,i)=>({...c,src:"coinbase",qv:i===71?9e6:1e6}));
  __fetch=async()=>({candles:vc});
  r=await buildChatChart({type:"volume",tf:"1h",today:false,coins:["BTC"]});
  has("volume latest candle", r.read, "latest candle $9.00M");
  has("volume avg", r.read, "$1.11M average");
  has("volume estimate labeled", r.read, "estimated as base volume x candle close");
  has("volume svg", r.html, "<svg");

  // comparison: offset starts align on common timestamps, base=first common close
  const a=Array.from({length:10},(_,i)=>({t:t0+i*H,o:100,h:101,l:99,c:100+i,v:1,qv:1e6,src:"coinbase"}));
  const b=Array.from({length:10},(_,i)=>({t:t0+(i+2)*H,o:50,h:51,l:49,c:50+i*2,v:1,qv:1e6,src:"coinbase"}));
  __fetch=async(url)=>({candles:url.includes("BTC")?a:b});
  r=await buildChatChart({type:"price",tf:"1h",today:false,coins:["BTC","SOL"]});
  // common t0+2h..t0+9h: BTC 102->109 = +6.86%, SOL 50->64 = +28.00%
  has("compare btc pct", r.read, "+6.86%");
  has("compare sol pct", r.read, "+28.00%");
  has("compare same start", r.read, "same candle close");

  // momentum: delta + span + as-of
  const pts=Array.from({length:96},(_,i)=>({t:(t0+i*900000)/1000,m:-40+i}));
  momData={generated_at:Date.now()/1000,coins:{BTC:{points:pts,current:55,label:"Strong Up",source:"coinbase"}}};
  r=await buildChatChart({type:"momentum",tf:"15m",today:true,coins:["BTC"]});
  has("momentum current", r.read, "BTC momentum +55 (Strong Up)");
  has("momentum delta", r.read, "up 95 points");
  has("momentum span", r.read, "last 23.8 hours");
  momData=null;

  // funding: sorted, as-of, decimals
  lastSignals=null; // stale/absent -> refetch, as-of from response
  __fetch=async()=>({generated_at:Date.UTC(2026,11,29,9,49)/1000,signals:[
    {coin:"BTC",funding_1h:0.00012},{coin:"ETH",funding_1h:-0.00008},
    {coin:"SOL",funding_1h:0.00045}]});
  r=await buildChatChart({type:"funding",tf:"1h",today:false,coins:["BTC"]});
  has("funding hi", r.read, "most crowded long SOL 0.0450%/h");
  has("funding lo", r.read, "most negative ETH -0.0080%/h");
  has("funding as of CT", r.read, "as of 3:49 AM CT");
  lastSignals=null;

  // accuracy: snapshot date + bars + core honesty
  r=await buildChatChart({type:"accuracy",tf:"15m",today:false,coins:[]});
  has("accuracy as_of", r.html, CHAT_ACCURACY_SNAPSHOT.as_of);
  has("accuracy best", r.read, CHAT_ACCURACY_VOICES[0].pct.toFixed(1)+"%");
  has("accuracy svg", r.html, "<svg");
  has("accuracy basis", r.read, CHAT_ACCURACY_SNAPSHOT.basis);

  /* --- LLM caption verifier --- */
  const ctx="CHART SHOWN: BTC 1h candles latest $48,758 change 10.00% range $47,000 to $49,000";
  eq("grounded caption passes",
     verifyChartCaption("BTC at $48,758, up 10.00% on the chart.",ctx),
     "BTC at $48,758, up 10.00% on the chart.");
  has("invented number replaced",
     verifyChartCaption("RSI is 71 and support sits at $45,123.",ctx),
     "chart generated above");
  eq("no chart ctx untouched",
     verifyChartCaption("RSI is 71.","live context"), "RSI is 71.");

  console.log(fails?("FAILURES: "+fails):"ALL PASS");
  process.exit(fails?1:0);
})();
"""

with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
    f.write(js)
    path = f.name
try:
    r = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    print(r.stdout, end="")
    print(r.stderr, end="", file=sys.stderr)
    sys.exit(r.returncode)
finally:
    os.unlink(path)
