import json, math, statistics, os
COINS=["BTC","ETH","SOL","HYPE","XRP","NEAR","BNB","ZEC","DOGE"]
BASE="/home/hatch/workspace/crypto-signal-algo/kline_cache"
def load(c):
    p=f"{BASE}/{c}_15m_730d.json"
    if not os.path.exists(p): return None
    d=json.load(open(p)); return d["candles"]  # [open_ms,o,h,l,c,vol,...]
def adx_series(cs, period=14):
    # Wilder ADX
    n=len(cs); tr=[0]*n; pdm=[0]*n; mdm=[0]*n
    for i in range(1,n):
        h,l,ph,pl,pc=cs[i][2],cs[i][3],cs[i-1][2],cs[i-1][3],cs[i-1][4]
        tr[i]=max(h-l,abs(h-pc),abs(l-pc))
        up,dn=h-ph,pl-l
        pdm[i]=up if up>dn and up>0 else 0
        mdm[i]=dn if dn>up and dn>0 else 0
    adx=[None]*n
    if n<2*period+1: return adx
    str_=sum(tr[1:period+1]); sp=sum(pdm[1:period+1]); sm=sum(mdm[1:period+1])
    dxs=[]
    for i in range(period+1,n):
        str_=str_-str_/period+tr[i]; sp=sp-sp/period+pdm[i]; sm=sm-sm/period+mdm[i]
        if str_==0: dx=0
        else:
            pdi=100*sp/str_; mdi=100*sm/str_
            dx=100*abs(pdi-mdi)/(pdi+mdi) if pdi+mdi>0 else 0
        dxs.append(dx)
        if len(dxs)>=period:
            adx[i]=sum(dxs[-period:])/period if len(dxs)==period else adx[i-1]+(dx-adx[i-1])/period
    return adx
# stats buckets: name -> [wins,n, wins_up,n_up,wins_dn,n_dn]
B={}
def add(name,pred_up,actual_up):
    s=B.setdefault(name,[0,0,0,0,0,0]); s[1]+=1; s[0]+=pred_up==actual_up
    if pred_up: s[3]+=1; s[2]+=actual_up
    else: s[5]+=1; s[4]+=not actual_up
for coin in COINS:
    cs=load(coin)
    if not cs: print("no",coin); continue
    closes=[c[4] for c in cs]
    adx=adx_series(cs)
    # ATR ratio quiet: atr14 / mean atr last 200 approx via TR
    trs=[0]+[max(cs[i][2]-cs[i][3],abs(cs[i][2]-closes[i-1]),abs(cs[i][3]-closes[i-1]))/closes[i] for i in range(1,len(cs))]
    for i in range(220,len(cs)-1):
        w=closes[i-19:i+1]; m=statistics.mean(w); sd=statistics.pstdev(w)
        if sd==0: continue
        pctb=(closes[i]-(m-2*sd))/(4*sd)
        # fade signal graded NEXT candle direction (completed->next, target-aligned)
        v=0
        if pctb>1: v=-1
        elif pctb<0: v=1
        if v==0: continue
        actual=closes[i+1]>=cs[i+1][1]
        a=adx[i]
        atr=sum(trs[i-13:i+1])/14; base=sum(trs[i-199:i+1])/200
        quiet=base>0 and atr/base<0.8
        add("fade_extreme",v>0,actual)
        if a is not None:
            if a<20: add("fade_adx<20_ranging",v>0,actual)
            elif a<25: add("fade_adx20-25",v>0,actual)
            else: add("fade_adx>=25_trending",v>0,actual)
        if quiet: add("fade_quiet_atr",v>0,actual)
        if quiet and a is not None and a<25: add("fade_quiet+adx<25",v>0,actual)
        # variance ratio VR(4): var(4-bar ret)/(4*var(1-bar)) last 96
        # cheap: skip (separate)
for k,s in sorted(B.items()):
    print(f"{k:24s} n={s[1]:6d} acc={s[0]/s[1]*100:.2f}%  UP {s[2]}/{s[3]}={s[2]/max(s[3],1)*100:.1f}%  DOWN {s[4]}/{s[5]}={s[4]/max(s[5],1)*100:.1f}%")
