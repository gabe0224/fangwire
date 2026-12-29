#!/usr/bin/env python3
"""
FANGWIRE 2.0 Part B — regime classifier + 4 strategies + selector +
cross-asset features. SHADOW ONLY, zero scoring weight.

Accuracy-only design (the maintainer 2026-12-29): nothing here touches the core
score / reliability / edge / shadow consensus. It is logged to
paper_log.jsonl as shadow signal `regime_selector` (value = selected
direction x strength, 0.0 = SIT OUT) plus compact fields, and graded by
the existing grader (|value|>=0.3) against the window direction.
Promotion bar (unchanged): >=200 decided paper windows, significantly
>50% AND beat-the-mid. Backtest: regime_strategies_backtest.py,
write-up FANGWIRE_2_0_PART_B.md.

Target alignment: features use COMPLETED 15m candles only and predict
the NEXT 15m candle (close>=open = up, tie settles YES, matching the
grader). The live wrapper drops the in-progress candle by timestamp.

Regime probabilities are softmax shares of transparent additive rule
scores. The regimes overlap in reality (a market can be strong-bull AND
vol-expanding); the softmax forces a relative ranking, so treat the
numbers as "which description fits best", NOT calibrated probabilities
of mutually exclusive states. Same honesty rule for strategy
`setup_prob` (how completely the setup's conditions are met) vs `p_up`
(directional lean, deliberately shrunk toward 0.5, capped [0.35,0.65]).

Liquidation/news regimes are PROXIES only: volume/ATR/funding/buzz
spikes. We have no liquidation tape or news feed in this module; the
labels say "proxy" everywhere they surface.
"""
import json, math, os

REGIMES = ("strong_bull", "weak_bull", "strong_bear", "weak_bear",
           "sideways", "vol_compression", "vol_expansion",
           "mean_reverting", "momentum_driven",
           "liquidation_proxy", "news_proxy")
STRATEGIES = ("momentum_continuation", "mean_reversion", "breakout",
              "no_trade")

def clamp(x, lo=-1.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x

def _c01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x

def _tanh(x):
    return math.tanh(max(-4.0, min(4.0, x)))

# ---------------------------------------------------------------- candles
def normalize(candles):
    """Accept live dict candles {t,o,h,l,c,v,qv,taker_buy_qv} or cached
    list rows [t,o,h,l,c,v,qv,taker_buy_qv]. Returns list of dicts."""
    out = []
    for c in candles or []:
        if isinstance(c, dict):
            qv = c.get("qv") or (c.get("v", 0) * c.get("c", 0))
            out.append({"t": c.get("t"), "o": c["o"], "h": c["h"],
                        "l": c["l"], "c": c["c"], "v": c.get("v", 0),
                        "qv": qv, "tb": c.get("taker_buy_qv")})
        else:
            qv = c[6] if len(c) > 6 and c[6] else c[5] * c[4]
            out.append({"t": c[0], "o": c[1], "h": c[2], "l": c[3],
                        "c": c[4], "v": c[5], "qv": qv,
                        "tb": c[7] if len(c) > 7 else None})
    return out

def completed(candles, now_ms=None):
    """Drop the in-progress 15m candle (live use). Backtests pass
    already-completed slices and skip this."""
    import time
    now_ms = now_ms if now_ms is not None else time.time() * 1000
    done = [c for c in candles
            if c.get("t") is not None and c["t"] + 900000 <= now_ms + 5000]
    return done if len(done) >= 60 else candles[:-1]

class Series:
    """Precomputed indicator arrays + prefix sums so features_at(i) is
    O(1)-ish and a 730d backtest over ~500k windows stays feasible.
    Every array at index i uses candles[0..i] only (no lookahead)."""
    def __init__(self, candles):
        cs = normalize(candles)
        self.cs, self.n = cs, len(cs)
        n = self.n
        self.t = [c["t"] for c in cs]
        self.o = [c["o"] for c in cs]; self.h = [c["h"] for c in cs]
        self.l = [c["l"] for c in cs]; self.c = [c["c"] for c in cs]
        self.qv = [max(c["qv"], 1e-9) for c in cs]
        self.ret = [0.0] * n
        for i in range(1, n):
            if self.c[i-1] > 0 and self.c[i] > 0:
                self.ret[i] = math.log(self.c[i] / self.c[i-1])
        def ema(period):
            k = 2.0 / (period + 1); out = [self.c[0]] * n; e = self.c[0]
            for i in range(1, n):
                e = self.c[i] * k + e * (1 - k); out[i] = e
            return out
        self.ema9, self.ema21, self.ema50 = ema(9), ema(21), ema(50)
        # Wilder ATR% / RSI / ADX+DI in one pass
        self.atr_pct = [0.0] * n; self.rsi = [50.0] * n
        self.adx = [0.0] * n; self.pdi = [0.0] * n; self.mdi = [0.0] * n
        atr = ag = al = 0.0; str_ = sp = sm = 0.0; adx = 0.0; dxn = 0
        for i in range(1, n):
            h, l, pc = self.h[i], self.l[i], self.c[i-1]
            tr = max(h - l, abs(h - pc), abs(l - pc))
            atr = tr if i == 1 else (atr * 13 + tr) / 14
            self.atr_pct[i] = atr / self.c[i] if self.c[i] else 0.0
            d = self.c[i] - pc
            ag = (ag * 13 + max(d, 0)) / 14 if i > 1 else max(d, 0)
            al = (al * 13 + max(-d, 0)) / 14 if i > 1 else max(-d, 0)
            self.rsi[i] = 100.0 if al == 0 and ag > 0 else \
                100 - 100 / (1 + ag / al) if al > 0 else 50.0
            up, dn = h - self.h[i-1], self.l[i-1] - l
            pdm = up if up > dn and up > 0 else 0.0
            mdm = dn if dn > up and dn > 0 else 0.0
            if i <= 14:
                str_ += tr; sp += pdm; sm += mdm
            else:
                str_ -= str_ / 14; str_ += tr
                sp -= sp / 14; sp += pdm
                sm -= sm / 14; sm += mdm
            if str_ > 0:
                p, m = 100 * sp / str_, 100 * sm / str_
                self.pdi[i], self.mdi[i] = p, m
                dx = 100 * abs(p - m) / (p + m) if p + m > 0 else 0.0
                dxn += 1
                adx = dx if dxn == 1 else adx + (dx - adx) / 14
                self.adx[i] = adx
        self.atr_pct[0] = self.atr_pct[1] if n > 1 else 0.0
        # Bollinger(20,2) %B and bandwidth via prefix sums
        def prefix(xs):
            out = [0.0] * (n + 1)
            for i, x in enumerate(xs):
                out[i+1] = out[i] + x
            return out
        self._pc = prefix(self.c)
        self._pc2 = prefix([x * x for x in self.c])
        self.pctb = [0.5] * n; self.bbw = [0.0] * n
        for i in range(n):
            a = max(0, i - 19); m = i - a + 1
            mean = (self._pc[i+1] - self._pc[a]) / m
            var = max((self._pc2[i+1] - self._pc2[a]) / m - mean * mean, 0)
            sd = math.sqrt(var)
            self.bbw[i] = 4 * sd / mean if mean else 0.0
            self.pctb[i] = ((self.c[i] - (mean - 2 * sd)) / (4 * sd)
                            if sd > 0 else 0.5)
        self._patr = prefix(self.atr_pct)
        self._pbbw = prefix(self.bbw)
        self._pret = prefix(self.ret)
        self._pret2 = prefix([x * x for x in self.ret])
        self._pretlag = prefix([0.0] + [self.ret[i] * self.ret[i-1]
                                         for i in range(1, n)])
        self._pqv = prefix(self.qv)
        lqv = [math.log(x) for x in self.qv]
        self._plqv = prefix(lqv); self._plqv2 = prefix([x*x for x in lqv])
        tpqv = [((self.h[i] + self.l[i] + self.c[i]) / 3) * self.qv[i]
                for i in range(n)]
        self._ptpqv = prefix(tpqv)
        self._pabsdc = prefix([0.0] + [abs(self.c[i] - self.c[i-1])
                                        for i in range(1, n)])
        self._phh = prefix([0] + [1 if self.h[i] > self.h[i-1] else 0
                                   for i in range(1, n)])
        self._pll = prefix([0] + [1 if self.l[i] < self.l[i-1] else 0
                                   for i in range(1, n)])
        self._phl = prefix([0] + [1 if self.l[i] > self.l[i-1] else 0
                                   for i in range(1, n)])
        self._plh = prefix([0] + [1 if self.h[i] < self.h[i-1] else 0
                                   for i in range(1, n)])
        self.streak = [0] * n
        for i in range(1, n):
            s = 1 if self.c[i] > self.o[i] else -1 if self.c[i] < self.o[i] else 0
            prev = self.streak[i-1]
            self.streak[i] = prev + s if s and (prev == 0 or
                             (prev > 0) == (s > 0)) else s

    def _mean(self, pref, i, w):
        a = max(0, i - w + 1)
        return (pref[i+1] - pref[a]) / (i - a + 1)

    def features_at(self, i):
        """Feature dict at completed candle i (uses candles <= i)."""
        c, atr_abs = self.c[i], max(self.atr_pct[i] * self.c[i], 1e-12)
        atr_mean = self._mean(self._patr, i, 200)
        bbw_mean = self._mean(self._pbbw, i, 96)
        def rv(w):
            a = max(1, i - w + 1)
            return math.sqrt(max((self._pret2[i+1] - self._pret2[a])
                                 / (i - a + 1), 0))
        rv16, rv96 = rv(16), rv(96)
        sigma = max(rv96, 1e-9)
        # lag-1 autocorrelation of returns, 48 window
        a = max(1, i - 47); m = i - a + 1
        mr = (self._pret[i+1] - self._pret[a]) / m
        var = max((self._pret2[i+1] - self._pret2[a]) / m - mr * mr, 0)
        cov = (self._pretlag[i+1] - self._pretlag[a+1]) / max(m - 1, 1) \
            - mr * mr if m > 2 else 0.0
        autocorr = clamp(cov / var) if var > 0 else 0.0
        # relative volume vs prior 48 (excl. current) + log-vol z
        a48 = max(0, i - 48)
        qv_mean = (self._pqv[i] - self._pqv[a48]) / max(i - a48, 1)
        rel_vol = self.qv[i] / qv_mean if qv_mean > 0 else 1.0
        ml = (self._plqv[i] - self._plqv[a48]) / max(i - a48, 1)
        vl = max((self._plqv2[i] - self._plqv2[a48]) / max(i - a48, 1)
                 - ml * ml, 1e-9)
        vol_z = (math.log(self.qv[i]) - ml) / math.sqrt(vl)
        # VWAP(96) deviation in ATRs
        a96 = max(0, i - 95)
        vwap = ((self._ptpqv[i+1] - self._ptpqv[a96])
                / max(self._pqv[i+1] - self._pqv[a96], 1e-9))
        # efficiency ratio (Kaufman) 20
        denom = self._pabsdc[i+1] - self._pabsdc[max(0, i - 19)]
        er = abs(c - self.c[max(0, i - 20)]) / denom if denom > 0 else 0.0
        # structure: net HH/HL vs LH/LL over last 16
        a16 = max(1, i - 15)
        bull_struct = (self._phh[i+1] - self._phh[a16]
                       + self._phl[i+1] - self._phl[a16])
        bear_struct = (self._plh[i+1] - self._plh[a16]
                       + self._pll[i+1] - self._pll[a16])
        structure = clamp((bull_struct - bear_struct) / 16)
        hi48 = max(self.h[a48:i+1]); lo48 = min(self.l[a48:i+1])
        hi48_prior = max(self.h[a48:i]) if i > a48 else hi48
        lo48_prior = min(self.l[a48:i]) if i > a48 else lo48
        rng = self.h[i] - self.l[i]
        tb = self.cs[i].get("tb")
        return {
            "price": c, "atr_pct": self.atr_pct[i],
            "atr_ratio": self.atr_pct[i] / atr_mean if atr_mean else 1.0,
            "rv_ratio": rv16 / sigma if sigma else 1.0,
            "sigma": sigma, "adx": self.adx[i],
            "di_diff": self.pdi[i] - self.mdi[i],
            "ema_sep_atr": (self.ema9[i] - self.ema21[i]) / atr_abs,
            "ema_slope_atr": (self.ema21[i] - self.ema21[max(0, i-4)])
                             / atr_abs,
            "price_vs_ema21_atr": (c - self.ema21[i]) / atr_abs,
            "price_vs_ema50_atr": (c - self.ema50[i]) / atr_abs,
            "autocorr": autocorr, "rsi": self.rsi[i],
            "rel_vol": rel_vol, "vol_z": vol_z,
            "vwap_dev_atr": (c - vwap) / atr_abs,
            "er": er, "structure": structure, "pctb": self.pctb[i],
            "bbw_ratio": self.bbw[i] / bbw_mean if bbw_mean else 1.0,
            "ret1_z": self.ret[i] / sigma,
            "ret4_z": (math.log(c / self.c[max(0, i-4)])
                       / (sigma * 2)) if i >= 4 else 0.0,
            "ret16_z": (math.log(c / self.c[max(0, i-16)])
                        / (sigma * 4)) if i >= 16 else 0.0,
            "close_pos": (c - self.l[i]) / rng if rng > 0 else 0.5,
            "upper_wick": (self.h[i] - max(c, self.o[i])) / rng
                          if rng > 0 else 0.0,
            "lower_wick": (min(c, self.o[i]) - self.l[i]) / rng
                          if rng > 0 else 0.0,
            "dist_hi48_atr": (hi48_prior - c) / atr_abs,
            "dist_lo48_atr": (c - lo48_prior) / atr_abs,
            "range48_atr": (hi48 - lo48) / atr_abs,
            "streak": self.streak[i],
            "taker_ratio": (tb / self.qv[i]) if tb else None,
        }

# ------------------------------------------------------------- classifier
def classify_regime(f, funding_1h=None, buzz_z=None, evidence=True):
    """Transparent additive rule scores -> softmax shares.
    Returns {probs, top, confidence, transitioning filled by caller,
    evidence, direction, trend_strength}."""
    D = clamp(0.35 * _tanh(f["ema_sep_atr"] / 1.5)
              + 0.25 * _tanh(f["ema_slope_atr"])
              + 0.20 * _tanh(f["di_diff"] / 20)
              + 0.20 * f["structure"])
    T = _c01(0.6 * _c01((f["adx"] - 15) / 25)
             + 0.4 * _c01((f["er"] - 0.08) / 0.30))
    ev = []
    def note(regime, cond, text):
        if evidence and cond:
            ev.append(f"{regime}: {text}")
    bull, bear = max(D, 0), max(-D, 0)
    extreme = _c01(abs(f["pctb"] - 0.5) * 2 - 0.4)
    s = {}
    # Base offsets calibrated for label PREVALENCE only (v1 backtest:
    # sideways was top in 56% of windows, weak_bull/bear in ~0% — a
    # classifier that never says "weak trend" is broken as a labeler,
    # independent of hit rates). See FANGWIRE_2_0_PART_B.md.
    s["strong_bull"] = -0.7 + 2.4 * bull * T + 0.7 * bull - 1.5 * bear
    s["weak_bull"] = -0.1 + 1.5 * bull * (1 - 0.6 * T) \
        + (0.3 if 50 <= f["rsi"] <= 65 else 0) - 1.2 * bear
    s["strong_bear"] = -0.7 + 2.4 * bear * T + 0.7 * bear - 1.5 * bull
    s["weak_bear"] = -0.1 + 1.5 * bear * (1 - 0.6 * T) \
        + (0.3 if 35 <= f["rsi"] <= 50 else 0) - 1.2 * bull
    s["sideways"] = -0.7 + 1.1 * (1 - T) + 0.5 * (1 - abs(D)) \
        + 0.4 * _c01(1 - abs(f["vwap_dev_atr"]) / 1.5) \
        - 0.8 * _c01((f["atr_ratio"] - 1.2) / 0.6)
    s["vol_compression"] = -0.9 \
        + 2.0 * _c01((0.9 - f["atr_ratio"]) / 0.5) \
        + 1.2 * _c01((0.85 - f["bbw_ratio"]) / 0.4) \
        + 0.6 * _c01((0.9 - f["rv_ratio"]) / 0.5)
    s["vol_expansion"] = -0.9 \
        + 2.0 * _c01((f["atr_ratio"] - 1.15) / 0.7) \
        + 1.0 * _c01((f["rv_ratio"] - 1.2) / 0.8) \
        + 0.7 * _c01((f["rel_vol"] - 1.5) / 2)
    s["mean_reverting"] = -0.8 \
        + 1.4 * _c01(-f["autocorr"] / 0.25) + 0.9 * (1 - T) \
        + 0.7 * extreme + 0.4 * _c01((abs(f["vwap_dev_atr"]) - 1) / 1.5)
    s["momentum_driven"] = -0.8 \
        + 1.3 * _c01(f["autocorr"] / 0.25) + 1.1 * T \
        + 0.8 * _c01(abs(f["ret4_z"]) / 2) \
        + 0.4 * _c01((f["rel_vol"] - 1) / 1.5)
    fund_term = 0.8 * _c01((abs(funding_1h) - 0.0001) / 0.0002) \
        if funding_1h is not None else 0.0
    s["liquidation_proxy"] = -1.7 \
        + 1.6 * _c01((f["rel_vol"] - 2) / 2.5) \
        + 1.4 * _c01((f["atr_ratio"] - 1.4) / 0.8) \
        + 1.2 * _c01((abs(f["ret1_z"]) - 2) / 2) + fund_term
    buzz_term = 1.8 * _c01((buzz_z - 2) / 3) if buzz_z is not None else 0.0
    s["news_proxy"] = -1.9 + buzz_term \
        + 0.8 * _c01((f["rel_vol"] - 2) / 2.5) \
        + 0.6 * _c01((f["rv_ratio"] - 1.3) / 0.8)
    note("trend", T > 0.55, f"ADX {f['adx']:.0f}, ER {f['er']:.2f} "
         f"(trend strength {T:.2f})")
    note("trend", T < 0.3, f"ADX {f['adx']:.0f}, ER {f['er']:.2f} "
         f"(no trend)")
    note("direction", abs(D) > 0.35,
         f"EMA sep {f['ema_sep_atr']:+.1f} ATR, DI diff "
         f"{f['di_diff']:+.0f}, structure {f['structure']:+.2f} "
         f"-> D {D:+.2f}")
    note("vol_compression", f["atr_ratio"] < 0.75,
         f"ATR ratio {f['atr_ratio']:.2f}, BB width ratio "
         f"{f['bbw_ratio']:.2f}")
    note("vol_expansion", f["atr_ratio"] > 1.3,
         f"ATR ratio {f['atr_ratio']:.2f}, RV ratio {f['rv_ratio']:.2f}, "
         f"rel vol {f['rel_vol']:.1f}x")
    note("mean_reverting", f["autocorr"] < -0.12,
         f"return autocorr {f['autocorr']:+.2f} (fade-friendly tape)")
    note("momentum_driven", f["autocorr"] > 0.12,
         f"return autocorr {f['autocorr']:+.2f} (follow-through tape)")
    note("liquidation_proxy", s["liquidation_proxy"] > -0.5,
         f"PROXY only: rel vol {f['rel_vol']:.1f}x, ret1 "
         f"{f['ret1_z']:+.1f} sigma"
         + (f", funding {funding_1h*100:+.3f}%/h" if funding_1h else ""))
    note("news_proxy", buzz_z is not None and buzz_z > 2,
         f"PROXY only: buzz z {buzz_z:.1f}" if buzz_z is not None else "")
    note("news_proxy", buzz_z is None and s["news_proxy"] > -1.0,
         "PROXY only: no buzz input, volume/RV spike alone")
    mx = max(s.values())
    ex = {k: math.exp(v - mx) for k, v in s.items()}
    tot = sum(ex.values())
    probs = {k: ex[k] / tot for k in REGIMES}
    ranked = sorted(probs.items(), key=lambda kv: -kv[1])
    return {"probs": probs, "top": ranked[0][0],
            "confidence": ranked[0][1],
            "margin": ranked[0][1] - ranked[1][1],
            "runner_up": ranked[1][0], "evidence": ev,
            "direction": D, "trend_strength": T, "scores": s}

def regime_at(series, i, funding_1h=None, buzz_z=None, evidence=True):
    """Regime at i + transitioning flag vs i-4 (1h ago)."""
    f = series.features_at(i)
    r = classify_regime(f, funding_1h, buzz_z, evidence)
    trans, prev_top = False, None
    if i >= 4:
        prev = classify_regime(series.features_at(i - 4),
                               funding_1h, buzz_z, evidence=False)
        prev_top = prev["top"]
        trans = prev_top != r["top"]
    r["transitioning"] = bool(trans or r["confidence"] < 0.22
                              or r["margin"] < 0.05)
    r["prev_top"] = prev_top
    r["features"] = f
    return r

# -------------------------------------------------------------- strategies
def _strat(name, direction, setup_prob, p_up, evidence, invalidation):
    return {"name": name, "direction": direction,
            "setup_prob": round(_c01(setup_prob), 3),
            "p_up": round(clamp(p_up, 0.35, 0.65), 4),
            "evidence": evidence, "invalidation": invalidation}

def strategies(f, regime, spread_cents=None, stale_sec=None,
               evidence=True):
    """Four strategies. Each: direction, setup_prob (conditions met),
    p_up (shrunk lean), evidence, invalidation. Mean reversion REQUIRES
    >=2 exhaustion evidences — it never auto-fades an extreme."""
    D, T = regime["direction"], regime["trend_strength"]
    probs = regime["probs"]
    out = {}
    # 1) momentum continuation
    ev = []
    dirn = 1 if D > 0 else -1
    rsi_ok = (50 <= f["rsi"] <= 72) if dirn > 0 else (28 <= f["rsi"] <= 50)
    mom = (0.30 * _c01((f["adx"] - 18) / 20)
           + 0.25 * abs(D) + 0.15 * _c01((f["er"] - 0.1) / 0.3)
           + 0.10 * _c01(f["autocorr"] / 0.25)
           + 0.10 * (1 if rsi_ok else 0)
           + 0.10 * _c01((f["rel_vol"] - 0.8) / 1.2))
    if evidence:
        if f["adx"] >= 25: ev.append(f"ADX {f['adx']:.0f} trending")
        if abs(D) > 0.4: ev.append(f"direction score {D:+.2f} aligned "
                                   f"(EMA/DI/structure)")
        if f["autocorr"] > 0.1:
            ev.append(f"autocorr {f['autocorr']:+.2f} follow-through")
        if not rsi_ok:
            ev.append(f"RSI {f['rsi']:.0f} outside momentum zone")
    out["momentum_continuation"] = _strat(
        "momentum_continuation", "up" if dirn > 0 else "down", mom,
        0.5 + dirn * 0.15 * mom, ev,
        "close back through EMA21 against direction, ADX<18, or "
        "opposite close_pos extreme candle")
    # 2) mean reversion — exhaustion evidence required
    exh, ev = [], []
    fade_dir = -1 if f["pctb"] > 0.5 else 1
    if f["pctb"] > 1.0 or f["pctb"] < 0.0:
        exh.append("pctb"); ev.append(f"%B {f['pctb']:.2f} outside bands")
    if f["rsi"] >= 70 or f["rsi"] <= 30:
        exh.append("rsi"); ev.append(f"RSI {f['rsi']:.0f} extreme")
    if abs(f["vwap_dev_atr"]) >= 1.5:
        exh.append("vwap")
        ev.append(f"VWAP dev {f['vwap_dev_atr']:+.1f} ATR")
    climax = f["rel_vol"] >= 1.8 and (
        (fade_dir < 0 and f["upper_wick"] >= 0.35)
        or (fade_dir > 0 and f["lower_wick"] >= 0.35))
    if climax:
        exh.append("climax")
        ev.append(f"climax vol {f['rel_vol']:.1f}x + rejection wick")
    if abs(f["streak"]) >= 3:
        exh.append("streak"); ev.append(f"streak {f['streak']:+d}")
    if abs(f["ret4_z"]) >= 1.8:
        exh.append("retz"); ev.append(f"ret4 {f['ret4_z']:+.1f} sigma")
    if len(exh) < 2:
        mr = 0.08 * len(exh)
        if evidence:
            ev.append(f"only {len(exh)} exhaustion evidence(s) — "
                      f"no auto-fade")
    else:
        mr = 0.25 + 0.16 * len(exh)
        mr += 0.15 * probs.get("mean_reverting", 0) * 3
        mr -= 0.25 * _c01((f["adx"] - 30) / 15) \
            * (0.4 if climax else 1.0)  # don't fade a freight train
        if evidence and f["adx"] > 30:
            ev.append(f"ADX {f['adx']:.0f} strong trend penalizes fade")
    out["mean_reversion"] = _strat(
        "mean_reversion", "up" if fade_dir > 0 else "down", mr,
        0.5 + fade_dir * 0.15 * _c01(mr), ev,
        "new 48-candle extreme in fade-against direction on rising "
        "volume, or %B stays outside bands 3+ candles (trend, not "
        "exhaustion)")
    out["mean_reversion"]["exhaustion"] = exh
    # 3) breakout — compression + range edge + volume
    ev = []
    compression = _c01(0.6 * _c01((0.9 - f["atr_ratio"]) / 0.45)
                       + 0.4 * _c01((0.85 - f["bbw_ratio"]) / 0.4))
    broke_up = f["dist_hi48_atr"] < 0
    broke_dn = f["dist_lo48_atr"] < 0
    near_up = f["dist_hi48_atr"] < 0.35
    near_dn = f["dist_lo48_atr"] < 0.35
    if broke_up or (near_up and not near_dn):
        bdir, triggered = 1, broke_up
    elif broke_dn or near_dn:
        bdir, triggered = -1, broke_dn
    else:
        bdir, triggered = (1 if D >= 0 else -1), False
    edge = 1.0 if triggered else 0.55 if (near_up or near_dn) else 0.1
    vol_ok = _c01((f["rel_vol"] - 1.0) / 1.0)
    close_ok = f["close_pos"] if bdir > 0 else 1 - f["close_pos"]
    bo = 0.35 * compression + 0.30 * edge + 0.20 * vol_ok \
        + 0.15 * _c01((close_ok - 0.5) / 0.4)
    if not triggered:
        bo *= 0.65  # armed, not triggered
    if evidence:
        if compression > 0.4:
            ev.append(f"compression {compression:.2f} (ATR ratio "
                      f"{f['atr_ratio']:.2f}, BBW ratio "
                      f"{f['bbw_ratio']:.2f})")
        if triggered:
            ev.append(f"closed beyond 48-candle "
                      f"{'high' if bdir > 0 else 'low'} (S/R break)")
        elif near_up or near_dn:
            ev.append(f"at 48-candle {'resistance' if bdir > 0 else 'support'}"
                      f", armed not triggered")
        if f["rel_vol"] >= 1.3:
            ev.append(f"rel vol {f['rel_vol']:.1f}x confirms")
        elif triggered:
            ev.append(f"rel vol {f['rel_vol']:.1f}x — weak confirmation")
    out["breakout"] = _strat(
        "breakout", "up" if bdir > 0 else "down", bo,
        0.5 + bdir * 0.14 * _c01(bo), ev,
        "close back inside the 48-candle range (false break) or "
        "volume dies below 0.8x on the follow-through candle")
    out["breakout"]["triggered"] = bool(triggered)
    out["breakout"]["compression"] = round(compression, 3)
    # 4) no-trade classifier
    ev = []
    dirs = [out[k]["direction"] for k in
            ("momentum_continuation", "mean_reversion", "breakout")]
    strong = [k for k in dirs]
    conflict = 0.0
    ups = sum(1 for k in ("momentum_continuation", "mean_reversion",
                          "breakout")
              if out[k]["direction"] == "up"
              and out[k]["setup_prob"] >= 0.45)
    dns = sum(1 for k in ("momentum_continuation", "mean_reversion",
                          "breakout")
              if out[k]["direction"] == "down"
              and out[k]["setup_prob"] >= 0.45)
    if ups and dns:
        # Conflict alone is weak no-trade evidence: in this market the
        # fade-vs-momentum conflict historically resolves toward the
        # fade (pre-Part-B evidence: meanrev_fade/regime_fade_v2
        # 54-55%), so the selector should resolve it via regime fit +
        # priors, not sit out. v1 used 0.45 and the nt>=0.55 bucket
        # was actually the BEST best-lean bucket (52.1%).
        conflict = 0.25
        if evidence:
            ev.append(f"strategy conflict: {ups} up vs {dns} down "
                      f"setups >=0.45")
    nt = conflict
    if regime.get("transitioning"):
        nt += 0.18
        if evidence:
            ev.append(f"regime transitioning (top {regime['top']} "
                      f"{regime['confidence']:.2f}, prev "
                      f"{regime.get('prev_top')})")
    if f["atr_ratio"] < 0.55 and f["rv_ratio"] < 0.8:
        nt += 0.25
        if evidence:
            ev.append(f"dead vol: ATR ratio {f['atr_ratio']:.2f} — "
                      f"move too small vs spread/fees")
    if spread_cents is not None and spread_cents > 3:
        nt += 0.30
        if evidence:
            ev.append(f"wide spread {spread_cents:.0f}c > 3c")
    if stale_sec is not None and stale_sec > 120:
        nt += 0.40
        if evidence:
            ev.append(f"stale data {stale_sec:.0f}s > 120s")
    chaos = probs.get("liquidation_proxy", 0) \
        + probs.get("news_proxy", 0)
    if chaos > 0.18:
        nt += 0.15
        if evidence:
            ev.append(f"liquidation/news proxy share {chaos:.2f} — "
                      f"forced-flow tape, direction unreliable")
    if max(out[k]["setup_prob"] for k in
           ("momentum_continuation", "mean_reversion",
            "breakout")) < 0.40:
        nt += 0.20
        if evidence:
            ev.append("no directional setup reaches 0.40")
    out["no_trade"] = _strat(
        "no_trade", "none", nt, 0.5, ev,
        "n/a — clears when conflict/transition resolves, vol "
        "normalizes, spread <=3c and data is fresh")
    return out

# --------------------------------------------------------------- selector
# Regime fit multipliers: which strategy each regime favors. Fixed a
# priori, NOT tuned on backtest/paper rows.
REGIME_FIT = {
    "momentum_continuation": {
        "strong_bull": 1.25, "strong_bear": 1.25, "weak_bull": 1.05,
        "weak_bear": 1.05, "momentum_driven": 1.25, "sideways": 0.65,
        "mean_reverting": 0.6, "vol_compression": 0.8,
        "vol_expansion": 0.9, "liquidation_proxy": 0.6,
        "news_proxy": 0.65},
    "mean_reversion": {
        "mean_reverting": 1.3, "sideways": 1.2, "weak_bull": 1.0,
        "weak_bear": 1.0, "strong_bull": 0.55, "strong_bear": 0.55,
        "momentum_driven": 0.55, "vol_compression": 0.9,
        "vol_expansion": 0.85, "liquidation_proxy": 0.7,
        "news_proxy": 0.7},
    "breakout": {
        "vol_compression": 1.3, "vol_expansion": 1.1, "sideways": 1.05,
        "strong_bull": 1.0, "strong_bear": 1.0, "weak_bull": 1.0,
        "weak_bear": 1.0, "momentum_driven": 1.05,
        "mean_reverting": 0.7, "liquidation_proxy": 0.6,
        "news_proxy": 0.75},
}
# Strategy priors from PRE-Part-B evidence (not this backtest):
# fading extremes is the strongest documented simple signal here
# (meanrev_fade 54.7%/53.3% OOS, regime_fade_v2 55.2% n=59,715,
# ChartScanAI fade baseline +0.88c/ct); raw momentum continuation
# backtested 49.1% (90d) and following BTC spillover 47.6% (730d).
# Breakout continuation has no positive prior evidence at 15m.
STRATEGY_PRIOR = {"momentum_continuation": 0.85,
                  "mean_reversion": 1.15,
                  "breakout": 0.80}
_PERF_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "regime_strategy_perf.json")
_perf_cache = None

def load_perf_table(path=None):
    """Historical (strategy x regime) hit-rate table written by the
    backtest. Placeholder-grade: in-sample, so the selector applies it
    shrunk and capped (see _hist_factor). Missing file -> {}."""
    global _perf_cache
    if path is None and _perf_cache is not None:
        return _perf_cache
    try:
        with open(path or _PERF_PATH) as fh:
            table = json.load(fh)
    except Exception:
        table = {}
    if path is None:
        _perf_cache = table
    return table

def _hist_factor(table, strategy, regime_top):
    row = ((table or {}).get(strategy) or {}).get(regime_top) or {}
    n, hit = row.get("n", 0), row.get("hit")
    if not n or hit is None or n < 1000:
        return 1.0
    # shrink toward 1: full weight only at n>=20000, cap +-15%
    w = min(1.0, n / 20000)
    return clamp(1.0 + w * (hit - 0.5) * 1.5, 0.85, 1.15)

def select_strategy(regime, strats, perf_table=None):
    """Regime + strategy setup probs (+ shrunk historical factor) ->
    selected strategy or SIT OUT, with competing probs and rejection
    reasons for every loser."""
    probs = regime["probs"]
    scores, rejected = {}, {}
    for name in ("momentum_continuation", "mean_reversion", "breakout"):
        fit = sum(probs[r] * REGIME_FIT[name][r] for r in REGIMES)
        hist = _hist_factor(perf_table, name, regime["top"])
        prior = STRATEGY_PRIOR[name]
        scores[name] = strats[name]["setup_prob"] * fit * hist * prior
        rejected[name] = (f"setup {strats[name]['setup_prob']:.2f} x "
                          f"regime-fit {fit:.2f} x prior {prior:.2f} x "
                          f"hist {hist:.2f} = {scores[name]:.2f}")
    nt = strats["no_trade"]["setup_prob"]
    scores["no_trade"] = nt
    rejected["no_trade"] = f"no-trade prob {nt:.2f} (SIT OUT gate >=0.55)"
    tot = sum(scores.values()) or 1.0
    competing = {k: round(v / tot, 3) for k, v in scores.items()}
    best = max(("momentum_continuation", "mean_reversion", "breakout"),
               key=lambda k: scores[k])
    reasons = []
    if nt >= 0.55:
        reasons.append(f"no_trade prob {nt:.2f} >= 0.55")
    if scores[best] < 0.35:
        reasons.append(f"best directional score {scores[best]:.2f} "
                       f"< 0.35")
    sit_out = bool(reasons)
    for name in scores:
        if sit_out or name != best:
            rejected[name] += " — rejected" + (
                f" ({'; '.join(reasons)})" if sit_out and name == best
                else f" (lost to {best})" if not sit_out else "")
    if sit_out:
        return {"selected": None, "action": "SIT OUT", "direction": "none",
                "p_up": 0.5, "strength": 0.0, "competing": competing,
                "scores": {k: round(v, 3) for k, v in scores.items()},
                "rejected": rejected, "reasons": reasons}
    sel = strats[best]
    # shrink p_up toward 0.5 by competing directional mass against it
    against = sum(scores[k] for k in scores
                  if k not in (best, "no_trade")
                  and strats[k]["direction"] != sel["direction"])
    shrink = scores[best] / (scores[best] + against) if against else 1.0
    p_up = 0.5 + (sel["p_up"] - 0.5) * (0.5 + 0.5 * shrink)
    return {"selected": best,
            "action": "BUY UP" if sel["direction"] == "up" else "BUY DOWN",
            "direction": sel["direction"], "p_up": round(p_up, 4),
            "strength": round(_c01(scores[best]), 3),
            "competing": competing,
            "scores": {k: round(v, 3) for k, v in scores.items()},
            "rejected": rejected, "reasons": []}

# ------------------------------------------------------------ cross-asset
def _corr_beta(xs, ys):
    """corr(x,y), beta of x on y. xs=coin rets, ys=leader rets."""
    n = len(xs)
    if n < 10:
        return None, None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None, None
    return sxy / math.sqrt(sxx * syy), sxy / syy

def cross_asset_features(coin, candles, btc_candles=None,
                         eth_candles=None):
    """BTC/ETH lead-lag, rolling corr/beta, relative momentum,
    spillover score. Leader = BTC (ETH for BTC itself). All inputs
    completed candles; alignment by timestamp."""
    cs = normalize(candles)
    leaders = {}
    if coin != "BTC" and btc_candles:
        leaders["BTC"] = normalize(btc_candles)
    if coin != "ETH" and eth_candles:
        leaders["ETH"] = normalize(eth_candles)
    if len(cs) < 60 or not leaders:
        return {"spillover": None, "note": "no leader candles / "
                "insufficient history", "leaders": {}}
    cret = {}
    for i in range(1, len(cs)):
        if cs[i]["t"] is not None and cs[i-1]["c"] > 0:
            cret[cs[i]["t"]] = math.log(cs[i]["c"] / cs[i-1]["c"])
    out = {"leaders": {}}
    spill_num = spill_den = 0.0
    for name, ls in leaders.items():
        lret, lclose = {}, {}
        for i in range(1, len(ls)):
            if ls[i]["t"] is not None and ls[i-1]["c"] > 0:
                lret[ls[i]["t"]] = math.log(ls[i]["c"] / ls[i-1]["c"])
                lclose[ls[i]["t"]] = ls[i]["c"]
        ts = sorted(set(cret) & set(lret))[-96:]
        if len(ts) < 40:
            continue
        xs = [cret[t] for t in ts]; ys = [lret[t] for t in ts]
        corr96, beta96 = _corr_beta(xs, ys)
        corr32, _ = _corr_beta(xs[-32:], ys[-32:])
        # lead-lag: does leader's PREVIOUS candle predict coin now?
        lag_corr, _ = _corr_beta(xs[1:], ys[:-1])
        rev_corr, _ = _corr_beta(ys[1:], xs[:-1])
        sd = math.sqrt(sum(y * y for y in ys) / len(ys)) or 1e-9
        lead_ret1_z = ys[-1] / sd
        lead_ret4_z = sum(ys[-4:]) / (sd * 2)
        rel_mom16 = (sum(xs[-16:]) - sum(ys[-16:])) / (sd * 4)
        # spillover: expected coin drift from leader's last move,
        # shrunk by how much leader actually leads (lag corr) and
        # contemporaneous coupling. Sign = direction, |.| ~ strength.
        lead_w = _c01((lag_corr or 0) / 0.15) if lag_corr else 0.0
        spill = clamp((beta96 or 0) * _tanh(lead_ret1_z / 2)
                      * (0.35 + 0.65 * lead_w)
                      * _c01(abs(corr96 or 0) / 0.6))
        out["leaders"][name] = {
            "corr96": round(corr96, 3) if corr96 is not None else None,
            "corr32": round(corr32, 3) if corr32 is not None else None,
            "beta96": round(beta96, 3) if beta96 is not None else None,
            "lag_corr": round(lag_corr, 3) if lag_corr is not None else None,
            "rev_lag_corr": round(rev_corr, 3)
                            if rev_corr is not None else None,
            "lead_ret1_z": round(lead_ret1_z, 2),
            "lead_ret4_z": round(lead_ret4_z, 2),
            "rel_mom16_z": round(rel_mom16, 2),
            "spillover": round(spill, 3)}
        w = 2.0 if name == "BTC" else 1.0
        spill_num += w * spill; spill_den += w
    if not spill_den:
        return {"spillover": None, "note": "leader alignment failed",
                "leaders": {}}
    out["spillover"] = round(spill_num / spill_den, 3)
    out["direction"] = ("up" if out["spillover"] > 0.05 else
                        "down" if out["spillover"] < -0.05 else "none")
    out["note"] = ("spillover = beta x leader last-move z, shrunk by "
                   "lag-corr lead weight and corr96; shadow only")
    return out

def cross_series(coin_series, leader_series):
    """Backtest-fast spillover/corr/beta aligned to coin_series index.
    Returns dict of lists (None where warmup/missing). Same formula as
    cross_asset_features for a single leader."""
    n = coin_series.n
    lidx = {t: i for i, t in enumerate(leader_series.t) if t is not None}
    xs = [0.0] * n; ys = [0.0] * n; ok = [0] * n
    for i, t in enumerate(coin_series.t):
        j = lidx.get(t)
        if j is not None and i > 0 and j > 0:
            xs[i] = coin_series.ret[i]; ys[i] = leader_series.ret[j]
            ok[i] = 1
    def prefix(v):
        out = [0.0] * (n + 1)
        for i, x in enumerate(v):
            out[i+1] = out[i] + x
        return out
    px, py = prefix(xs), prefix(ys)
    pxx = prefix([x*x for x in xs]); pyy = prefix([y*y for y in ys])
    pxy = prefix([xs[i]*ys[i] for i in range(n)])
    pxylag = prefix([0.0] + [xs[i]*ys[i-1] for i in range(1, n)])
    pok = prefix(ok)
    spill = [None] * n; corr_l = [None] * n; beta_l = [None] * n
    lag_l = [None] * n; relmom = [None] * n
    for i in range(96, n):
        a = i - 95; m = pok[i+1] - pok[a]
        if m < 80:
            continue
        sx, sy = px[i+1]-px[a], py[i+1]-py[a]
        sxx = pxx[i+1]-pxx[a] - sx*sx/m
        syy = pyy[i+1]-pyy[a] - sy*sy/m
        sxy = pxy[i+1]-pxy[a] - sx*sy/m
        if sxx <= 0 or syy <= 0:
            continue
        corr = sxy / math.sqrt(sxx*syy); beta = sxy / syy
        # lag corr over same window (x_t vs y_{t-1}), approx means
        slag = pxylag[i+1] - pxylag[a+1]
        lag = clamp((slag - sx*sy/m) / math.sqrt(sxx*syy))
        sd = math.sqrt(max((pyy[i+1]-pyy[a]) / m, 1e-18))
        lead_w = _c01(lag / 0.15) if lag > 0 else 0.0
        spill[i] = clamp(beta * _tanh((ys[i]/sd) / 2)
                         * (0.35 + 0.65*lead_w)
                         * _c01(abs(corr) / 0.6))
        corr_l[i], beta_l[i], lag_l[i] = corr, beta, lag
        relmom[i] = ((px[i+1]-px[i-15]) - (py[i+1]-py[i-15])) / (sd*4)
    return {"spillover": spill, "corr96": corr_l, "beta96": beta_l,
            "lag_corr": lag_l, "rel_mom16_z": relmom}

# ------------------------------------------------------------- live entry
def analyze(coin, candles15, btc_candles15=None, eth_candles15=None,
            funding_1h=None, buzz_z=None, spread_cents=None,
            stale_sec=None, now_ms=None, perf_table="load"):
    """Full Part-B analysis on completed candles. Returns dict or
    {error: ...}. Never raises on short data."""
    cs = completed(normalize(candles15), now_ms)
    if len(cs) < 60:
        return {"error": f"only {len(cs)} completed candles (<60)"}
    s = Series(cs)
    i = s.n - 1
    regime = regime_at(s, i, funding_1h, buzz_z)
    strats = strategies(regime["features"], regime, spread_cents,
                        stale_sec)
    table = load_perf_table() if perf_table == "load" else perf_table
    sel = select_strategy(regime, strats, table)
    btc_done = completed(normalize(btc_candles15), now_ms) \
        if btc_candles15 else None
    eth_done = completed(normalize(eth_candles15), now_ms) \
        if eth_candles15 else None
    cross = cross_asset_features(coin, cs, btc_done, eth_done)
    return {"coin": coin, "regime": regime, "strategies": strats,
            "selector": sel, "cross_asset": cross}

def shadow_signal(coin, candles15, btc_candles15=None,
                  eth_candles15=None, funding_1h=None, buzz_z=None,
                  kalshi=None, stale_sec=None):
    """One shadow signal dict in shadow.py format. Value = selected
    direction x strength (0 = SIT OUT); grader grades |value|>=0.3.
    NOT in shadow CONSENSUS_MEMBERS -> zero weight everywhere."""
    spread = None
    if kalshi and kalshi.get("yes_ask") is not None \
            and kalshi.get("yes_bid") is not None:
        spread = 100 * (kalshi["yes_ask"] - kalshi["yes_bid"])
    try:
        a = analyze(coin, candles15, btc_candles15, eth_candles15,
                    funding_1h, buzz_z, spread, stale_sec)
    except Exception as e:
        return {"name": "regime_selector", "value": None,
                "direction": "none", "strength": 0.0,
                "note": f"regime/strategy shadow failed: {e}"[:160]}
    if a.get("error"):
        return {"name": "regime_selector", "value": None,
                "direction": "none", "strength": 0.0,
                "note": f"regime/strategy shadow: {a['error']}"}
    reg, sel, st, cross = (a["regime"], a["selector"],
                           a["strategies"], a["cross_asset"])
    val = 0.0 if sel["direction"] == "none" else \
        (1 if sel["direction"] == "up" else -1) * sel["strength"]
    lead = (cross.get("leaders") or {}).get(
        "BTC") or (cross.get("leaders") or {}).get("ETH") or {}
    note = (f"REGIME {reg['top']} {reg['confidence']:.2f}"
            f"{' (transitioning)' if reg['transitioning'] else ''} -> "
            f"{sel['action']}"
            + (f" via {sel['selected']} p_up {sel['p_up']:.2f}"
               if sel["selected"] else
               f" ({'; '.join(sel['reasons'])})")
            + f"; no-trade {st['no_trade']['setup_prob']:.2f}, "
              f"spillover {cross.get('spillover')} (shadow, zero weight)")
    extra = {
        "regime": reg["top"], "regime_p": round(reg["confidence"], 3),
        "regime_runner": reg["runner_up"],
        "transitioning": reg["transitioning"],
        "strategy": sel["selected"], "p_up": sel["p_up"],
        "flagged": bool(sel["selected"] and abs(val) >= 0.3),
        "mom_prob": st["momentum_continuation"]["setup_prob"],
        "mom_p_up": st["momentum_continuation"]["p_up"],
        "mr_prob": st["mean_reversion"]["setup_prob"],
        "mr_p_up": st["mean_reversion"]["p_up"],
        "bo_prob": st["breakout"]["setup_prob"],
        "bo_p_up": st["breakout"]["p_up"],
        "bo_triggered": st["breakout"].get("triggered"),
        "no_trade_p": st["no_trade"]["setup_prob"],
        "spillover": cross.get("spillover"),
        "corr_btc": lead.get("corr96"), "beta_btc": lead.get("beta96"),
        "lag_corr": lead.get("lag_corr"),
        "rel_mom16_z": lead.get("rel_mom16_z"),
        "adx": round(reg["features"]["adx"], 1),
        "atr_ratio": round(reg["features"]["atr_ratio"], 2),
        "autocorr": round(reg["features"]["autocorr"], 3),
    }
    return {"name": "regime_selector", "value": round(val, 3),
            "direction": sel["direction"],
            "strength": round(abs(val), 3), "note": note, **extra}
