#!/usr/bin/env python3
"""Refresh the in-app accuracy chart + Ask AI best-numbers from the
grader (signal_engine.score_paper), so chat charts never quote a
stale hand-copied snapshot.

Writes:
  app/index.html        const CHAT_ACCURACY_SNAPSHOT={...};
  app/worker.template.js  BEST NUMBERS block between
                        /*ACCURACY_SNAPSHOT_START*/ ... /*END*/
                        + rule-based fallback best-numbers sentence

Run before deploy (deploy.py does this fail-soft). The snapshot
carries as_of (CT) + grading basis, both shown on the chart.
"""
import contextlib
import io
import json
import os
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# grader table label -> chart display label (chart voices only;
# tiny-n voices stay in the grader readout, not the headline chart)
VOICES = {
    "ai_enhanced sign-agree": "Sign-agree",
    "ridge+lgbm blend selective": "Blend selective",
    "trade_model_5w selective": "Trade model sel.",
    "lgbm_5w selective": "LightGBM sel.",
    "ai_enhanced selective": "AI-enhanced sel.",
    "allaboutai selective": "AllAboutAI sel.",
    "cryptobert direction": "CryptoBERT",
    "core call": "Core call",
    "ai_enhanced sign-flip": "Sign-flip",
}

ROW_RE = re.compile(
    r"^\s{2}(.+?)\s{2,}(\d+)/(\d+) = ([\d.]+)% \(z=[^)]*\)\s+"
    r"UP (\d+)/(\d+)(?:=([\d.]+)%)?\s+DOWN (\d+)/(\d+)(?:=([\d.]+)%)?",
    re.M)


def grader_output():
    import signal_engine as se
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        se.score_paper()
    return buf.getvalue()


def parse_snapshot(out):
    voices = []
    for m in ROW_RE.finditer(out):
        label = m.group(1).strip()
        if label not in VOICES:
            continue
        wins, n, pct = int(m.group(2)), int(m.group(3)), float(m.group(4))
        up_w, up_n, up_pct = int(m.group(5)), int(m.group(6)), m.group(7)
        dn_w, dn_n, dn_pct = int(m.group(8)), int(m.group(9)), m.group(10)
        detail = ""
        if up_n and dn_n and up_pct and dn_pct:
            detail = f"UP {up_pct}% (n={up_n}) · DOWN {dn_pct}% (n={dn_n})"
        voices.append({"label": VOICES[label], "pct": pct, "wins": wins,
                       "n": n, "detail": detail,
                       "_up": (up_w, up_n), "_dn": (dn_w, dn_n)})
    if len(voices) < 5:
        raise RuntimeError(f"only {len(voices)} chart voices parsed from grader")
    voices.sort(key=lambda r: -r["pct"])
    cal = None
    cm = re.search(r"P\(up\) 0\.60-1\.01: predicted (\d+)% vs actual UP (\d+)%", out)
    if cm:
        cal = {"predicted_pct": int(cm.group(1)), "actual_pct": int(cm.group(2))}
    snap = {
        "as_of": datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M CT"),
        "basis": "Coinbase window open-to-close, paper-graded",
        "voices": [{k: v for k, v in r.items() if not k.startswith("_")}
                   for r in voices],
        "calibration_top": cal,
    }
    return snap, {r["label"]: r for r in voices}


def best_numbers_block(snap, by_label):
    def g(label):
        r = by_label[label]
        return f"{r['pct']:.1f}% ({r['wins']}/{r['n']})"
    enh = by_label["AI-enhanced sel."]
    up_w, up_n = enh["_up"]
    lines = [
        f"BEST NUMBERS /*ACCURACY_SNAPSHOT_START*/ (paper-graded snapshot "
        f"{snap['as_of']}, {snap['basis']}; when asked about accuracy, record, "
        f"or best numbers, LEAD with these proudly but accurately, always with "
        f"sample size + selective/late-window context; never invent or round up):",
        f"- Sign-agree calls (our call matches the window's existing move): "
        f"{g('Sign-agree')} right. Sign-flip calls only {g('Sign-flip')} — the gate is the lesson.",
        f"- Selective past-5 voices: trade model selective {g('Trade model sel.')}, "
        f"LightGBM selective {g('LightGBM sel.')}, ridge+LightGBM blend "
        f"{g('Blend selective')}. Small samples, selective = only strong setups.",
        f"- AI-enhanced selective UP side: {up_w/up_n*100:.1f}% (n={up_n}); "
        f"AI-enhanced selective overall {g('AI-enhanced sel.')}.",
        "- ChartScanAI strong (>=65) UP setups: 57.7% in 200-day simulated "
        "paper trade (simulation, proxy prices, not live).",
        "- Fade: 54.4% over 730d backtest, 56.5% quiet tape.",
        "- Locked calls + 2-minute late calls: records collecting; "
        "late-window hit rates will look high because outcome is mostly "
        "decided; compare same-minute only.",
        f"- Honest context to include after the best numbers: core call "
        f"overall {g('Core call')}, no voice has cleared the proof bar yet "
        f"(>=200 decided, significantly >50%, beat-the-mid), selective "
        f"subsets are not the whole record. /*ACCURACY_SNAPSHOT_END*/",
    ]
    return "\n".join(lines)


HISTORY_VOICES = ["Core call", "AI-enhanced sel.", "Trade model sel.",
                  "Sign-agree", "Blend selective"]


def _voice_entries(row, moved_up):
    """(voice label, called_up, win) mirroring grader criteria in
    signal_engine.score_paper for the headline voices."""
    out = []
    call = row.get("call")
    if call in ("BUY UP", "BUY DOWN"):
        up = call == "BUY UP"
        out.append(("Core call", up, up == moved_up))
    sh = row.get("shadow") or {}
    cen = sh.get("ai_enhanced.correction_cents")
    if cen is not None and abs(cen) >= 2:
        up = cen > 0
        out.append(("AI-enhanced sel.", up, up == moved_up))
        kk = row.get("kalshi_15m") or {}
        if kk.get("yes_ask") is not None and kk.get("yes_bid") is not None:
            fav_up = (kk["yes_ask"] + kk["yes_bid"]) / 2 >= 0.5
            if up == fav_up:
                out.append(("Sign-agree", up, up == moved_up))
    p = sh.get("trade_model_5w.p_up")
    if p is not None and abs(p - 0.5) >= 0.05:
        up = p > 0.5
        out.append(("Trade model sel.", up, up == moved_up))
    pb = sh.get("lgbm_5w.blend_p_up")
    if pb is not None and abs(pb - 0.5) >= 0.05:
        up = pb > 0.5
        out.append(("Blend selective", up, up == moved_up))
    return out


def compute_history():
    """Past-score history for the accuracy monitor (the maintainer
    2026-12-29): daily (CT) + cumulative hit rates per headline
    voice from the paper log, graded exactly like the grader
    (deduped coin+window, Coinbase candle open->close, tie=UP),
    plus locked / late-call / unlock record history graded on
    Kalshi official results. Fail-soft: returns None on error so
    the previous snapshot ships."""
    try:
        import signal_engine as se
        from datetime import timezone
        rows = [json.loads(l) for l in open(se.PAPER_LOG) if l.strip()]
        real = [r for r in rows if not se.is_quarantined(r)]
        real, _ = se.dedupe_rows(real)
        now = datetime.now(timezone.utc)
        needed, seen = [], set()
        for r in real:
            close_dt = se._window_close_time(r)
            if now < close_dt:
                continue
            key = (r["coin"], close_dt)
            if key not in seen:
                seen.add(key)
                needed.append(key)
        cache = se._load_grader_cache(se.GRADER_CACHE)
        candles = se._prefetch_window_candles(needed, now, cache,
                                              se.GRADER_CACHE)
        ct = ZoneInfo("America/Chicago")
        daily = {v: {} for v in HISTORY_VOICES}   # voice -> date -> [w,n]
        windows = set()
        for r in real:
            close_dt = se._window_close_time(r)
            if now < close_dt:
                continue
            candle = candles.get((r["coin"], close_dt))
            if not candle:
                continue
            moved_up = candle["c"] >= candle["o"]
            windows.add(close_dt)
            date = close_dt.astimezone(ct).strftime("%Y-%m-%d")
            for label, _up, win in _voice_entries(r, moved_up):
                cell = daily[label].setdefault(date, [0, 0])
                cell[0] += int(win)
                cell[1] += 1
        voices = []
        all_dates = sorted({d for v in daily.values() for d in v})
        for label in HISTORY_VOICES:
            days, cw, cn = [], 0, 0
            for date in all_dates:
                w, n = daily[label].get(date, [0, 0])
                cw += w
                cn += n
                if n == 0 and cn == 0:
                    continue
                days.append({
                    "date": date, "wins": w, "n": n,
                    "pct": round(100 * w / n, 1) if n else None,
                    "cum_wins": cw, "cum_n": cn,
                    "cum_pct": round(100 * cw / cn, 1) if cn else None})
            if cn:
                voices.append({"label": label, "wins": cw, "n": cn,
                               "pct": round(100 * cw / cn, 1),
                               "days": days})
        hist = {"basis": "Coinbase window open-to-close, paper-graded; "
                         "days are Central Time window-close dates",
                "windows_graded": len(windows),
                "date_from": all_dates[0] if all_dates else None,
                "date_to": all_dates[-1] if all_dates else None,
                "voices": voices}
        hist.update(_lock_history())
        return hist
    except Exception as e:
        print("history compute skipped:", repr(e))
        return None


def _lock_history():
    """Locked / late-call / unlock past record, official results."""
    import locked_calls as lc
    rows = lc.load_rows()
    reg = lc.build_registry(rows)
    results = {t: r for t, r in lc.fetch_results(reg).items() if r}
    g = lc.grade(reg, results)

    def summ(d):
        if not d:
            return None
        return {"wins": d["hits"], "n": d["n"],
                "pct": round(100 * d["accuracy"], 1)}

    late = {}
    for r in rows:
        if r.get("type") == "late_call" and r.get("ticker"):
            late.setdefault(r["ticker"], r)  # first late call per window
    late_graded = [(r, (r.get("call") == "UP") ==
                    (results[r["ticker"]] == "yes"))
                   for r in late.values()
                   if results.get(r["ticker"]) in ("yes", "no")]
    late_wins = sum(int(w) for _, w in late_graded)

    recent = []
    locks = [e for e in reg.values() if e["lock"]]
    locks.sort(key=lambda e: e["lock"].get("ts") or "", reverse=True)
    for e in locks[:15]:
        res = results.get(e["ticker"])
        fin = e.get("final_lock") or e["lock"]
        recent.append({
            "coin": e["coin"],
            "date": (e["lock"].get("ts") or "")[:10],
            "dir": "UP" if fin["up"] else "DOWN",
            "confidence_pct": round(100 * fin["confidence"]),
            "minute": (round(fin["minute"], 1)
                       if fin.get("minute") is not None else None),
            "reversed": bool(e.get("unlock")),
            "result": ("right" if fin["up"] == (res == "yes") else "wrong")
                      if res in ("yes", "no") else "pending"})
    return {
        "locked": summ(g["locked_graded"]),
        "locked_final": summ(g["final_graded"]),
        "unlocks": {"count": g["unlocks"],
                    "graded": g["unlocks_graded"],
                    "original": summ(g["unlock_original"]),
                    "final": summ(g["unlock_final"])},
        "late_calls": ({"wins": late_wins, "n": len(late_graded),
                        "pct": round(100 * late_wins / len(late_graded), 1)}
                       if late_graded else None),
        "lock_buckets": g["by_confidence"],
        "lock_by_minute": g["by_lock_minute"],
        "recent_locks": recent,
        "_calib": {"graded": (g["locked_graded"] or {}).get("n", 0),
                   "buckets": g["by_confidence"],
                   "by_minute": g["by_lock_minute"],
                   "as_of": datetime.now(
                       ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")},
    }


def main():
    snap, by_label = parse_snapshot(grader_output())
    hist = compute_history()
    calib = None
    if hist:
        calib = hist.pop("_calib", None)
        snap["history"] = hist
        # cross-check history totals vs grader table (same criteria)
        for v in hist["voices"]:
            g = by_label.get(v["label"])
            if g and (g["wins"], g["n"]) != (v["wins"], v["n"]):
                print(f"WARN history total mismatch {v['label']}: "
                      f"history {v['wins']}/{v['n']} vs grader "
                      f"{g['wins']}/{g['n']}")

    idx = os.path.join(HERE, "app", "index.html")
    h = open(idx).read()
    new = "const CHAT_ACCURACY_SNAPSHOT=" + json.dumps(snap) + ";"
    h2, n = re.subn(r"const CHAT_ACCURACY_SNAPSHOT=\{.*?\};", lambda _: new, h, count=1)
    assert n == 1, "CHAT_ACCURACY_SNAPSHOT not found in index.html"
    if calib is not None:
        # locked-call calibration panel refreshes on the same deploy
        # path (previously only via manual update_lock_calib.py)
        h2, n = re.subn(r"const FW_CALIB=\{.*?\};",
                        lambda _: "const FW_CALIB=" + json.dumps(calib) + ";",
                        h2, count=1)
        assert n == 1, "FW_CALIB not found in index.html"
    open(idx, "w").write(h2)

    wk = os.path.join(HERE, "app", "worker.template.js")
    w = open(wk).read()
    block = best_numbers_block(snap, by_label)
    w2, n = re.subn(r"BEST NUMBERS /\*ACCURACY_SNAPSHOT_START\*/.*?/\*ACCURACY_SNAPSHOT_END\*/",
                    lambda _: block, w, count=1, flags=re.S)
    assert n == 1, "BEST NUMBERS markers not found in worker.template.js"
    # rule-based fallback sentence, same numbers
    def g(label):
        r = by_label[label]
        return f"{r['pct']:.1f}% ({r['wins']}/{r['n']})"
    enh = by_label["AI-enhanced sel."]
    up_w, up_n = enh["_up"]
    fb = (f'a+="Our best numbers so far (paper-graded snapshot {snap["as_of"]}): '
          f'sign-agree calls {g("Sign-agree")} right — when our call matches '
          f'the window\'s existing move. Selective past-5 voices: trade model '
          f'{g("Trade model sel.")}, LightGBM {g("LightGBM sel.")}, blend '
          f'{g("Blend selective")}. AI-enhanced UP side {up_w/up_n*100:.1f}% '
          f'(n={up_n}). ChartScanAI strong UP setups 57.7% in the 200-day '
          f'simulation. Honest context: selective subsets; core call overall '
          f'{g("Core call")}, locked/late-call records still collecting, '
          f'proof bar not cleared yet.";')
    w3, n = re.subn(r'a\+="Our best numbers so far.*?\.";', lambda _: fb, w2, count=1)
    assert n == 1, "fallback best-numbers sentence not found"
    open(wk, "w").write(w3)
    print("accuracy snapshot:", snap["as_of"],
          ", ".join(f"{v['label']} {v['pct']}% (n={v['n']})" for v in snap["voices"]))


if __name__ == "__main__":
    main()
