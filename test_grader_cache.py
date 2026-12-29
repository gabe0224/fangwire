#!/usr/bin/env python3
"""Synthetic tests for the grader bulk-fetch/cache repair
(2026-12-28). No network: bulk/CLV fetchers are monkeypatched.
Run: python3 -m unittest test_grader_cache -v"""
import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

import signal_engine as se

UTC = timezone.utc
BASE = datetime(2026, 12, 28, 0, 0, tzinfo=UTC)  # a window open
NOW = BASE + timedelta(days=1)


def close_at(i):
    """Close dt of the i-th 15m window after BASE."""
    return BASE + timedelta(minutes=15 * (i + 1))


def open_ms(i):
    return int((BASE + timedelta(minutes=15 * i)).timestamp()) * 1000


def candle(i, up=True, src="coinbase"):
    return {"t": open_ms(i), "o": 100.0, "c": 101.0 if up else 99.0,
            "src": src}


class GraderCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache_path = os.path.join(self.tmp.name, "grader_cache.json")

    def tearDown(self):
        self.tmp.cleanup()

    def prefetch(self, needed, now=NOW):
        cache = se._load_grader_cache(self.cache_path)
        return se._prefetch_window_candles(needed, now, cache,
                                           self.cache_path)

    def test_bulk_once_per_coin_then_cache(self):
        needed = [("BTC", close_at(i)) for i in range(3)] + \
                 [("ETH", close_at(i)) for i in range(2)]
        calls = []

        def fake_bulk(coin, opens):
            calls.append(coin)
            return {m: {"t": m, "o": 1.0, "c": 2.0, "src": "coinbase"}
                    for m in opens}

        with mock.patch.object(se, "_bulk_coinbase_candles", fake_bulk), \
                mock.patch.object(se, "_bulk_binance_candles",
                                  side_effect=AssertionError(
                                      "Binance is fallback only")):
            out = self.prefetch(needed)
            self.assertEqual(sorted(calls), ["BTC", "ETH"])  # 1/coin
            self.assertTrue(all(out[k]["c"] == 2.0 for k in needed))
            calls.clear()
            out2 = self.prefetch(needed)  # warm cache: no fetches
            self.assertEqual(calls, [])
            self.assertEqual(out, out2)

    def test_negative_cached_with_ttl(self):
        needed = [("BTC", close_at(0)), ("BTC", close_at(1))]
        calls = []

        def fake_bulk(coin, opens):
            calls.append(list(opens))
            return {open_ms(0): candle(0)}  # window 1 absent

        with mock.patch.object(se, "_bulk_coinbase_candles", fake_bulk), \
                mock.patch.object(se, "_binance_blocked",
                                  return_value=False), \
                mock.patch.object(se, "_bulk_binance_candles",
                                  return_value={}):
            out = self.prefetch(needed)
            self.assertIsNone(out[("BTC", close_at(1))])
            self.prefetch(needed)
            self.assertEqual(len(calls), 1)  # negative served from cache
            # Expire the negative entry: only that window refetches.
            cache = se._load_grader_cache(self.cache_path)
            key = f"coinbase-primary|BTC|{open_ms(1)}"
            cache["candles"][key]["fetched_at"] -= 7 * 3600
            se._save_grader_cache(self.cache_path, cache)
            self.prefetch(needed)
            self.assertEqual(calls[-1], [open_ms(1)])

    def test_coinbase_fail_binance_fallback_labeled(self):
        needed = [("BTC", close_at(0)), ("BTC", close_at(1))]

        def boom(coin, opens):
            raise RuntimeError("coinbase down")

        def fake_binance(coin, opens):
            return {m: candle(0, src="binance") for m in opens}

        with mock.patch.object(se, "_bulk_coinbase_candles", boom), \
                mock.patch.object(se, "_binance_blocked",
                                  return_value=False), \
                mock.patch.object(se, "_bulk_binance_candles",
                                  fake_binance):
            out = self.prefetch(needed)
        self.assertEqual(out[("BTC", close_at(0))]["src"], "binance")
        self.assertEqual(out[("BTC", close_at(1))]["src"], "binance")

    def test_coinbase_gap_binance_fills_only_gap(self):
        needed = [("BTC", close_at(0)), ("BTC", close_at(1))]
        binance_calls = []

        def fake_coinbase(coin, opens):
            return {open_ms(0): candle(0)}  # window 1 missing

        def fake_binance(coin, opens):
            binance_calls.append(list(opens))
            return {m: candle(1, src="binance") for m in opens}

        with mock.patch.object(se, "_bulk_coinbase_candles",
                               fake_coinbase), \
                mock.patch.object(se, "_binance_blocked",
                                  return_value=False), \
                mock.patch.object(se, "_bulk_binance_candles",
                                  fake_binance):
            out = self.prefetch(needed)
        self.assertEqual(binance_calls, [[open_ms(1)]])
        self.assertEqual(out[("BTC", close_at(0))]["src"], "coinbase")
        self.assertEqual(out[("BTC", close_at(1))]["src"], "binance")

    def test_binance_blocked_coinbase_primary_unaffected(self):
        needed = [("BTC", close_at(0))]

        def boom(coin, opens):
            raise AssertionError("Binance must not be called")

        with mock.patch.object(se, "_binance_blocked", return_value=True), \
                mock.patch.object(se, "_bulk_binance_candles", boom), \
                mock.patch.object(
                    se, "_bulk_coinbase_candles",
                    lambda coin, opens: {m: candle(0)
                                         for m in opens}):
            out = self.prefetch(needed)
        self.assertEqual(out[("BTC", close_at(0))]["src"], "coinbase")

    def test_stale_binance_fallback_cache_refetches_coinbase(self):
        needed = [("BTC", close_at(0))]
        key = f"coinbase-primary|BTC|{open_ms(0)}"
        cache = {"candles": {key: {"value": candle(0, src="binance"),
                                   "fetched_at": NOW.timestamp() - 7*3600}},
                 "clv_mid_yes": {}}
        se._save_grader_cache(self.cache_path, cache)
        with mock.patch.object(
                se, "_bulk_coinbase_candles",
                lambda coin, opens: {m: candle(0) for m in opens}):
            out = self.prefetch(needed)
        self.assertEqual(out[("BTC", close_at(0))]["src"], "coinbase")

    def test_both_sources_fail_no_negative_cache(self):
        needed = [("BTC", close_at(0))]

        def boom(coin, opens):
            raise RuntimeError("down")

        with mock.patch.object(se, "_binance_blocked", return_value=False), \
                mock.patch.object(se, "_bulk_binance_candles", boom), \
                mock.patch.object(se, "_bulk_coinbase_candles", boom):
            out = self.prefetch(needed)
        self.assertIsNone(out[("BTC", close_at(0))])
        cache = se._load_grader_cache(self.cache_path)
        self.assertEqual(cache["candles"], {})  # error != negative

    def test_fresh_window_not_persisted(self):
        close_dt = NOW - timedelta(seconds=30)  # closed 30s ago
        open_ms_fresh = int(close_dt.timestamp()) * 1000 - 900_000
        with mock.patch.object(
                se, "_bulk_coinbase_candles",
                lambda coin, opens: {m: {"t": m, "o": 1.0, "c": 2.0,
                                         "src": "coinbase"}
                                     for m in opens}):
            out = self.prefetch([("BTC", close_dt)], now=NOW)
        self.assertIsNotNone(out[("BTC", close_dt)])
        cache = se._load_grader_cache(self.cache_path)
        self.assertNotIn(f"coinbase-primary|BTC|{open_ms_fresh}",
                         cache["candles"])

    def test_coinbase_chunking(self):
        opens = [open_ms(i) for i in range(700)]  # >300-window span
        urls = []

        def fake_http(url, timeout=10):
            urls.append(url)
            q = dict(p.split("=", 1) for p in url.split("?", 1)[1]
                     .split("&"))
            start = datetime.fromisoformat(q["start"].replace("%2B", "+"))
            end = datetime.fromisoformat(q["end"].replace("%2B", "+"))
            rows, t = [], int(start.timestamp())
            while t <= int(end.timestamp()):  # end inclusive, as live
                rows.append([t, 99.0, 101.0, 100.0, 100.5, 1.0])
                t += 900
            self.assertLessEqual(len(rows), 300)
            return rows

        with mock.patch.object(se, "http_get_json", fake_http):
            found = se._bulk_coinbase_candles("BTC", opens)
        self.assertEqual(len(urls), 3)
        self.assertEqual(sorted(found), opens)
        self.assertTrue(all(c["src"] == "coinbase"
                            for c in found.values()))

    def test_binance_pagination(self):
        opens = [open_ms(0), open_ms(2500)]
        pages = []

        def fake_http(url, timeout=10):
            q = dict(p.split("=", 1) for p in url.split("?", 1)[1]
                     .split("&"))
            start, end = int(q["startTime"]), int(q["endTime"])
            pages.append(start)
            last = min(start + 999 * 900_000, end)
            return [[t, "100", "101", "99", "100.5", "1", 0, "100",
                     0, 0, "50", 0]
                    for t in range(start, last + 1, 900_000)]

        with mock.patch.object(se, "http_get_json", fake_http):
            found = se._bulk_binance_candles("BTC", opens)
        self.assertEqual(len(pages), 3)
        self.assertEqual(sorted(found), opens)

    def graded_rows(self, n=20):
        rows = []
        for i in range(n):
            call = "BUY UP" if i % 2 == 0 else "BUY DOWN"
            rows.append(({"coin": "BTC", "call": call,
                          "kalshi_15m": {"ticker": f"KXBTC15M-T{i}",
                                         "close_time": close_at(i)
                                         .strftime("%Y-%m-%dT%H:%M:%SZ"),
                                         "yes_bid": 0.45,
                                         "yes_ask": 0.55}},
                         True, True, 0.0))
        return rows

    def test_clv_parallel_then_cache(self):
        graded = self.graded_rows()
        calls = []

        def fake_mid(coin, ticker, close_dt):
            calls.append(ticker)
            return 0.60

        cache = se._load_grader_cache(self.cache_path)
        with mock.patch.object(se, "_kalshi_t60_mid_yes", fake_mid):
            vals = se._clv_values(graded, NOW, cache, self.cache_path)
            self.assertEqual(len(calls), 20)
            # UP: 60-55=+5c; DOWN: 40-55=-15c; graded order kept.
            self.assertEqual([round(v, 6) for v in vals],
                             [5.0, -15.0] * 10)
            calls.clear()
            cache2 = se._load_grader_cache(self.cache_path)
            vals2 = se._clv_values(graded, NOW, cache2, self.cache_path)
            self.assertEqual(calls, [])  # warm cache
            self.assertEqual(vals, vals2)

    def test_clv_negative_cached_and_429_stops(self):
        graded = self.graded_rows(4)
        cache = se._load_grader_cache(self.cache_path)
        with mock.patch.object(se, "_kalshi_t60_mid_yes",
                               return_value=None) as m:
            self.assertEqual(
                se._clv_values(graded, NOW, cache, self.cache_path), [])
            self.assertEqual(m.call_count, 4)
            cache2 = se._load_grader_cache(self.cache_path)
            se._clv_values(graded, NOW, cache2, self.cache_path)
            self.assertEqual(m.call_count, 4)  # negatives cached

        os.remove(self.cache_path)
        graded = self.graded_rows(40)
        calls = []

        def boom(coin, ticker, close_dt):
            calls.append(ticker)
            raise urllib.error.HTTPError("url", 429, "slow down",
                                         None, None)

        cache = se._load_grader_cache(self.cache_path)
        with mock.patch.object(se, "_kalshi_t60_mid_yes", boom):
            vals = se._clv_values(graded, NOW, cache, self.cache_path)
        self.assertEqual(vals, [])
        self.assertLessEqual(len(calls), se.GRADER_CLV_WORKERS)
        cache2 = se._load_grader_cache(self.cache_path)
        self.assertEqual(cache2["clv_mid_yes"], {})  # errors uncached


class ScorePaperEquivalenceTest(unittest.TestCase):
    """Default bulk/cache grading must print exactly what the old
    sequential injected-fetcher grading prints on the same log."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "paper_log.jsonl")
        self.cache_path = os.path.join(self.tmp.name, "grader_cache.json")
        self.now = BASE + timedelta(hours=2)

        def row(coin, call, i, shadow=None, complete=True):
            r = {"ts": (BASE + timedelta(minutes=15 * i + 3))
                 .isoformat(),
                 "coin": coin, "call": call, "price": 100.0,
                 "score": 0.3, "reliability": 5, "mispriced": False,
                 "kalshi_15m": {"ticker": f"KX{coin}15M-T{i}",
                                "close_time": close_at(i)
                                .strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "yes_bid": 0.45, "yes_ask": 0.55}}
            if shadow:
                r["shadow"] = shadow
            if not complete:
                r["kalshi_15m"] = {"close_time": r["kalshi_15m"]
                                   ["close_time"]}
                del r["reliability"]
            return r

        rows = [
            row("BTC", "BUY UP", 0),                    # up: win
            row("BTC", "BUY DOWN", 0, complete=False),  # dup, dropped
            row("BTC", "BUY DOWN", 1),                  # up: loss
            row("ETH", "BUY DOWN", 0),                  # down: win
            row("ETH", "SIT OUT", 1,
                shadow={"meanrev_fade": 0.5, "shift_watch": 0.6}),
            row("BTC", "BUY UP", 20),                   # pending
        ]
        with open(self.log, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        self.candles = {("BTC", close_at(0)): candle(0, up=True),
                        ("BTC", close_at(1)): candle(1, up=True),
                        ("ETH", close_at(0)): candle(0, up=False),
                        ("ETH", close_at(1)): candle(1, up=True)}

    def tearDown(self):
        self.tmp.cleanup()

    def run_score(self, **kw):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), \
                contextlib.redirect_stderr(io.StringIO()):
            se.score_paper(path=self.log, now=self.now, **kw)
        return buf.getvalue()

    def test_default_matches_injected_and_warm_cache(self):
        injected = self.run_score(
            candle_fetch=lambda coin, close_dt:
                self.candles.get((coin, close_dt)),
            clv_fetch=lambda coin, ticker, close_dt, call, k:
                se._clv_cents_from_mid(0.60, call, k))
        self.assertIn("2/3 = 66.7%", injected)
        self.assertIn("shift_watch flagged", injected)
        # CLV: UP +5c, DOWN -15c, DOWN -15c -> mean -8.33c.
        self.assertNotIn("CLV vs", injected)  # accuracy only, the maintainer 2026-12-29
        self.assertIn("CORE ACCURACY:", injected)

        def fake_bulk(coin, opens):
            return {m: c for (cn, close_dt), c in self.candles.items()
                    if cn == coin
                    for m in [int(close_dt.timestamp()) * 1000 - 900_000]
                    if m in opens}

        with mock.patch.object(se, "_bulk_coinbase_candles", fake_bulk), \
                mock.patch.object(se, "_kalshi_t60_mid_yes",
                                  return_value=0.60):
            default = self.run_score(cache_path=self.cache_path)
        self.assertEqual(injected, default)

        def boom(*a, **kw):
            raise AssertionError("warm cache must not fetch")

        with mock.patch.object(se, "_bulk_binance_candles", boom), \
                mock.patch.object(se, "_bulk_coinbase_candles", boom), \
                mock.patch.object(se, "_kalshi_t60_mid_yes", boom):
            warm = self.run_score(cache_path=self.cache_path)
        self.assertEqual(injected, warm)


if __name__ == "__main__":
    unittest.main()
