"""ChartScanAI Web Push sender (the maintainer: alerts to my phone).

Server trigger: paper scan (cron, every 15m) -> log_paper() ->
maybe_send(results). Subscriptions live in Cloudflare KV (free tier,
namespace fangwire-push), fetched from the Worker with a shared
secret. Sends via pywebpush + VAPID private key kept locally
(.vapid_private.pem, chmod 600, never in the Worker or app).
Anti-spam: only flagged setups >= subscriber pushMin (default 65),
30-min cooldown per coin+direction per subscription, quiet hours
per subscriber prefs (default 23:00-07:00 subscriber tz).
Failure-isolated: push errors never break the scan/log.
"""
import json
import os
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, ".push_state.json")
SUBS_URL = "https://fangwire.batchandbuild.workers.dev/api/push-subs"


def _secret():
    with open(os.path.join(HERE, ".push_secret")) as f:
        return f.read().strip()


def fetch_subs():
    req = urllib.request.Request(
        SUBS_URL, headers={"x-push-secret": _secret(),
                           "User-Agent": "fangwire-scan"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def _load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_state(state):
    try:
        with open(STATE, "w") as f:
            json.dump(state, f)
    except Exception:
        pass


def _in_quiet(prefs, now=None):
    if not prefs.get("quiet", True):
        return False
    tz = prefs.get("tz") or "America/Chicago"
    try:
        hour = (now or datetime.now(ZoneInfo(tz))).hour
    except Exception:
        hour = datetime.now(ZoneInfo("America/Chicago")).hour
    start, end = prefs.get("quietStart", 23), prefs.get("quietEnd", 7)
    return hour >= start or hour < end


def _send(sub, payload):
    from pywebpush import webpush, WebPushException
    try:
        webpush(subscription_info=sub, data=json.dumps(payload),
                vapid_private_key=os.path.join(HERE, ".vapid_private.pem"),
                vapid_claims={"sub": "mailto:YOUR_EMAIL@example.com"},
                timeout=15)
        return True
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        print(f"  [push] send failed ({code}): {str(e)[:160]}")
        return False
    except Exception as e:
        print(f"  [push] send error: {str(e)[:160]}")
        return False


def maybe_send(results):
    """Called after paper log write. Sends queued test pushes and
    strong ChartScanAI setups. Never raises."""
    try:
        data = fetch_subs()
    except Exception as e:
        print(f"  [push] subs fetch skipped: {str(e)[:160]}")
        return
    subs = data.get("subs") or []
    tests = data.get("tests") or []
    if not subs:
        return
    by_endpoint = {(s.get("subscription") or {}).get("endpoint"): s
                   for s in subs}
    for t in tests:
        s = by_endpoint.get(t.get("endpoint"))
        if s:
            _send(s["subscription"], {
                "title": "FANGWIRE ChartScanAI — server push works ✅",
                "body": "This came from the server scan. Strong shift "
                        "setups will land here, even with the app closed.",
                "url": "/", "tag": "chartscanai-test"})
    flagged = []
    for r in results:
        for sig in (r.get("shadow") or {}).get("signals", []):
            if sig.get("name") == "chartscanai" and sig.get("flagged"):
                flagged.append((r, sig))
    if not flagged:
        return
    state = _load_state()
    now = time.time()
    for s in subs:
        sub = s.get("subscription") or {}
        prefs = s.get("prefs") or {}
        if _in_quiet(prefs):
            continue
        push_min = prefs.get("pushMin", 65)
        for r, sig in flagged:
            strength = sig.get("strength") or int(abs(sig["value"]) * 100)
            if strength < push_min:
                continue
            direction = "UP" if sig["value"] > 0 else "DOWN"
            key = f"{sub.get('endpoint','')[-24:]}:{r['coin']}:{direction}"
            if now - state.get(key, 0) < 30 * 60:
                continue
            shift = sig.get("tier") == "shift"
            import chartscanai
            market = prefs.get("market") or "kalshi"
            if market not in chartscanai.MARKETS:
                market = "kalshi"
            timing = chartscanai.entry_timing(
                strength=strength, market=market)
            word = chartscanai.market_action_word(direction, market)
            label = chartscanai.MARKETS[market]["label"]
            ok = _send(sub, {
                "title": f"{'▲' if direction=='UP' else '▼'} {word}"
                         f" — {r['coin']} on {label}"
                         f"{' ⚡ SHIFT' if shift else ''}",
                "body": f"ChartScanAI setup {strength}/100. "
                        f"{timing['text']}. "
                        f"Paper-test, not financial advice.",
                "url": "/", "tag": f"chartscanai-{r['coin']}-{direction}"})
            if ok:
                state[key] = now
    _save_state(state)


def maybe_send_late(rows):
    """2-minute end-call push (the maintainer 2026-12-29). Default OFF:
    only subscribers with prefs.latePush=true. Quiet hours respected,
    one push per ticker per subscription. Never raises."""
    try:
        data = fetch_subs()
    except Exception as e:
        print(f"  [push] late subs fetch skipped: {str(e)[:160]}")
        return
    subs = [s for s in (data.get("subs") or [])
            if (s.get("prefs") or {}).get("latePush")]
    if not subs or not rows:
        return
    state = _load_state()
    for s in subs:
        prefs = s.get("prefs") or {}
        if _in_quiet(prefs):
            continue
        ep = (s.get("subscription") or {}).get("endpoint", "")
        for r in rows:
            key = f"late:{r['ticker']}:{hash(ep) & 0xffffffff:x}"
            if key in state:
                continue
            state[key] = time.time()
            up = r["call"] == "UP"
            _send(s["subscription"], {
                "title": f"⏱️ 2-min end call — {r['coin']} settles "
                         f"{r['call']} {r['confidence']:.0%}",
                "body": f"{'BUY YES' if up else 'BUY NO'} ask "
                        f"{r['ask_cents']}¢, {r['sec_left']}s left. "
                        f"Near-settlement: price usually reflects it.",
                "url": "/", "tag": f"late-{r['ticker']}"})
    # prune dedupe state older than a day
    cutoff = time.time() - 86400
    state = {k: v for k, v in state.items()
             if not isinstance(v, (int, float)) or v > cutoff}
    _save_state(state)
