#!/usr/bin/env python3
"""Accuracy test for the maintainer 2026-12-29: did deleting the fee/edge filter
help accuracy? Compares directional accuracy of (a) all directional calls,
(b) calls that passed the old edge>=+3c after-fees filter, (c) calls that
filter suppressed -- paper log (Coinbase-graded outcomes) + ChartScanAI
200-day sim. Removing fee *framing* cannot change predictions; removing
the edge *filter* changes which calls surface. This measures that.
"""
import csv, json, math, os, time
import signal_engine as se

HERE = os.path.dirname(os.path.abspath(__file__))


def stats(items):
    """items: (pred_up, up, p_up or None)"""
    n = len(items)
    if not n:
        return "n=0"
    hits = sum(1 for pu, up, _ in items if pu == up)
    up_i = [x for x in items if x[0]]
    dn_i = [x for x in items if not x[0]]
    def hr(xs):
        return f"{sum(1 for pu, up, _ in xs if pu == up)}/{len(xs)}={100*sum(1 for pu, up, _ in xs if pu == up)/len(xs):.1f}%" if xs else "n=0"
    br = [ (p - (1 if up else 0)) ** 2 for _, up, p in items if p is not None]
    b = f" Brier={sum(br)/len(br):.4f}(n={len(br)})" if br else ""
    return f"{hits}/{n}={100*hits/n:.1f}%  UP {hr(up_i)}  DOWN {hr(dn_i)}{b}"


def main():
    rows = [json.loads(l) for l in open(se.PAPER_LOG) if l.strip()]
    rows = [r for r in rows if not se.is_quarantined(r)]
    rows, _ = se.dedupe_rows(rows)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    needed = {}
    for r in rows:
        ct = se._window_close_time(r)
        if ct and ct <= now:
            needed[(r["coin"], ct)] = True
    cache_path = os.path.join(HERE, "grader_cache.json")
    cache = {}
    if os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path))
        except Exception:
            cache = {}
    candles = se._prefetch_window_candles(list(needed), now, cache, cache_path)
    graded = []
    for r in rows:
        ct = se._window_close_time(r)
        c = candles.get((r["coin"], ct)) if ct else None
        if not c or c["c"] == c["o"]:
            continue
        graded.append((r, c["c"] > c["o"]))
    print(f"paper log graded rows: {len(graded)}")

    def sh(r, k):
        return (r.get("shadow") or {}).get(k)

    # voice -> (pred_up or None, p_up or None, own old edge or None)
    def core(r):
        if r.get("call") not in ("BUY UP", "BUY DOWN"):
            return None, r.get("model_prob_up"), r.get("edge_cents")
        return r["call"] == "BUY UP", r.get("model_prob_up"), r.get("edge_cents")

    def prob_voice(key, selective=0.05):
        def f(r):
            p = r.get(key)
            if p is None:
                return None, None, None
            if abs(p - 0.5) < selective:
                return None, p, None
            return p > 0.5, p, None
        return f

    def ai_enh(r):
        # grader definition: selective = |correction|>=2c, direction =
        # correction sign (market-anchored p_up direction is mostly the
        # market favorite, not the voice's own call)
        p = r.get("ai_enhanced_p_up")
        e = sh(r, "ai_enhanced.edge_cents")
        c = sh(r, "ai_enhanced.correction_cents")
        if c is None or abs(c) < 2:
            return None, p, e
        return c > 0, p, e

    def allaboutai(r):
        p = r.get("allaboutai_p_up")
        c = sh(r, "allaboutai_correction.correction_cents")
        if c is None or abs(c) < 2:
            return None, p, None
        return c > 0, p, None

    def trade(r):
        p = sh(r, "trade_model_5w.p_up")
        e = sh(r, "trade_model_5w.edge_cents")
        if p is None or abs(p - 0.5) < 0.05:
            return None, p, e
        return p > 0.5, p, e

    def fade(r):
        v = sh(r, "meanrev_fade")
        if v is None or abs(v) < 0.3:
            return None, None, None
        return v > 0, None, None

    def cryptobert(r):
        p = r.get("ai_p_up")
        if p is None or p == 0.5:
            return None, p, None
        return p > 0.5, p, None

    def cs(tier):
        def f(r):
            v = sh(r, "chartscanai")
            if v is None or abs(v) * 100 < tier:
                return None, None, None
            return v > 0, None, None
        return f

    voices = [
        ("core call", core),
        ("AI-enhanced selective", ai_enh),
        ("AllAboutAI selective", allaboutai),
        ("trade model selective", trade),
        ("LightGBM selective", prob_voice("lgbm_p_up")),
        ("ridge+LightGBM blend selective", prob_voice("lgbm_blend_p_up")),
        ("CryptoBERT direction", cryptobert),
        ("fade |v|>=0.3", fade),
        ("ChartScanAI paper >=55", cs(55)),
        ("ChartScanAI paper >=65", cs(65)),
    ]
    print("\n=== PAPER LOG: all vs passed old edge>=+3c filter vs suppressed ===")
    print("(filter = voice's own logged old edge where it has one, else the")
    print(" row's core logged edge; old edge = model% - ask - est. fee)")
    for name, fn in voices:
        all_i, pass_i, supp_i = [], [], []
        for r, up in graded:
            pu, p, e = fn(r)
            if pu is None:
                continue
            item = (pu, up, p)
            all_i.append(item)
            edge = e if e is not None else r.get("edge_cents")
            if edge is not None and edge >= 3:
                pass_i.append(item)
            else:
                supp_i.append(item)
        print(f"\n{name}")
        print(f"  (a) all directional : {stats(all_i)}")
        print(f"  (b) passed edge>=+3c: {stats(pass_i)}")
        print(f"  (c) suppressed      : {stats(supp_i)}")

    # ChartScanAI 200-day sim: reconstruct old edge from ask + fee formula
    print("\n=== CHARTSCANAI 200-DAY SIM (alerts |score|>=55, enter min 3) ===")
    print("(old edge reconstructed from sim fair value: directional")
    print(" p_fair3% - ask - est. fee >= +3c, the old ENTER condition form)")
    path = os.path.join(HERE, "chartscanai_200day_trades.csv")
    if os.path.exists(path):
        for tier in (55, 65):
            all_i, pass_i, supp_i = [], [], []
            for row in csv.DictReader(open(path)):
                if abs(float(row["score"])) < tier:
                    continue
                pu = row["dir_up"] == "True"
                up = row["up"] == "True"
                item = (pu, up, None)
                all_i.append(item)
                ask = float(row["ask_c"])
                fee = 0.07 * (ask / 100) * (1 - ask / 100) * 100
                pf = float(row["p_fair3"])
                pd = pf if pu else 1 - pf
                if 100 * pd - ask - fee >= 3:
                    pass_i.append(item)
                else:
                    supp_i.append(item)
            print(f"\nChartScanAI sim >={tier}")
            print(f"  (a) all alerts      : {stats(all_i)}")
            print(f"  (b) passed edge>=+3c: {stats(pass_i)}")
            print(f"  (c) suppressed      : {stats(supp_i)}")


if __name__ == "__main__":
    main()
