#!/usr/bin/env python3
"""settle-v1 shadow + continuous late-window logger (keyless).

the maintainer relayed external proposal 2026-12-29: better price data over
more signals. No Kalshi API key available -> keyless version:

- P(finish above strike) = 0.75 * Kalshi mid + 0.25 * settlement model
  (starting-guess weights, documented; both parts logged separately so
  weights can be refit on our own windows). Accuracy-only objective.
- Spot = median across public venues (Coinbase/Kraken/Bitstamp/Gemini
  where listed). This is a BRTI *estimate*, NOT BRTI. Kalshi settles on
  60s CF Benchmarks index averages; near the strike the estimate can
  differ from BRTI by basis. Key-ready: if a Kalshi API key is ever
  provided via secure vault flow, swap spot source for the BRTI stream.
- Logger polls minute 8-15 (15s; 5s in final minute), records first
  >=65/75/85% crossing per coin+window, per-minute snapshots, and the
  final-minute closing-average estimate as it forms.
- UNLOCK/REVERSE (the maintainer 2026-12-29): after a 65% lock, opposite
  side >=65% on two consecutive polls or >=75% once appends an
  `unlock` row and re-locks opposite once. Original + final graded.
- Grading vs Kalshi OFFICIAL settled results (public REST `result`).
- Calibration by cutoff, counted in windows (coins cluster).

Usage:
  python3 settle_predictor.py once [--force]   # one poll, print
  python3 settle_predictor.py daemon           # always-running logger
  python3 settle_predictor.py score            # calibration readout
Logs: settle_log.jsonl (crossings/snapshots/final_avg rows)
"""
import json, math, os, statistics, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "settle_log.jsonl")
RESULTS_CACHE = os.path.join(HERE, "settle_results_cache.json")
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "HYPE", "NEAR", "BNB", "ZEC"]
KALSHI = "https://external-api-read.kalshi.com/trade-api/v2"
W_MARKET, W_MODEL = 0.75, 0.25   # starting guess, refit after 200+ windows
BASIS_SD = 0.0004                # BRTI-estimate basis sd (log), guess
CUTOFFS = (0.65, 0.75, 0.85)
UNLOCK_CUTOFF, UNLOCK_FAST, UNLOCK_STREAK = 0.65, 0.75, 2

def _get(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

# ---------- spot estimate (BRTI estimate, not BRTI) ----------
def fetch_spots():
    """{coin: {median, venues{}, dispersion_bp}} keyless public tickers,
    fetched in parallel (poll budget ~15s)."""
    venues = {c: {} for c in COINS}
    def coinbase(c):
        d = _get(f"https://api.exchange.coinbase.com/products/{c}-USD/ticker", 6)
        t = d.get("time")
        if t:
            age = (datetime.now(timezone.utc)
                   - datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds()
            if age > 15:
                raise ValueError(f"stale tick {age:.0f}s")
        return c, "coinbase", (float(d["bid"]) + float(d["ask"])) / 2
    def kraken():
        pairs = "XBTUSD,ETHUSD,SOLUSD,XRPUSD,XDGUSD,NEARUSD,ZECUSD"
        d = _get(f"https://api.kraken.com/0/public/Ticker?pair={pairs}", 6)
        kmap = {"BTC": "XXBTZUSD", "ETH": "XETHZUSD", "SOL": "SOLUSD",
                "XRP": "XXRPZUSD", "DOGE": "XXDGZUSD", "NEAR": "NEARUSD",
                "ZEC": "XZECZUSD"}
        return [(c, "kraken", (float(d["result"][k]["b"][0])
                + float(d["result"][k]["a"][0])) / 2)
                for c, k in kmap.items() if k in d.get("result", {})]
    def bitstamp(c):
        d = _get(f"https://www.bitstamp.net/api/v2/ticker/{c.lower()}usd/", 6)
        return c, "bitstamp", (float(d["bid"]) + float(d["ask"])) / 2
    def gemini(c):
        d = _get(f"https://api.gemini.com/v1/pubticker/{c.lower()}usd", 6)
        return c, "gemini", (float(d["bid"]) + float(d["ask"])) / 2
    jobs = [(coinbase, c) for c in COINS] + [(bitstamp, c) for c in
            ("BTC", "ETH", "SOL", "XRP", "DOGE")] + \
           [(gemini, c) for c in ("BTC", "ETH", "SOL")]
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = [ex.submit(fn, c) for fn, c in jobs] + [ex.submit(kraken)]
        for f in futs:
            try:
                r = f.result()
                for coin, venue, px in (r if isinstance(r, list) else [r]):
                    venues[coin][venue] = px
            except Exception:
                pass
    out = {}
    for c, v in venues.items():
        if not v:
            continue
        vals = sorted(v.values())
        med = statistics.median(vals)
        out[c] = {"median": med, "venues": v, "n_venues": len(v),
                  "dispersion_bp": round(10000 * (vals[-1] - vals[0]) / med, 2) if med else None}
    return out

_vol_cache = {}
def vol_per_min(coin, window_close):
    """Realized vol/min from Coinbase 1m candles, cached per window."""
    key = (coin, window_close)
    if key in _vol_cache:
        return _vol_cache[key]
    vol = None
    try:
        d = _get(f"https://api.exchange.coinbase.com/products/{coin}-USD"
                 f"/candles?granularity=60", 8)
        closes = [float(c[4]) for c in sorted(d)][:120]
        rets = [math.log(closes[i] / closes[i-1]) for i in range(1, len(closes))
                if closes[i-1] > 0]
        if len(rets) >= 30:
            vol = max(math.sqrt(sum(r*r for r in rets) / len(rets)), 0.00005)
    except Exception:
        pass
    _vol_cache[key] = vol
    return vol

def fetch_kalshi(coin):
    try:
        d = _get(f"{KALSHI}/markets?series_ticker=KX{coin}15M&status=open&limit=5", 8)
        now = datetime.now(timezone.utc)
        ms = [m for m in d.get("markets", [])
              if datetime.fromisoformat(m["close_time"].replace("Z", "+00:00")) > now]
        if not ms:
            return None
        m = min(ms, key=lambda x: x["close_time"])
        bid = float(m.get("yes_bid_dollars") or 0)
        ask = float(m.get("yes_ask_dollars") or 1)
        return {"ticker": m["ticker"], "close_time": m["close_time"],
                "open_time": m.get("open_time"), "floor_strike": m.get("floor_strike"),
                "yes_bid": bid, "yes_ask": ask, "yes_mid": round((bid + ask) / 2, 4)}
    except Exception:
        return None

def p_settle_model(spot, strike, vol, minutes_left, final=None):
    """P(closing 60s avg > strike). final={avg_so_far, frac} in last minute:
    known part of average is locked; remaining (1-frac) of the minute
    contributes variance ~ vol^2 * (1-frac)^3 / 3 (avg of Brownian tail)."""
    if not spot or not strike or not vol or minutes_left is None:
        return None
    if final and final.get("frac", 0) > 0:
        f = min(final["frac"], 0.99)
        expected_avg = f * final["avg_so_far"] + (1 - f) * spot
        sd = spot * math.sqrt(vol**2 * (1 - f)**3 / 3 + BASIS_SD**2)
        return phi((expected_avg - strike) / sd)
    # TWAP variance: sigma^2*(tau-40s) for tau>60s (shadow.py HAR model)
    t_eff = max(minutes_left - 2/3, 0.05) if minutes_left > 1 else \
        max(minutes_left**3 / 3.0, 0.01)
    var = vol**2 * t_eff + BASIS_SD**2
    return phi(math.log(spot / strike) / math.sqrt(var))

def predict(coin, kalshi, spot_info, final=None):
    if not kalshi or not spot_info:
        return None
    close = datetime.fromisoformat(kalshi["close_time"].replace("Z", "+00:00"))
    mins_left = (close - datetime.now(timezone.utc)).total_seconds() / 60
    vol = vol_per_min(coin, kalshi["close_time"])
    p_model = p_settle_model(spot_info["median"], kalshi["floor_strike"],
                             vol, mins_left, final)
    mid = kalshi["yes_mid"]
    p = None if p_model is None else W_MARKET * mid + W_MODEL * p_model
    return {"coin": coin, "ticker": kalshi["ticker"],
            "close_time": kalshi["close_time"],
            "minute": round(15 - mins_left, 2), "minutes_left": round(mins_left, 2),
            "strike": kalshi["floor_strike"], "spot_est": spot_info["median"],
            "n_venues": spot_info["n_venues"],
            "venues": sorted(spot_info["venues"]),
            "dispersion_bp": spot_info["dispersion_bp"],
            "kalshi_mid": mid, "yes_bid": kalshi["yes_bid"],
            "yes_ask": kalshi["yes_ask"], "p_model": None if p_model is None else round(p_model, 4),
            "p_up": None if p is None else round(p, 4),
            "vol_bp_min": None if not vol else round(10000 * vol, 2),
            "weights": {"market": W_MARKET, "model": W_MODEL},
            "spot_source": "multi-exchange median (BRTI estimate, not BRTI)"}

# ---------- logger ----------
def _append(row):
    row["ts"] = datetime.now(timezone.utc).isoformat()
    with open(LOG, "a") as f:
        f.write(json.dumps(row) + "\n")

class Logger:
    def __init__(self):
        self.crossed = {}       # (ticker, cutoff) -> True
        self.snapped = set()    # (ticker, minute_int)
        self.final_samples = {} # ticker -> [(ts, spot)]
        self.final_logged = set()
        self.late_logged = set()  # tickers with 2-min end call logged
        self.locks = {}           # ticker -> {up, unlocked, opp_streak}
        self._restore()

    def _restore(self):
        if not os.path.exists(LOG):
            return
        try:
            with open(LOG) as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    if r.get("type") == "crossing":
                        self.crossed[(r["ticker"], r["cutoff"])] = True
                    elif r.get("type") == "snapshot":
                        self.snapped.add((r["ticker"], int(r["minute"])))
                    elif r.get("type") == "final_avg":
                        self.final_logged.add(r["ticker"])
                    elif r.get("type") == "late_call":
                        self.late_logged.add(r["ticker"])
                    elif r.get("type") == "crossing" \
                            and r.get("cutoff", 0) >= 0.65 \
                            and r["ticker"] not in self.locks:
                        self.locks[r["ticker"]] = {
                            "up": r["p_up"] >= 0.5, "unlocked": False,
                            "opp_streak": 0}
                    elif r.get("type") == "unlock":
                        st = self.locks.setdefault(
                            r["ticker"], {"up": r.get("from_up"),
                                          "unlocked": False,
                                          "opp_streak": 0})
                        st["unlocked"] = True
        except Exception:
            pass

    def poll(self, force=False):
        now = datetime.now(timezone.utc)
        minute = now.minute % 15 + now.second / 60
        if not force and minute < 8:
            return []
        spots = fetch_spots()
        with ThreadPoolExecutor(max_workers=9) as ex:
            kalshis = dict(zip(COINS, ex.map(fetch_kalshi, COINS)))
        rows = []
        for coin in COINS:
            k = kalshis.get(coin)
            if not k or coin not in spots:
                continue
            final = None
            if minute >= 14:
                s = self.final_samples.setdefault(k["ticker"], [])
                s.append((now.timestamp(), spots[coin]["median"]))
                # samples in last 60s of window = closing-average forming
                close_ts = datetime.fromisoformat(
                    k["close_time"].replace("Z", "+00:00")).timestamp()
                in_win = [v for ts, v in s if close_ts - 60 <= ts <= close_ts]
                if in_win:
                    frac = min((now.timestamp() - (close_ts - 60)) / 60, 1.0)
                    final = {"avg_so_far": statistics.mean(in_win),
                             "frac": round(frac, 3), "n_samples": len(in_win)}
            pred = predict(coin, k, spots[coin], final)
            if not pred or pred["p_up"] is None:
                continue
            if final:
                pred["final_avg_forming"] = round(final["avg_so_far"], 4)
                pred["final_frac_known"] = final["frac"]
            rows.append(pred)
            if force:
                continue
            # per-minute snapshot minute 8..14
            mi = int(pred["minute"])
            if 8 <= mi <= 14 and (k["ticker"], mi) not in self.snapped:
                self.snapped.add((k["ticker"], mi))
                _append({"type": "snapshot", **pred})
            # first crossing per cutoff
            conf = max(pred["p_up"], 1 - pred["p_up"])
            if not (7 <= pred["minutes_left"] * 60 <= 420):
                conf = 0  # outside evaluate window (live.py: left 2-420s)
            for cut in CUTOFFS:
                if conf >= cut and (k["ticker"], cut) not in self.crossed:
                    self.crossed[(k["ticker"], cut)] = True
                    _append({"type": "crossing", "cutoff": cut,
                             "call": "UP" if pred["p_up"] >= 0.5 else "DOWN",
                             "confidence": round(conf, 4), **pred})
                    if cut == 0.65 and k["ticker"] not in self.locks:
                        self.locks[k["ticker"]] = {
                            "up": pred["p_up"] >= 0.5, "unlocked": False,
                            "opp_streak": 0}
            # unlock/reverse: strong opposite move breaks the lock once
            st = self.locks.get(k["ticker"])
            if st and not st["unlocked"] and conf:
                opp = (1 - pred["p_up"]) if st["up"] else pred["p_up"]
                st["opp_streak"] = st["opp_streak"] + 1 \
                    if opp >= UNLOCK_CUTOFF else 0
                if opp >= UNLOCK_FAST or st["opp_streak"] >= UNLOCK_STREAK:
                    st["unlocked"] = True
                    _append({"type": "unlock",
                             "from_call": "UP" if st["up"] else "DOWN",
                             "to_call": "DOWN" if st["up"] else "UP",
                             "from_up": st["up"],
                             "confidence": round(opp, 4),
                             "reason": ("opposite side reached 75%+"
                                        if opp >= UNLOCK_FAST else
                                        "opposite side held 65%+ on two "
                                        "straight checks"),
                             **pred})
            # 2-minute end call (the maintainer 2026-12-29): first poll inside
            # final 120s with conf>=65% freezes the late call, graded
            # on official result, accuracy by minute. Near-settlement:
            # high hit rate expected, price usually reflects it.
            sec_left = pred["minutes_left"] * 60
            if (0 < sec_left <= 120 and conf >= 0.65
                    and k["ticker"] not in self.late_logged):
                self.late_logged.add(k["ticker"])
                up = pred["p_up"] >= 0.5
                ask = pred["yes_ask"] if up else round(1 - pred["yes_bid"], 4)
                row = {"type": "late_call",
                       "call": "UP" if up else "DOWN",
                       "confidence": round(conf, 4),
                       "ask_cents": round(100 * ask),
                       "sec_left": round(sec_left), **pred}
                _append(row)
                try:
                    import push_alerts
                    push_alerts.maybe_send_late([row])
                except Exception as e:
                    print(f"late push skipped: {e}", file=sys.stderr)
            # final-average estimate just before close
            if minute >= 14.8 and k["ticker"] not in self.final_logged and final:
                self.final_logged.add(k["ticker"])
                _append({"type": "final_avg", **pred})
        return rows

    def daemon(self):
        print(f"settle logger start {datetime.now(timezone.utc).isoformat()} "
              f"pid={os.getpid()}", flush=True)
        while True:
            try:
                now = datetime.now(timezone.utc)
                minute = now.minute % 15 + now.second / 60
                if minute >= 8:
                    rows = self.poll()
                    print(f"{now.isoformat()} minute {minute:.1f} "
                          f"polled {len(rows)} coins", flush=True)
                    time.sleep(5 if minute >= 14 else 15)
                else:
                    # sleep until minute 8 of this window
                    wait = (8 - minute) * 60
                    print(f"{now.isoformat()} minute {minute:.1f} "
                          f"sleeping {wait:.0f}s to minute 8", flush=True)
                    time.sleep(min(wait, 120))
            except Exception as e:
                print(f"poll error: {e}", file=sys.stderr, flush=True)
                time.sleep(20)

# ---------- grading vs official Kalshi results ----------
def fetch_results(tickers):
    cache = {}
    if os.path.exists(RESULTS_CACHE):
        try:
            cache = json.load(open(RESULTS_CACHE))
        except Exception:
            cache = {}
    missing = [t for t in tickers if t not in cache]
    series = sorted({t.split("-")[0] for t in missing})
    for s in series:
        try:
            d = _get(f"{KALSHI}/markets?series_ticker={s}&status=settled&limit=100", 10)
            for m in d.get("markets", []):
                if m.get("result") in ("yes", "no"):
                    cache[m["ticker"]] = {"result": m["result"],
                                          "expiration_value": m.get("expiration_value")}
        except Exception:
            pass
    json.dump(cache, open(RESULTS_CACHE, "w"))
    return cache

def score():
    if not os.path.exists(LOG):
        print("no settle_log.jsonl yet")
        return
    rows = [json.loads(l) for l in open(LOG) if l.strip()]
    crossings = [r for r in rows if r.get("type") == "crossing"]
    snaps = [r for r in rows if r.get("type") == "snapshot"]
    finals = [r for r in rows if r.get("type") == "final_avg"]
    print(f"settle-v1 shadow: {len(crossings)} crossings, {len(snaps)} snapshots, "
          f"{len(finals)} final-avg rows")
    results = fetch_results({r["ticker"] for r in rows})
    print("grading: Kalshi OFFICIAL settled results (public REST)")
    for cut in CUTOFFS:
        graded = [r for r in crossings if r["cutoff"] == cut
                  and r["ticker"] in results]
        if not graded:
            print(f"  cutoff {cut:.0%}: 0 graded yet")
            continue
        hits = [1 if (r["call"] == "UP") == (results[r["ticker"]]["result"] == "yes")
                else 0 for r in graded]
        brier = statistics.mean(
            (r["p_up"] - (1 if results[r["ticker"]]["result"] == "yes" else 0))**2
            for r in graded)
        windows = {}
        for r, h in zip(graded, hits):
            windows.setdefault(r["close_time"], []).append(h)
        win_acc = statistics.mean(statistics.mean(v) for v in windows.values())
        print(f"  cutoff {cut:.0%}: {sum(hits)}/{len(hits)} = "
              f"{100*statistics.mean(hits):.1f}% right, Brier {brier:.4f}, "
              f"{len(windows)} windows (window-mean acc {100*win_acc:.1f}%), "
              f"avg confidence {100*statistics.mean(r['confidence'] for r in graded):.1f}%")
    # 2-minute end calls: accuracy overall + by minute
    lates = [r for r in rows if r.get("type") == "late_call"]
    graded_late = [r for r in lates if r["ticker"] in results]
    print(f"2-min end calls: {len(lates)} logged, {len(graded_late)} graded")
    if graded_late:
        def _hit(r):
            return (r["call"] == "UP") == (results[r["ticker"]]["result"] == "yes")
        hits = [_hit(r) for r in graded_late]
        print(f"  late overall: {sum(hits)}/{len(hits)} = "
              f"{100*statistics.mean(hits):.1f}% right, avg confidence "
              f"{100*statistics.mean(r['confidence'] for r in graded_late):.1f}%, "
              f"avg ask {statistics.mean(r['ask_cents'] for r in graded_late):.0f}c")
        for mi in sorted({int(r["minute"]) for r in graded_late}):
            g = [r for r in graded_late if int(r["minute"]) == mi]
            gh = [_hit(r) for r in g]
            print(f"  late minute {mi}: {sum(gh)}/{len(gh)} = "
                  f"{100*statistics.mean(gh):.1f}% right")
    # unlock/reverse: original vs final on unlocked windows
    unlocks = [r for r in rows if r.get("type") == "unlock"]
    graded_unlocks = [r for r in unlocks if r["ticker"] in results]
    print(f"unlock/reverse: {len(unlocks)} logged, "
          f"{len(graded_unlocks)} graded")
    if graded_unlocks:
        orig = [1 if (r["from_up"] ==
                      (results[r["ticker"]]["result"] == "yes")) else 0
                for r in graded_unlocks]
        final = [1 - x for x in orig]
        print(f"  unlocked windows: original {sum(orig)}/{len(orig)} "
              f"right, final reversed {sum(final)}/{len(final)} right")
    # calibration buckets from snapshots
    graded_snaps = [r for r in snaps if r["ticker"] in results]
    if graded_snaps:
        print("calibration (snapshots): predicted bucket -> actual UP rate")
        for lo in (0.5, 0.6, 0.7, 0.8, 0.9):
            b = [r for r in graded_snaps
                 if lo <= max(r["p_up"], 1 - r["p_up"]) < lo + 0.1]
            if b:
                acc = statistics.mean(
                    1 if (r["p_up"] >= 0.5) == (results[r["ticker"]]["result"] == "yes")
                    else 0 for r in b)
                print(f"  {lo:.0%}-{lo+0.1:.0%}: n={len(b)} actual {100*acc:.1f}%")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "once"
    if cmd == "daemon":
        Logger().daemon()
    elif cmd == "score":
        score()
    else:
        rows = Logger().poll(force="--force" in sys.argv)
        for r in rows:
            print(f"{r['coin']:5s} min {r['minute']:5.1f} p_up {r['p_up']:.3f} "
                  f"(mid {r['kalshi_mid']:.3f} model {r['p_model']}) "
                  f"spot_est {r['spot_est']:.4g} strike {r['strike']} "
                  f"venues {r['n_venues']} disp {r['dispersion_bp']}bp")
        if not rows:
            print("no rows (before minute 8? use --force)")
