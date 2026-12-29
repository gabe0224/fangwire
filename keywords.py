#!/usr/bin/env python3
"""
Keyword-convergence module for the crypto signal engine.

the maintainer's idea (2026-12-26): automatically check each coin against a fixed
set of keywords across social conversation (his connected Instagram /
Facebook / Threads, read-only, plus forums/web search results), count how
often the keywords hit, and feed that count into the algorithm as a
weighted score.

How it works
------------
1. Each coin has identifier terms (name, ticker, cashtag, nicknames).
2. Three directional buckets are matched in any post that mentions a coin:
   - BULLISH convergence terms  (breakout, moon, accumulation, ...)
   - BEARISH convergence terms  (dump, crash, capitulation, ...)
   - HIGH-AROUSAL neutral terms (whale alert, unlock, listing, ...) — these
     say "something is happening" without saying which way; they amplify
     magnitude, never direction.
3. Negation basics: "not bullish", "no breakout", "never pumping" flip the
   hit to the opposite bucket at 70% weight. Sarcasm is NOT handled —
   "great, another dump, love it" will score bearish (which is arguably
   right) but "sure, BTC to the moon 🙄" scores bullish and is wrong.
   Keyword counting is crude; see DESIGN.md limitations.
4. Convergence means INDEPENDENT authors. One spammer posting 20 times is
   dampened (1/sqrt(n) per repeat, hard cap 5 posts/author/coin) and
   copy-paste duplicates are dropped. Strength saturates at ~25 unique
   authors.
5. Every hit is weighted by: term strength x recency decay (45-min
   half-life) x engagement (log-scaled likes+comments) x author dampening.
6. Mention velocity is compared to a rolling baseline stored in
   social_baseline.json (EMA per coin). A spike vs baseline boosts the
   score; a quiet scan dampens it. First scans have no baseline -> factor 1.

Score formula (per coin), documented in DESIGN.md:
    direction = (bull_w - bear_w) / (bull_w + bear_w)          [-1, +1]
    strength  = log1p(unique_authors) / log1p(25)              [ 0,  1]
    arousal_f = 1 + min(0.30, arousal_w / 10)                  [1, 1.3]
    velocity_f= clamp(0.7 + 0.3 * velocity_ratio, 0.7, 1.3)   (1.0 if no baseline)
    confidence= min(1, (bull_w + bear_w) / 3)   # thin evidence -> near 0
    score     = clamp(direction * (0.35 + 0.65*strength) * confidence
                      * arousal_f * velocity_f)

The engine cannot call Muse's social search itself. Muse (main agent or a
scheduled scan following SCAN_PLAYBOOK.md) searches the maintainer's connected
accounts read-only + forums/web and writes social_feed.json; this module
counts and scores whatever is in that file. Search results are a SAMPLE of
conversation, not a firehose — counts are comparable scan-to-scan only if
the search procedure stays the same (that's what SCAN_PLAYBOOK.md is for).
"""
import json, math, os, re, time

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "HYPE", "NEAR", "BNB", "ZEC"]
HERE = os.path.dirname(os.path.abspath(__file__))
BASELINE_PATH = os.path.join(HERE, "social_baseline.json")

# --------------------------------------------------------------------------
# Coin identifiers. "strong" terms identify the coin on their own.
# "ambiguous" bare words (near, hype, sol) are common English/Spanish words,
# so they only count when the post also has crypto context (see below).
# --------------------------------------------------------------------------
COIN_TERMS = {
    "BTC":  {"strong": ["btc", "$btc", "bitcoin", "satoshi", "sats"],
             "ambiguous": []},
    "ETH":  {"strong": ["eth", "$eth", "ethereum", "ether", "vitalik"],
             "ambiguous": []},
    "SOL":  {"strong": ["$sol", "solana"],
             "ambiguous": ["sol"]},
    "HYPE": {"strong": ["$hype", "hyperliquid"],
             "ambiguous": ["hype"]},
    "XRP":  {"strong": ["xrp", "$xrp", "ripple"],
             "ambiguous": []},
    "NEAR": {"strong": ["$near", "near protocol", "nearprotocol"],
             "ambiguous": ["near"]},
    "BNB":  {"strong": ["bnb", "$bnb", "binance coin", "bnb chain"],
             "ambiguous": []},
    "DOGE": {"strong": ["doge", "$doge", "dogecoin"],
             "ambiguous": []},
    "ZEC":  {"strong": ["zec", "$zec", "zcash"],
             "ambiguous": []},
}
# Context that disambiguates bare "near"/"hype"/"sol"
CRYPTO_CONTEXT = ["crypto", "coin", "token", "chart", "trade", "trading",
                  "long", "short", "buy", "sell", "price", "pump", "dump",
                  "bull", "bear", "ath", "listing", "airdrop", "wallet",
                  "exchange", "kalshi", "perp", "leverage", "support",
                  "resistance", "breakout", "breakdown", "$"]

# --------------------------------------------------------------------------
# Directional buckets with term weights.
# 1.0 = strong, unambiguous directional claim
# 0.6 = medium / commonly directional
# 0.3 = weak / slangy / often ironic
# --------------------------------------------------------------------------
BULLISH = {
    # strong
    "breakout": 1.0, "breaking out": 1.0, "all time high": 1.0, "ath": 0.9,
    "short squeeze": 1.0, "squeeze": 0.8, "accumulation": 0.9,
    "accumulating": 0.9, "etf inflow": 1.0, "inflows": 0.7,
    "buy the dip": 1.0, "dip buy": 0.9, "buying the dip": 1.0,
    "moon": 0.8, "mooning": 0.9, "pump": 0.8, "pumping": 0.8,
    "bullish": 1.0, "bull run": 1.0, "rally": 0.8, "rallying": 0.8,
    "surge": 0.8, "surging": 0.8, "rip": 0.7, "ripping": 0.8,
    "send it": 0.7, "parabolic": 0.9, "higher highs": 0.9,
    "support holding": 0.9, "holding support": 0.9, "bounce": 0.6,
    "bouncing": 0.6, "reversal up": 0.9, "golden cross": 0.9,
    "going long": 1.0, "longing": 0.9, "added long": 0.9,
    "undervalued": 0.7, "oversold": 0.6, "bottom is in": 1.0,
    "bottomed": 0.8, "up only": 0.7, "green candles": 0.6,
    "new high": 0.8, "price discovery": 0.8, "bid": 0.4,
    "buy": 0.4, "buying": 0.5, "long": 0.4, "higher": 0.3,
    "green": 0.3, "lfg": 0.4, "wagmi": 0.3, "diamond hands": 0.5,
    "hodl": 0.4, "stacking": 0.6, "loaded up": 0.7,
}
BEARISH = {
    "dump": 0.9, "dumping": 0.9, "crash": 1.0, "crashing": 1.0,
    "rug": 1.0, "rug pull": 1.0, "rugged": 1.0, "exit scam": 1.0,
    "liquidation": 0.9, "liquidations": 0.9, "liquidated": 0.9,
    "breakdown": 1.0, "breaking down": 1.0, "capitulation": 1.0,
    "capitulating": 1.0, "bearish": 1.0, "bear market": 0.9,
    "selloff": 0.9, "sell-off": 0.9, "selling off": 0.9,
    "tank": 0.8, "tanking": 0.8, "collapse": 1.0, "collapsing": 1.0,
    "bleed": 0.7, "bleeding": 0.8, "dead cat": 0.8, "lower lows": 0.9,
    "death cross": 0.9, "going short": 1.0, "shorting": 0.9,
    "added short": 0.9, "overvalued": 0.7, "overbought": 0.6,
    "top is in": 1.0, "topped out": 0.8, "distribution": 0.7,
    "exit": 0.5, "exiting": 0.6, "rekt": 0.7, "panic": 0.7,
    "panic selling": 1.0, "fear": 0.4, "scam": 0.8, "ponzi": 0.8,
    "dead": 0.5, "zero": 0.4, "going to zero": 1.0,
    "sell": 0.4, "selling": 0.5, "sold": 0.4, "short": 0.4,
    "lower": 0.3, "red": 0.3, "red candles": 0.6, "ngmi": 0.3,
    "paper hands": 0.4, "weak hands": 0.5, "bagholder": 0.6,
    "bagholding": 0.6, "knife": 0.4, "falling knife": 0.8,
}
# High-arousal neutral: attention/event terms. Amplify, never direct.
AROUSAL = {
    "whale alert": 1.0, "whale": 0.6, "unlock": 0.8, "token unlock": 1.0,
    "listing": 0.8, "listed": 0.6, "delisting": 1.0, "upgrade": 0.6,
    "mainnet": 0.6, "airdrop": 0.7, "volatile": 0.7, "volatility": 0.7,
    "huge move": 0.9, "big move": 0.8, "alert": 0.5, "breaking": 0.6,
    "announcement": 0.5, "partnership": 0.5, "hack": 1.0, "hacked": 1.0,
    "exploit": 1.0, "outage": 0.8, "halted": 0.9, "suspended": 0.8,
    "etf": 0.6, "sec": 0.5, "lawsuit": 0.7, "regulation": 0.5,
    "volume spike": 0.9, "open interest": 0.6, "funding": 0.5,
    "leverage": 0.4, "liquidation cascade": 1.0, "ath watch": 0.8,
}
NEGATIONS = {"not", "no", "never", "isn't", "isnt", "don't", "dont",
             "won't", "wont", "can't", "cant", "without", "hardly"}
NEGATION_FLIP_WEIGHT = 0.7   # flipped hit counts 70% (negation is fuzzy)
HALF_LIFE_MIN = 45

MAX_POST_AGE_MIN = 360.0   # audit 2026-12-28: decay ~0 beyond 6h but
# mentions/authors/velocity still counted at full weight -- stale posts
# must not make social look 'present'. Future-dated posts (>5m clock
# skew) previously got age clamped to 0 = full weight; skip them too.
FUTURE_TOLERANCE_SEC = 300.0
def post_age_min(p, now_ts):
    """Age in minutes, or None to skip (malformed/stale/future post)."""
    if not isinstance(p, dict):
        return None
    try:
        ts = float(p.get("ts", now_ts))
    except (TypeError, ValueError):
        return None
    if ts - now_ts > FUTURE_TOLERANCE_SEC:
        return None
    age = max(0.0, (now_ts - ts) / 60.0)
    return age if age <= MAX_POST_AGE_MIN else None
MAX_POSTS_PER_AUTHOR_COIN = 5
FULL_STRENGTH_AUTHORS = 25

def _term_regex(term):
    # word-boundary match; allow $ cashtags; phrases match with flexible space
    pat = re.escape(term).replace(r"\ ", r"\s+")
    if term.startswith("$"):
        return re.compile(r"(?<![a-z0-9])" + pat + r"(?![a-z0-9])")
    return re.compile(r"(?<![a-z0-9$])" + pat + r"(?![a-z0-9])")

_COMPILED = {}
def _rx(term):
    if term not in _COMPILED:
        _COMPILED[term] = _term_regex(term)
    return _COMPILED[term]

def _negated(text, match_start):
    """True if a negation word appears in the 3 tokens before the match."""
    clause = re.split(r"[.!?;:\n]", text[:match_start])[-1]
    before = re.findall(r"[a-z']+", clause)
    return any(tok in NEGATIONS for tok in before[-3:])

def _bucket_hits(text, bucket):
    """Return (weighted_hits, raw_count, flipped_weighted, flipped_count, terms).
    Longest terms first so 'rug pull' isn't double-counted as 'rug'."""
    claimed = []  # (start, end) spans already counted
    w = raw = fw = fraw = 0.0
    terms = {}
    for term, weight in sorted(bucket.items(), key=lambda kv: -len(kv[0])):
        for m in _rx(term).finditer(text):
            if any(m.start() < e and m.end() > s for s, e in claimed):
                continue
            claimed.append((m.start(), m.end()))
            if _negated(text, m.start()):
                fw += weight * NEGATION_FLIP_WEIGHT; fraw += 1
                terms[f"not {term}"] = terms.get(f"not {term}", 0) + 1
            else:
                w += weight; raw += 1
                terms[term] = terms.get(term, 0) + 1
    return w, int(raw), fw, int(fraw), terms

def coins_mentioned(text):
    """Which coins does this (lowercased) text mention?"""
    out = []
    has_context = any(c in text for c in CRYPTO_CONTEXT)
    for coin, spec in COIN_TERMS.items():
        if any(_rx(t).search(text) for t in spec["strong"]):
            out.append(coin)
        elif has_context and any(_rx(t).search(text) for t in spec["ambiguous"]):
            out.append(coin)
    return out

# --------------------------------------------------------------------------
# Baseline (mention velocity) state
# --------------------------------------------------------------------------
def load_baseline(path=BASELINE_PATH):
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_baseline(state, path=BASELINE_PATH):
    with open(path, "w") as f:
        json.dump(state, f, indent=1)

# --------------------------------------------------------------------------
# Main counter/scorer
# --------------------------------------------------------------------------
def keyword_scores(posts, now_ts=None, baseline=None, update_baseline=True,
                   baseline_path=BASELINE_PATH):
    """
    posts: list of dicts {text, author, ts (epoch s), platform?,
           likes?, comments?, followers?} — see README social_feed.json schema.
    Returns {coin: {score, mentions, authors, bull_hits, bear_hits,
                    arousal_hits, bull_w, bear_w, arousal_w, velocity_ratio,
                    top_terms, platforms}} for coins with >=1 mention.
    Coins with no mentions are absent (caller shows NO DATA, redistributes
    weight — never faked).
    """
    now_ts = now_ts or time.time()
    baseline = load_baseline(baseline_path) if baseline is None else baseline
    seen_text = set()
    author_coin_count = {}
    per = {c: {"mentions": 0, "authors": set(), "bull_authors": set(),
               "bear_authors": set(), "bull_w": 0.0, "bear_w": 0.0,
               "arousal_w": 0.0, "bull_hits": 0, "bear_hits": 0,
               "arousal_hits": 0, "terms": {}, "platforms": {}}
           for c in COINS}

    for p in posts:
        if not isinstance(p, dict):
            continue
        text = (p.get("text") or "").lower()
        if not text.strip():
            continue
        norm = re.sub(r"[^a-z0-9 ]", "", text)[:160]
        if norm in seen_text:
            continue                      # copy-paste / bot duplicate
        seen_text.add(norm)
        coins = coins_mentioned(text)
        if not coins:
            continue
        author = p.get("author") or "anon"
        age_min = post_age_min(p, now_ts)
        if age_min is None:
            continue
        decay = 0.5 ** (age_min / HALF_LIFE_MIN)
        engagement = 1.0 + min(1.0, math.log10(1 + (p.get("likes") or 0)
                                               + (p.get("comments") or 0)) / 3.0)
        reach = 0.7 + min(0.6, math.log10(max(10, p.get("followers") or 100)) / 10.0)
        bw, braw, bflip_w, bflip_raw, bterms = _bucket_hits(text, BULLISH)
        rw, rraw, rflip_w, rflip_raw, rterms = _bucket_hits(text, BEARISH)
        aw, araw, _afw, _afraw, aterms = _bucket_hits(text, AROUSAL)
        # Negated bullish ("not bullish") counts bearish and vice versa.
        bull_w_raw, bear_w_raw = bw + rflip_w, rw + bflip_w
        bull_hits_raw, bear_hits_raw = braw + rflip_raw, rraw + bflip_raw
        for coin in coins:
            key = (author, coin)
            author_coin_count[key] = author_coin_count.get(key, 0) + 1
            n = author_coin_count[key]
            if n > MAX_POSTS_PER_AUTHOR_COIN:
                continue                  # spam cap
            dampen = 1.0 / math.sqrt(n)   # repeat-author dampening
            w = decay * engagement * reach * dampen
            d = per[coin]
            d["mentions"] += 1
            d["authors"].add(author)
            if bull_w_raw > bear_w_raw:
                d["bull_authors"].add(author)
            elif bear_w_raw > bull_w_raw:
                d["bear_authors"].add(author)
            d["bull_w"] += w * bull_w_raw
            d["bear_w"] += w * bear_w_raw
            d["arousal_w"] += w * aw
            d["bull_hits"] += bull_hits_raw
            d["bear_hits"] += bear_hits_raw
            d["arousal_hits"] += araw
            plat = p.get("platform") or "unknown"
            d["platforms"][plat] = d["platforms"].get(plat, 0) + 1
            for t, c in list(bterms.items()) + list(rterms.items()) + list(aterms.items()):
                d["terms"][t] = d["terms"].get(t, 0) + c

    out = {}
    new_baseline = dict(baseline)
    for coin, d in per.items():
        if d["mentions"] == 0:
            continue
        total_dir = d["bull_w"] + d["bear_w"]
        direction = (d["bull_w"] - d["bear_w"]) / total_dir if total_dir else 0.0
        strength = min(1.0, math.log1p(len(d["authors"]))
                       / math.log1p(FULL_STRENGTH_AUTHORS))
        arousal_f = 1.0 + min(0.30, d["arousal_w"] / 10.0)
        base = baseline.get(coin, {}).get("mentions_ema")
        if base and base > 0:
            velocity_ratio = d["mentions"] / base
            velocity_f = max(0.7, min(1.3, 0.7 + 0.3 * velocity_ratio))
        else:
            velocity_ratio, velocity_f = None, 1.0
        confidence = min(1.0, total_dir / 3.0)  # ~3 weighted hits = full confidence
        score = max(-1.0, min(1.0, direction * (0.35 + 0.65 * strength)
                              * confidence * arousal_f * velocity_f))
        out[coin] = {
            "score": round(score, 3),
            "mentions": d["mentions"],
            "authors": len(d["authors"]),
            "bull_authors": len(d["bull_authors"]),
            "bear_authors": len(d["bear_authors"]),
            "bull_hits": d["bull_hits"], "bear_hits": d["bear_hits"],
            "arousal_hits": d["arousal_hits"],
            "bull_w": round(d["bull_w"], 2), "bear_w": round(d["bear_w"], 2),
            "arousal_w": round(d["arousal_w"], 2),
            "velocity_ratio": (round(velocity_ratio, 2)
                               if velocity_ratio is not None else None),
            "top_terms": [t for t, _ in sorted(d["terms"].items(),
                                               key=lambda x: -x[1])[:5]],
            "platforms": d["platforms"],
        }
        if update_baseline:
            prev = baseline.get(coin, {}).get("mentions_ema")
            ema = d["mentions"] if prev is None else 0.8 * prev + 0.2 * d["mentions"]
            new_baseline[coin] = {"mentions_ema": round(ema, 2),
                                  "scans": baseline.get(coin, {}).get("scans", 0) + 1,
                                  "updated": int(now_ts)}
    if update_baseline and out:
        save_baseline(new_baseline, baseline_path)
    return out

# --------------------------------------------------------------------------
# Stocktwits chatter one-word direction (the maintainer, 2026-12-26)
# "summarize all of the chatter for a one word direction with the
# majority of key words leading it in up/down/flat"
# split = (bull_w - bear_w) / (bull_w + bear_w); UP if split > +0.15,
# DOWN if split < -0.15, else FLAT. Thin sample (<3 keyword authors or
# <1.0 total weighted hits) is always FLAT, labeled thin. Display only:
# social score/weights unchanged. Stocktwits crowd skews permabull.
# Mirrors chatterVerdict() in app/worker.template.js.
# --------------------------------------------------------------------------
CHATTER_SPLIT = 0.15
CHATTER_MIN_AUTHORS = 3
CHATTER_MIN_WEIGHT = 1.0

def _term_list(term_counts, bucket, side):
    out = []
    for term, count in term_counts.items():
        base = term[4:] if term.startswith("not ") else term
        w = bucket.get(base, BULLISH.get(base, BEARISH.get(base, 0.5))) * count
        if term.startswith("not "):
            w *= NEGATION_FLIP_WEIGHT
        out.append({"term": term, "count": count,
                    "weight": round(w, 2), "side": side})
    return sorted(out, key=lambda x: (-x["weight"], -x["count"]))[:5]

def chatter_verdict(bull_w, bear_w, authors, bull_terms, bear_terms,
                    posts=0, newest_ts=None):
    total = bull_w + bear_w
    split = (bull_w - bear_w) / total if total else 0.0
    thin = authors < CHATTER_MIN_AUTHORS or total < CHATTER_MIN_WEIGHT
    word = ("FLAT" if thin else
            "UP" if split > CHATTER_SPLIT else
            "DOWN" if split < -CHATTER_SPLIT else "FLAT")
    bull_kw = _term_list(bull_terms, BULLISH, "bull")
    bear_kw = _term_list(bear_terms, BEARISH, "bear")
    # Negated terms flipped sides; their base weight lives in the other
    # bucket, but _term_list's fallback keeps ranking sane.
    leading = (bear_kw if word == "DOWN" else
               bull_kw if word == "UP" else
               bull_kw if split >= 0 else bear_kw)
    return {"word": word, "split": round(split, 3), "thin": thin,
            "leading_keywords": leading[:5],
            "bull_keywords": bull_kw, "bear_keywords": bear_kw,
            "bull_w": round(bull_w, 2), "bear_w": round(bear_w, 2),
            "authors": authors, "posts": posts, "newest_ts": newest_ts}

def stocktwits_chatter(posts_by_coin, now_ts=None):
    """Per-coin Stocktwits-only chatter verdict. Posts come from the
    per-symbol stream, so no coin-mention requirement (a post in the
    BTC.X stream is about BTC even without a cashtag in the body).
    Same weighting as keyword_scores: recency decay, engagement,
    reach, repeat-author dampening, spam cap, dedupe."""
    now_ts = now_ts or time.time()
    out = {}
    for coin, posts in posts_by_coin.items():
        seen, author_count = set(), {}
        authors, bull_a, bear_a = set(), set(), set()
        bull_w = bear_w = 0.0
        bull_terms, bear_terms = {}, {}
        newest_ts = None
        scanned = 0
        for p in posts or []:
            text = (p.get("text") or "").lower()
            if not text.strip():
                continue
            norm = re.sub(r"[^a-z0-9 ]", "", text)[:160]
            if norm in seen:
                continue
            seen.add(norm)
            author = p.get("author") or "anon"
            author_count[author] = author_count.get(author, 0) + 1
            n = author_count[author]
            if n > MAX_POSTS_PER_AUTHOR_COIN:
                continue
            age_min = post_age_min(p, now_ts)
            if age_min is None:
                continue
            scanned += 1
            ts = float(p.get("ts", now_ts))
            newest_ts = ts if newest_ts is None else max(newest_ts, ts)
            decay = 0.5 ** (age_min / HALF_LIFE_MIN)
            engagement = 1.0 + min(1.0, math.log10(
                1 + (p.get("likes") or 0) + (p.get("comments") or 0)) / 3.0)
            reach = 0.7 + min(0.6, math.log10(
                max(10, p.get("followers") or 100)) / 10.0)
            w = decay * engagement * reach / math.sqrt(n)
            bw, _br, bflip_w, _bfr, bterms = _bucket_hits(text, BULLISH)
            rw, _rr, rflip_w, _rfr, rterms = _bucket_hits(text, BEARISH)
            bull_raw, bear_raw = bw + rflip_w, rw + bflip_w
            if bull_raw or bear_raw:
                authors.add(author)
            if bull_raw > bear_raw:
                bull_a.add(author)
            elif bear_raw > bull_raw:
                bear_a.add(author)
            bull_w += w * bull_raw
            bear_w += w * bear_raw
            for t, c in bterms.items():
                tgt = bear_terms if t.startswith("not ") else bull_terms
                tgt[t] = tgt.get(t, 0) + c
            for t, c in rterms.items():
                tgt = bull_terms if t.startswith("not ") else bear_terms
                tgt[t] = tgt.get(t, 0) + c
        verdict = chatter_verdict(bull_w, bear_w, len(authors),
                                  bull_terms, bear_terms,
                                  posts=scanned, newest_ts=newest_ts)
        verdict["bull_authors"] = len(bull_a)
        verdict["bear_authors"] = len(bear_a)
        out[coin] = verdict
    return out

def chatter_summary(per_coin):
    """Overall verdict across coins from stocktwits_chatter() output."""
    bull_w = sum(v["bull_w"] for v in per_coin.values())
    bear_w = sum(v["bear_w"] for v in per_coin.values())
    authors = sum(v["authors"] for v in per_coin.values())
    posts = sum(v["posts"] for v in per_coin.values())
    bull_terms, bear_terms = {}, {}
    for v in per_coin.values():
        for k in v["bull_keywords"]:
            bull_terms[k["term"]] = bull_terms.get(k["term"], 0) + k["count"]
        for k in v["bear_keywords"]:
            bear_terms[k["term"]] = bear_terms.get(k["term"], 0) + k["count"]
    newest = max((v["newest_ts"] for v in per_coin.values()
                  if v["newest_ts"]), default=None)
    return chatter_verdict(bull_w, bear_w, authors, bull_terms,
                           bear_terms, posts=posts, newest_ts=newest)
