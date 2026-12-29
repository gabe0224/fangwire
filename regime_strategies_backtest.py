#!/usr/bin/env python3
"""
FANGWIRE 2.0 Part B backtest — regime classifier + strategies +
selector + cross-asset on cached Binance 15m candles (730d, 8 coins;
DOGE has no 730d cache, HYPE history is shorter).

Alignment (target-correct, cf. AUDIT_2026-12-28): features from
completed candles <= i predict candle i+1 direction (close>=open = up,
tie = up, matching grader settlement). No lookahead: Series arrays at
i use candles[0..i] only; cross_series aligns leader by timestamp <= i.

Selector runs with perf_table={} — the historical table this script
WRITES (regime_strategy_perf.json) is in-sample for this backtest and
must not grade itself. Live selector applies it shrunk/capped only.

Caveats: direction hit-rate only, no fees/spread/market price (that is
what paper-forward beat-the-mid grading is for); Binance USDT candles
vs Kalshi BRTI settlement basis; overlapping windows across coins are
correlated, so pooled n overstates independence.
"""
import json, math, os, sys, time
from collections import defaultdict
import regime_strategies as rs

HERE = os.path.dirname(os.path.abspath(__file__))
COINS = ["BTC", "ETH", "SOL", "XRP", "HYPE", "NEAR", "BNB", "ZEC"]
WARMUP = 300

def load(coin):
    p = os.path.join(HERE, "kline_cache", f"{coin}_15m_730d.json")
    with open(p) as fh:
        return json.load(fh)["candles"]

class Tally:
    def __init__(self):
        self.d = defaultdict(lambda: [0, 0])  # key -> [wins, n]
    def add(self, key, win):
        t = self.d[key]; t[1] += 1; t[0] += int(win)
    def table(self):
        return {k: {"wins": w, "n": n,
                    "hit": round(w / n, 4) if n else None}
                for k, (w, n) in sorted(self.d.items())}

def fmt(tally, title):
    lines = [f"### {title}", "", "| bucket | hit | n |", "|---|---|---|"]
    for k, v in tally.table().items():
        lines.append(f"| {k} | {v['hit']*100:.1f}% | {v['n']:,} |"
                     if v["n"] else f"| {k} | — | 0 |")
    return "\n".join(lines)

def main():
    t0 = time.time()
    series = {c: rs.Series(load(c)) for c in COINS}
    # cross-asset: leader BTC (ETH for BTC itself)
    cross = {}
    for c in COINS:
        leader = "ETH" if c == "BTC" else "BTC"
        cross[c] = rs.cross_series(series[c], series[leader])
    regime_next_up, regime_sel = Tally(), Tally()
    strat_active, strat_strong, strat_by_regime = Tally(), Tally(), Tally()
    sel_all, sel_by_coin, sel_by_strategy, sel_half = (Tally(), Tally(),
                                                       Tally(), Tally())
    sel_transition, nt_buckets, nt_move = Tally(), Tally(), defaultdict(list)
    spill_follow, spill_buckets, sel_spill_agree = Tally(), Tally(), Tally()
    relmom_follow = Tally()
    bo_trig, mr_exh = Tally(), Tally()
    records = []  # for walk-forward hist-table selector evaluation
    perf = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    total = selected = ties = 0
    # global time midpoint for half-split (by timestamp, not index)
    all_t = [series[c].t[WARMUP] for c in COINS]
    all_end = [series[c].t[-1] for c in COINS]
    t_mid = (min(all_t) + max(all_end)) / 2
    for coin in COINS:
        s = series[coin]
        sp = cross[coin]["spillover"]
        rm = cross[coin]["rel_mom16_z"]
        for i in range(WARMUP, s.n - 1):
            nxt_up = s.c[i+1] >= s.o[i+1]
            if s.c[i+1] == s.o[i+1]:
                ties += 1
            regime = rs.regime_at(s, i, evidence=False)
            st = rs.strategies(regime["features"], regime,
                               evidence=False)
            sel = rs.select_strategy(regime, st, perf_table={})
            total += 1
            top = regime["top"]
            records.append((s.t[i], top,
                            tuple(regime["probs"][r] for r in rs.REGIMES),
                            {k: (st[k]["setup_prob"], st[k]["direction"],
                                 st[k]["p_up"]) for k in
                             ("momentum_continuation", "mean_reversion",
                              "breakout", "no_trade")},
                            nxt_up))
            if st["breakout"]["setup_prob"] >= 0.5:
                bo_trig.add("triggered" if st["breakout"]["triggered"]
                            else "armed",
                            nxt_up == (st["breakout"]["direction"] == "up"))
            if st["mean_reversion"]["setup_prob"] >= 0.5:
                mr_exh.add(f"exh={len(st['mean_reversion']['exhaustion'])}",
                           nxt_up == (st["mean_reversion"]["direction"]
                                      == "up"))
            regime_next_up.add(top, nxt_up)
            for name in ("momentum_continuation", "mean_reversion",
                         "breakout"):
                v = st[name]
                win = nxt_up == (v["direction"] == "up")
                if v["setup_prob"] >= 0.5:
                    strat_active.add(name, win)
                    strat_by_regime.add(f"{name}@{top}", win)
                    p = perf[name][top]; p[1] += 1; p[0] += int(win)
                if v["setup_prob"] >= 0.65:
                    strat_strong.add(name, win)
            nt = st["no_trade"]["setup_prob"]
            bucket = ("nt>=0.55" if nt >= 0.55 else
                      "nt 0.35-0.55" if nt >= 0.35 else "nt<0.35")
            # would the best directional lean have won? (no-trade value
            # = it flags windows where direction is a coin flip / move
            # is tiny)
            best_dir = max(
                ("momentum_continuation", "mean_reversion", "breakout"),
                key=lambda k: st[k]["setup_prob"])
            nt_buckets.add(bucket, nxt_up ==
                           (st[best_dir]["direction"] == "up"))
            nt_move[bucket].append(abs(math.log(s.c[i+1] / s.o[i+1])))
            if sel["selected"]:
                selected += 1
                win = nxt_up == (sel["direction"] == "up")
                sel_all.add("selector", win)
                sel_by_coin.add(coin, win)
                sel_by_strategy.add(sel["selected"], win)
                sel_half.add("first_half" if s.t[i] < t_mid
                             else "second_half", win)
                regime_sel.add(top, win)
                sel_transition.add(
                    "transitioning" if regime["transitioning"]
                    else "stable", win)
                if sp[i] is not None and abs(sp[i]) > 0.05:
                    sel_spill_agree.add(
                        "spillover_agrees" if (sp[i] > 0) ==
                        (sel["direction"] == "up")
                        else "spillover_disagrees", win)
            if sp[i] is not None and abs(sp[i]) > 0.05:
                win = nxt_up == (sp[i] > 0)
                spill_follow.add("follow_spillover_|s|>0.05", win)
                spill_buckets.add(
                    "|s| 0.05-0.15" if abs(sp[i]) < 0.15 else
                    "|s| 0.15-0.30" if abs(sp[i]) < 0.30 else
                    "|s|>=0.30", win)
            if rm[i] is not None and abs(rm[i]) > 0.5:
                # relative-strength continuation vs reversion check:
                # follow the coin's relative momentum sign
                relmom_follow.add("follow_rel_mom16_|z|>0.5",
                                  nxt_up == (rm[i] > 0))
        print(f"{coin}: done n={s.n} elapsed={time.time()-t0:.0f}s",
              flush=True)
    # Walk-forward: hist perf table from FIRST half only, selector on
    # SECOND half with vs without it (honest OOS incremental value).
    perf_first = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for t, top, _p, setups, nxt_up in records:
        if t >= t_mid:
            continue
        for name in ("momentum_continuation", "mean_reversion",
                     "breakout"):
            prob, direction, _pu = setups[name]
            if prob >= 0.5:
                cell = perf_first[name][top]
                cell[1] += 1
                cell[0] += int(nxt_up == (direction == "up"))
    perf_first = {n: {r: {"n": c[1], "hit": c[0] / c[1] if c[1] else None}
                      for r, c in regs.items()}
                  for n, regs in perf_first.items()}
    wf = Tally()
    for t, top, probs_t, setups, nxt_up in records:
        if t < t_mid:
            continue
        regime = {"top": top,
                  "probs": dict(zip(rs.REGIMES, probs_t))}
        strats = {k: {"setup_prob": v[0], "direction": v[1],
                      "p_up": v[2]} for k, v in setups.items()}
        for label, table in (("second_half_no_hist", {}),
                             ("second_half_walkforward_hist", perf_first)):
            sel = rs.select_strategy(regime, strats, perf_table=table)
            if sel["selected"]:
                wf.add(label, nxt_up == (sel["direction"] == "up"))
            wf.add(label + "_windows", True)  # denominator bookkeeping
    # strip bookkeeping rows into counts
    wf_counts = {k: v["n"] for k, v in wf.table().items()
                 if k.endswith("_windows")}
    results = {
        "windows": total, "selected": selected,
        "selected_frac": round(selected / total, 4), "ties": ties,
        "regime_next_up_rate": regime_next_up.table(),
        "selector_hit_by_regime": regime_sel.table(),
        "strategy_active_ge0.5": strat_active.table(),
        "strategy_strong_ge0.65": strat_strong.table(),
        "strategy_by_regime": strat_by_regime.table(),
        "selector": sel_all.table(),
        "selector_by_coin": sel_by_coin.table(),
        "selector_by_strategy": sel_by_strategy.table(),
        "selector_half_split": sel_half.table(),
        "selector_transitioning": sel_transition.table(),
        "no_trade_buckets_best_lean_hit": nt_buckets.table(),
        "no_trade_buckets_mean_abs_next_move_bp": {
            k: round(10000 * sum(v) / len(v), 2)
            for k, v in nt_move.items()},
        "spillover_follow": spill_follow.table(),
        "spillover_buckets": spill_buckets.table(),
        "selector_x_spillover": sel_spill_agree.table(),
        "rel_mom_follow": relmom_follow.table(),
        "breakout_triggered_vs_armed": bo_trig.table(),
        "mean_reversion_by_exhaustion_count": mr_exh.table(),
        "walkforward_hist_selector": {
            k: v for k, v in wf.table().items()
            if not k.endswith("_windows")},
        "walkforward_second_half_windows": wf_counts,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    with open(os.path.join(HERE, "regime_strategies_results.json"),
              "w") as fh:
        json.dump(results, fh, indent=1)
    perf_out = {name: {reg: {"n": n, "hit": round(w / n, 4) if n else None}
                       for reg, (w, n) in sorted(regs.items())}
                for name, regs in perf.items()}
    with open(os.path.join(HERE, "regime_strategy_perf.json"), "w") as fh:
        json.dump(perf_out, fh, indent=1)
    print(f"\nwindows={total:,} selected={selected:,} "
          f"({selected/total*100:.1f}%) ties={ties} "
          f"elapsed={time.time()-t0:.0f}s")
    for tally, title in [
            (sel_all, "Selector (selected only)"),
            (sel_by_strategy, "Selector by strategy"),
            (sel_half, "Selector half-split"),
            (sel_by_coin, "Selector by coin"),
            (strat_active, "Strategies active (setup>=0.5)"),
            (strat_strong, "Strategies strong (setup>=0.65)"),
            (regime_sel, "Selector hit by regime"),
            (regime_next_up, "Next-candle up-rate by regime (base)"),
            (sel_transition, "Selector transitioning vs stable"),
            (nt_buckets, "No-trade buckets: best-lean hit"),
            (spill_follow, "Cross-asset spillover follow"),
            (spill_buckets, "Spillover buckets"),
            (sel_spill_agree, "Selector x spillover agreement"),
            (relmom_follow, "Relative momentum follow"),
            (bo_trig, "Breakout triggered vs armed (setup>=0.5)"),
            (mr_exh, "Mean reversion by exhaustion count"),
            (wf, "Walk-forward hist selector (2nd half)")]:
        print("\n" + fmt(tally, title))
    print("\nmean |next move| bp by no-trade bucket:",
          results["no_trade_buckets_mean_abs_next_move_bp"])
    print("\nstrategy x regime (setup>=0.5):")
    print(fmt(strat_by_regime, "strategy@regime"))

if __name__ == "__main__":
    main()
