#!/usr/bin/env python3
"""AI second voice: CryptoBERT social-sentiment shadow scorer.

the maintainer 2026-12-27: "I want the ai to compliment [complement] our
algo" — AI complements, never replaces. This module is an
independent voice alongside the existing composite / keyword social /
fade / trade-model: agreement is a confidence display, disagreement
is a caution flag. Shadow only: zero weight in score, reliability,
edge, or shadow consensus until paper-forward head-to-head proof
(>=200 decided windows, >=55% after fees — same bar as everything).

Model: ElKulako/cryptobert (MIT) — BERTweet-base post-trained on
3.2M crypto social posts, head fine-tuned on 2M labeled StockTwits
posts (Bearish/Neutral/Bullish); peer-reviewed, macro-F1 ~58.8% on
StockTwits stance labels (expressed stance, NOT returns). Served
locally as ONNX dynamic-INT8 (~120MB, ~234MB RSS, ~10ms/post CPU)
via the Circlewet/cryptobert-onnx export, quantized by ai_setup.py.
No paid APIs, no keys, runs inside the normal scan command:
    .venv/bin/python signal_engine.py        # AI on (default)
    python3 signal_engine.py --no-ai         # keywords only
Graceful fallback: any failure (no venv deps, no model file, OOM)
-> per-coin None with a note; the scan never crashes and the
keyword system carries on untouched.

Aggregation mirrors keywords.py weighting (dedupe, 45-min half-life,
engagement, reach, 1/sqrt(author repeats), cap 5/author/coin) so
AI vs keyword is an apples-to-apples head-to-head. One deliberate
difference: Stocktwits stream-coin assignment counts (post["coin"]),
where keyword_scores re-derives coin from text only — logged via
n_stream_only so the comparison stays honest.
"""
import hashlib, json, math, os, re, time

import keywords as kw

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(HERE, "models", "cryptobert")
MODEL_PATH = os.path.join(MODEL_DIR, "model_int8.onnx")
TOKENIZER_PATH = os.path.join(MODEL_DIR, "tokenizer.json")
CACHE_PATH = os.path.join(HERE, "ai_score_cache.json")
MODEL_NAME = "cryptobert-int8"
MODEL_VERSION = "ElKulako/cryptobert@9e37c91 onnx-int8"
LABELS = ("bearish", "neutral", "bullish")  # config.json id2label 0/1/2

_session = None
_tokenizer = None
_load_error = None


def _load():
    """Lazy-load ONNX session + tokenizer once per process."""
    global _session, _tokenizer, _load_error
    if _session is not None:
        return True
    if _load_error is not None:
        return False
    try:
        if not (os.path.exists(MODEL_PATH) and os.path.exists(TOKENIZER_PATH)):
            raise FileNotFoundError(
                "model files missing — run: .venv/bin/python ai_setup.py")
        import onnxruntime as ort
        from tokenizers import Tokenizer
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        _session = ort.InferenceSession(
            MODEL_PATH, sess_options=opts,
            providers=["CPUExecutionProvider"])
        _tokenizer = Tokenizer.from_file(TOKENIZER_PATH)
        _tokenizer.enable_truncation(128)
        _tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        return True
    except Exception as e:  # never crash a scan over the AI voice
        _load_error = f"{type(e).__name__}: {e}"
        return False


def available():
    return _load()


def _cache_load():
    try:
        with open(CACHE_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def _cache_save(cache):
    # Keep cache bounded: newest ~4000 entries by insertion order.
    if len(cache) > 4000:
        cache = dict(list(cache.items())[-4000:])
    try:
        with open(CACHE_PATH, "w") as f:
            json.dump(cache, f)
    except Exception:
        pass


def score_texts(texts):
    """Batch-score texts -> list of [p_bear, p_neu, p_bull] or None.

    Per-text cache by hash+model version: Stocktwits' 5-min cache
    means scans repeat posts; don't re-infer. Returns None (whole
    batch) if the model is unavailable — caller falls back."""
    if not texts:
        return []
    if not _load():
        return None
    cache = _cache_load()
    keys = [hashlib.sha256((MODEL_VERSION + "|" + t).encode()).hexdigest()[:24]
            for t in texts]
    out = [cache.get(k) for k in keys]
    todo = [i for i, v in enumerate(out) if v is None]
    if todo:
        try:
            import numpy as np
            for s in range(0, len(todo), 32):
                idx = todo[s:s + 32]
                encs = _tokenizer.encode_batch([texts[i][:1000] for i in idx])
                ids = np.array([e.ids for e in encs], dtype=np.int64)
                mask = np.array([e.attention_mask for e in encs],
                                dtype=np.int64)
                logits = _session.run(
                    None, {"input_ids": ids, "attention_mask": mask})[0]
                p = np.exp(logits - logits.max(1, keepdims=True))
                p = p / p.sum(1, keepdims=True)
                for j, i in enumerate(idx):
                    out[i] = [round(float(x), 4) for x in p[j]]
                    cache[keys[i]] = out[i]
            _cache_save(cache)
        except Exception as e:
            global _load_error
            _load_error = f"{type(e).__name__}: {e}"
            return None
    return out


def ai_scores(posts, now_ts=None):
    """Per-coin AI sentiment aggregate, mirroring keyword weighting.

    Returns {coin: {score, p_up, word, n_posts, n_authors,
    n_stream_only, mean_conf, bull_w, bear_w, neu_w}} for coins with
    >=1 scored post; {} if model unavailable (check status())."""
    now_ts = now_ts or time.time()
    # Dedupe like keywords.py (normalized text), keep first copy.
    seen, uniq = set(), []
    for p in posts:
        text = (p.get("text") or "").strip()
        if not text:
            continue
        norm = re.sub(r"[^a-z0-9 ]", "", text.lower())[:160]
        if norm in seen:
            continue
        seen.add(norm)
        uniq.append(p)
    probs = score_texts([(p.get("text") or "")[:1000] for p in uniq])
    if probs is None:
        return {}
    per = {c: {"w": 0.0, "bull": 0.0, "bear": 0.0, "neu": 0.0,
               "authors": set(), "n": 0, "n_stream_only": 0, "conf": 0.0}
           for c in kw.COINS}
    author_coin_count = {}
    for p, pr in zip(uniq, probs):
        text = (p.get("text") or "").lower()
        coins = kw.coins_mentioned(text)
        stream_coin = p.get("coin")
        stream_only = []
        if stream_coin in per and stream_coin not in coins:
            coins = coins + [stream_coin]
            stream_only = [stream_coin]
        if not coins:
            continue
        author = p.get("author") or "anon"
        age_min = kw.post_age_min(p, now_ts)
        if age_min is None:
            continue
        decay = 0.5 ** (age_min / kw.HALF_LIFE_MIN)
        engagement = 1.0 + min(1.0, math.log10(
            1 + (p.get("likes") or 0) + (p.get("comments") or 0)) / 3.0)
        reach = 0.7 + min(0.6, math.log10(
            max(10, p.get("followers") or 100)) / 10.0)
        for coin in coins:
            key = (author, coin)
            author_coin_count[key] = author_coin_count.get(key, 0) + 1
            n = author_coin_count[key]
            if n > kw.MAX_POSTS_PER_AUTHOR_COIN:
                continue
            w = decay * engagement * reach / math.sqrt(n)
            d = per[coin]
            d["w"] += w
            d["bear"] += w * pr[0]; d["neu"] += w * pr[1]
            d["bull"] += w * pr[2]
            d["conf"] += w * max(pr)
            d["authors"].add(author); d["n"] += 1
            if coin in stream_only:
                d["n_stream_only"] += 1
    out = {}
    for coin, d in per.items():
        if d["n"] == 0 or d["w"] <= 0:
            continue
        p_bull, p_bear, p_neu = (d["bull"] / d["w"], d["bear"] / d["w"],
                                 d["neu"] / d["w"])
        raw_dir = p_bull - p_bear                      # [-1, +1]
        strength = min(1.0, math.log1p(len(d["authors"]))
                       / math.log1p(kw.FULL_STRENGTH_AUTHORS))
        confidence = min(1.0, d["w"] / 3.0)           # thin -> shrink
        score = max(-1.0, min(1.0, raw_dir * (0.35 + 0.65 * strength)
                              * confidence))
        # P(up) for Brier grading: stance prob shrunk toward 50% by
        # the same thin-evidence confidence. Stance != returns; the
        # grader decides if it carries any 15m information.
        p_up_raw = p_bull + 0.5 * p_neu
        p_up = 0.5 + (p_up_raw - 0.5) * confidence
        thin = len(d["authors"]) < 3
        # Word follows the shrunk score (what's displayed/logged),
        # not raw stance, so UP/DOWN never contradicts the number.
        word = ("FLAT" if thin or abs(score) <= 0.05
                else "UP" if score > 0 else "DOWN")
        out[coin] = {
            "score": round(score, 3), "p_up": round(p_up, 4),
            "word": word, "thin": thin,
            "n_posts": d["n"], "n_authors": len(d["authors"]),
            "n_stream_only": d["n_stream_only"],
            "mean_conf": round(d["conf"] / d["w"], 3),
            "p_bull": round(p_bull, 3), "p_bear": round(p_bear, 3),
            "p_neu": round(p_neu, 3),
            "model": MODEL_NAME,
        }
    return out


def status():
    """Human-readable availability for scan output / app note."""
    if _load():
        return f"{MODEL_NAME} ready ({MODEL_VERSION})"
    return f"AI voice unavailable ({_load_error}) — keyword system only"


def ai_signal(coin, ai, keyword_score, call):
    """Shadow-signal dict (shadow._sig shape) with complement framing:
    agreement = confidence display, disagreement = caution flag.
    Built here to avoid a circular import; signal_engine appends it
    to shadow signals. NOT in consensus, NOT in live score."""
    import shadow as _shadow
    if not ai:
        return _shadow._sig(
            "ai_sentiment", None,
            f"AI second voice: no scored posts for {coin} "
            f"({status()}) — shadow only, algo unchanged")
    agree_kw = None
    if keyword_score is not None and abs(keyword_score) > 0.05 \
            and abs(ai["score"]) > 0.05:
        agree_kw = (ai["score"] > 0) == (keyword_score > 0)
    agree_call = None
    if call in ("BUY UP", "BUY DOWN") and abs(ai["score"]) > 0.05:
        agree_call = (ai["score"] > 0) == (call == "BUY UP")
    if agree_call is True:
        verdict = "AGREES with the call — confidence +"
    elif agree_call is False:
        verdict = "DISAGREES with the call — caution flag"
    elif agree_kw is True:
        verdict = "agrees with keyword crowd read"
    elif agree_kw is False:
        verdict = "DISAGREES with keyword crowd read — caution flag"
    else:
        verdict = "no clear agreement either way"
    note = (f"AI second voice (CryptoBERT): {ai['word']} "
            f"{ai['score']:+.2f}, P(up) {ai['p_up']*100:.0f}% from "
            f"{ai['n_posts']} posts/{ai['n_authors']} authors; {verdict}. "
            f"Complement only — zero score weight until paper proof.")
    extra = {"p_up": ai["p_up"], "word": ai["word"],
             "n_posts": ai["n_posts"], "n_authors": ai["n_authors"],
             "n_stream_only": ai["n_stream_only"],
             "mean_conf": ai["mean_conf"], "model": ai["model"],
             "agree_keyword": agree_kw, "agree_call": agree_call}
    return _shadow._sig("ai_sentiment", ai["score"], note, extra)


if __name__ == "__main__":
    print(status())
    demo = ["$BTC to the moon, breakout confirmed, longs printing",
            "$ETH dumping hard, capitulation, get out now",
            "just watching $SOL here, no position",
            "sure, BTC to the moon, another rug"]
    for t, p in zip(demo, score_texts(demo) or []):
        print(f"bear {p[0]:.3f} neu {p[1]:.3f} bull {p[2]:.3f}  {t}")
