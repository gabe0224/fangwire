#!/usr/bin/env python3
"""Deep-dive backtests (2026-12-26 research sweep, RESEARCH_DEEP_DIVE.md).

1. Settlement-probability vol estimators (BTC 1m, 180d): current
   48x15m-close sd vs HAR15 vs Parkinson-16 vs blend, Brier at
   minute 5/10, train/test split. Also naive NY-calendar scaling.
2. Fade conditioners (8 coins, 730d 15m): Bollinger %B fade accuracy
   conditioned on jump size, variance ratio, autocorr, signed close-
   location value (CLV), quiet-tape gate. Multiple-comparisons caveat:
   conditioners were screened on this data; train/test consistency is
   the only defence, magnitudes are upper bounds.

Offline, cached data only. Rerun: python3 deep_backtest.py
"""
import json, math, statistics, itertools, os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
def phi(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def vol_backtest():
    d = json.load(open(os.path.join(HERE, "kline_cache/BTC_1m_180d.json")))
    c = d["candles"]; closes = [x[4] for x in c]; times = [x[0] for x in c]
    starts = [i for i in range(60 * 24, len(closes) - 15) if times[i] % 900000 == 0]
    split = int(len(starts) * 0.7)
    # NY calendar factors from train RV (weekday x quarter-hour ET)
    from collections import defaultdict
    cal, allrv = defaultdict(list), []
    for s in starts[:split]:
        rv = sum(math.log(closes[s + j] / closes[s + j - 1]) ** 2 for j in range(15))
        et = datetime.fromtimestamp(times[s] / 1000, tz=timezone.utc).astimezone(ZoneInfo("America/New_York"))
        cal[(et.weekday(), et.hour * 4 + et.minute // 15)].append(rv); allrv.append(rv)
    base = statistics.mean(allrv)
    calf = {k: statistics.mean(v) / base for k, v in cal.items() if len(v) >= 8}
    print("== Settlement vol estimators, BTC 1m 180d, Brier (lower better) ==")
    for minute in (5, 10):
        agg = {}
        for si, s in enumerate(starts):
            strike = closes[s - 1]; y = 1 if closes[s + 14] >= strike else 0
            price = closes[s + minute - 1]
            c15 = [closes[s - 1 - 15 * k] for k in range(96, -1, -1)]
            r15 = [math.log(c15[i] / c15[i - 1]) for i in range(1, len(c15))]
            def rvpm(r): return sum(x * x for x in r) / len(r) / 15
            pk = []
            for k in range(16):
                seg = c[s - 15 * (k + 1):s - 15 * k]
                hi = max(x[2] for x in seg); lo = min(x[3] for x in seg)
                pk.append(math.log(hi / lo) ** 2 / (4 * math.log(2)))
            har = math.sqrt(0.5 * rvpm(r15[-4:]) + 0.3 * rvpm(r15[-24:]) + 0.2 * rvpm(r15[-96:]))
            park = math.sqrt(statistics.mean(pk) / 15)
            et = datetime.fromtimestamp(times[s] / 1000, tz=timezone.utc).astimezone(ZoneInfo("America/New_York"))
            f = calf.get((et.weekday(), et.hour * 4 + et.minute // 15), 1)
            ests = {"current48": statistics.pstdev(r15[-48:]) / math.sqrt(15),
                    "har15": har, "parkinson16": park,
                    "blend_park_har": math.sqrt(0.5 * park ** 2 + 0.5 * har ** 2),
                    "har_calET_half": har * f ** 0.25}
            for name, vol in ests.items():
                vol = max(vol, 0.00005)
                # TWAP variance: sigma^2*(tau-40s) for tau>60s (minutes here)
                var = vol ** 2 * max(15 - minute - 2 / 3, 0.05) + 0.0003 ** 2
                p = phi(math.log(price / strike) / math.sqrt(var))
                key = (name, "test" if si >= split else "train")
                a = agg.setdefault(key, [0.0, 0]); a[0] += (p - y) ** 2; a[1] += 1
        print(f" minute {minute}: " + " | ".join(
            f"{n} train {agg[(n,'train')][0]/agg[(n,'train')][1]:.4f} "
            f"test {agg[(n,'test')][0]/agg[(n,'test')][1]:.4f}"
            for n in sorted(set(k[0] for k in agg),
                            key=lambda n: agg[(n, 'test')][0] / agg[(n, 'test')][1])))

def fade_conditioners():
    coins = ["BTC", "ETH", "SOL", "HYPE", "XRP", "NEAR", "BNB", "ZEC"]
    rows = []
    for coin in coins:
        d = json.load(open(os.path.join(HERE, f"kline_cache/{coin}_15m_730d.json")))
        c = d["candles"]
        closes = [x[4] for x in c]; highs = [x[2] for x in c]; lows = [x[3] for x in c]
        vols = [x[5] for x in c]; n = len(closes); split = int(n * 0.7)
        tr = [0] + [max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]),
                        abs(lows[i] - closes[i - 1])) / closes[i] for i in range(1, n)]
        trpre = list(itertools.accumulate(tr, initial=0))
        atr = lambda i, k: (trpre[i + 1] - trpre[i + 1 - k]) / k
        rets = [0] + [math.log(closes[i] / closes[i - 1]) for i in range(1, n)]
        for i in range(300, n - 1):
            w = closes[i - 19:i + 1]; m = statistics.mean(w); sd = statistics.pstdev(w)
            if not sd: continue
            pctb = (closes[i] - (m - 2 * sd)) / (4 * sd)
            pred = -1 if pctb > 1 else 1 if pctb < 0 else 0
            if not pred: continue
            y = 1 if closes[i + 1] > closes[i] else -1 if closes[i + 1] < closes[i] else 0
            if not y: continue
            r48 = rets[i - 47:i + 1]; rv = statistics.pstdev(r48)
            jump = abs(rets[i]) / rv if rv else 0
            r4 = [math.log(closes[j] / closes[j - 4]) for j in range(i - 47, i + 1)]
            vr = statistics.pvariance(r4) / (4 * statistics.pvariance(r48)) if statistics.pvariance(r48) else 1
            mr = statistics.mean(r48); den = sum((r - mr) ** 2 for r in r48)
            ac = sum((r48[j] - mr) * (r48[j - 1] - mr) for j in range(1, 48)) / den if den else 0
            clv = ((closes[i] - lows[i]) - (highs[i] - closes[i])) / (highs[i] - lows[i]) if highs[i] > lows[i] else 0
            # signed CLV alignment: close near high (clv>0) while fading down = aligned
            clv_aligned = -pred * clv
            rows.append((i >= split, 1 if pred == y else 0, jump, vr, ac,
                         atr(i, 14) / atr(i, 200), clv_aligned))
    print("\n== Fade (%B beyond band) conditioners, 8 coins 730d ==")
    def report(name, fn):
        out = []
        for part in (False, True):
            sel = [r for r in rows if r[0] == part and fn(r)]
            out.append(f"{'test' if part else 'train'} {100*statistics.mean(r[1] for r in sel):.1f}% n={len(sel)}" if sel else "-")
        print(f" {name:26s} " + " | ".join(out))
    report("fade all", lambda r: True)
    report("quiet atrr<0.8", lambda r: r[5] < 0.8)
    report("jump<1 / 1-2 / >=2", lambda r: r[2] < 1)
    report("jump>=2", lambda r: r[2] >= 2)
    report("VR<0.8", lambda r: r[3] < 0.8)
    report("VR>1.2", lambda r: r[3] > 1.2)
    report("autocorr<-0.1", lambda r: r[4] < -0.1)
    report("autocorr>0.1", lambda r: r[4] > 0.1)
    report("CLV aligned>0.6", lambda r: r[6] > 0.6)
    report("CLV aligned<-0.6", lambda r: r[6] < -0.6)
    report("quiet+VR<0.9", lambda r: r[5] < 0.8 and r[3] < 0.9)
    report("quiet+CLV>0.6", lambda r: r[5] < 0.8 and r[6] > 0.6)
    print(f" rows={len(rows)} (note: fade definition here = %B beyond band only; "
          "SHADOW_BACKTEST fade_binary differs slightly)")

if __name__ == "__main__":
    vol_backtest(); fade_conditioners()
