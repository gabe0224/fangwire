import json,math,statistics,os
COINS=["BTC","ETH","SOL","HYPE","XRP","NEAR","BNB","ZEC"]
BASE="/home/hatch/workspace/crypto-signal-algo/kline_cache"
B={}
def add(n,pred,act):
 s=B.setdefault(n,[0,0,0,0,0,0]);s[1]+=1;s[0]+=pred==act
 if pred:s[3]+=1;s[2]+=act
 else:s[5]+=1;s[4]+=not act
for coin in COINS:
 cs=json.load(open(f"{BASE}/{coin}_15m_730d.json"))["candles"]
 closes=[c[4] for c in cs]; vols=[c[5] for c in cs]
 rets=[0]+[math.log(closes[i]/closes[i-1]) for i in range(1,len(closes))]
 for i in range(400,len(cs)-1):
  w=closes[i-19:i+1];m=statistics.mean(w);sd=statistics.pstdev(w)
  if sd==0:continue
  pctb=(closes[i]-(m-2*sd))/(4*sd)
  v=1 if pctb<0 else -1 if pctb>1 else 0
  if not v:continue
  act=closes[i+1]>=cs[i+1][1]
  # variance ratio VR(4) trailing 96 15m rets: var(sum4)/(4 var1)
  r=rets[i-95:i+1]
  if len(r)==96:
   v1=statistics.pvariance(r)
   r4=[sum(r[j:j+4]) for j in range(0,93,4)]
   vr=statistics.pvariance(r4)/(4*v1) if v1>0 else 1
   add("fade_vr<0.9" if vr<0.9 else "fade_vr0.9-1.1" if vr<=1.1 else "fade_vr>1.1",v>0,act)
  # efficiency ratio 20: |net|/sum|moves|
  moves=[abs(closes[j]-closes[j-1]) for j in range(i-19,i+1)]
  er=abs(closes[i]-closes[i-20])/sum(moves) if sum(moves)>0 else 0
  add("fade_er<0.15_chop" if er<0.15 else "fade_er0.15-0.3" if er<0.3 else "fade_er>=0.3_trend",v>0,act)
  # volume z of extreme candle
  vw=vols[i-47:i]; vm=statistics.mean(vw); vsd=statistics.pstdev(vw)
  vz=(vols[i]-vm)/vsd if vsd>0 else 0
  add("fade_volz>1_climax" if vz>1 else "fade_volz<=1",v>0,act)
  # candle body/range: exhaustion wick? close position in candle
  h,l,o,c=cs[i][2],cs[i][3],cs[i][1],cs[i][4]
  if h>l:
   pos=(c-l)/(h-l)
   # fade up after down extreme: rejection if close off low (pos>0.3); fade down: pos<0.7
   rej=(v>0 and pos>0.3) or (v<0 and pos<0.7)
   add("fade_rejection_close" if rej else "fade_close_at_extreme",v>0,act)
  # two consecutive extremes same side
  w2=closes[i-20:i];m2=statistics.mean(w2);sd2=statistics.pstdev(w2)
  if sd2>0:
   p2=(closes[i-1]-(m2-2*sd2))/(4*sd2)
   same=(v>0 and p2<0) or (v<0 and p2>1)
   add("fade_2nd_consecutive_extreme" if same else "fade_first_extreme",v>0,act)
  # hour bucket UTC
  hr=(cs[i][0]//3600000)%24
  add("fade_US_13-21UTC" if 13<=hr<21 else "fade_quiet_hours",v>0,act)
for k,s in sorted(B.items()):
 print(f"{k:32s} n={s[1]:6d} acc={s[0]/s[1]*100:.2f}% UP {s[2]/max(s[3],1)*100:.1f}%({s[3]}) DOWN {s[4]/max(s[5],1)*100:.1f}%({s[5]})")
