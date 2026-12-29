#!/usr/bin/env python3
"""
Generate a realistic SAMPLE social_feed.json for testing the keyword
module. This is fabricated test data, clearly labeled — NOT real posts,
NOT from the maintainer's accounts. Timestamps are generated relative to now so
recency decay behaves like a real scan. Real scans follow SCAN_PLAYBOOK.md
and overwrite social_feed.json with actual search results.
"""
import json, os, time

NOW = int(time.time())
def mins_ago(m): return NOW - m * 60

POSTS = [
    # SOL: bearish convergence (many independent authors, dump/breakdown)
    {"author": "threads_trader1", "platform": "threads", "ts": mins_ago(6),
     "text": "$SOL breaking down again, this dump is not done. Lower lows every hour.",
     "likes": 42, "comments": 11, "followers": 3200},
    {"author": "ig_chartguy", "platform": "instagram", "ts": mins_ago(11),
     "text": "Solana breakdown confirmed under support. Bearish until proven otherwise, liquidation cascade risk.",
     "likes": 318, "comments": 47, "followers": 48000},
    {"author": "fb_cryptogroup_mike", "platform": "facebook", "ts": mins_ago(14),
     "text": "Sold my SOL, this bleed is brutal. Capitulation feels close but I'm not catching a falling knife.",
     "likes": 18, "comments": 63, "followers": 900},
    {"author": "forum_user_88", "platform": "forum", "ts": mins_ago(19),
     "text": "SOL shorting into every bounce, funding still positive. Whale alert: big SOL transfer to exchange.",
     "likes": 7, "comments": 22, "followers": 400},
    {"author": "threads_trader1", "platform": "threads", "ts": mins_ago(22),
     "text": "$SOL dump continues, rekt longs everywhere.",
     "likes": 15, "comments": 3, "followers": 3200},
    {"author": "spam_bot_1", "platform": "threads", "ts": mins_ago(5),
     "text": "$SOL moon pump buy buy buy breakout ath lfg",
     "likes": 0, "comments": 0, "followers": 12},
    {"author": "spam_bot_1", "platform": "threads", "ts": mins_ago(4),
     "text": "$SOL moon pump buy buy buy breakout ath lfg",
     "likes": 0, "comments": 0, "followers": 12},
    # BTC: mixed, slight bullish, one negation case
    {"author": "ig_btc_daily", "platform": "instagram", "ts": mins_ago(9),
     "text": "Bitcoin accumulation zone holding, ETF inflow numbers strong. Buy the dip crowd is back.",
     "likes": 1204, "comments": 188, "followers": 210000},
    {"author": "threads_macro", "platform": "threads", "ts": mins_ago(16),
     "text": "Not bullish on BTC here honestly. No breakout, just chop under resistance. Waiting.",
     "likes": 96, "comments": 41, "followers": 15000},
    {"author": "fb_btc_group_ana", "platform": "facebook", "ts": mins_ago(25),
     "text": "BTC support holding for the third time. If this bounces, short squeeze could be violent.",
     "likes": 54, "comments": 29, "followers": 2100},
    {"author": "forum_user_12", "platform": "forum", "ts": mins_ago(31),
     "text": "Bitcoin volatile into the weekend, whale alert on the tape, big move either way.",
     "likes": 3, "comments": 17, "followers": 250},
    # ETH: quiet bullish
    {"author": "threads_eth", "platform": "threads", "ts": mins_ago(13),
     "text": "$ETH accumulation under 1600, upgrade narrative building. Quietly bullish.",
     "likes": 61, "comments": 8, "followers": 6800},
    {"author": "ig_defi_watch", "platform": "instagram", "ts": mins_ago(28),
     "text": "Ethereum holding up best of the majors. Higher highs on the hourly, rally could extend.",
     "likes": 442, "comments": 35, "followers": 97000},
    # HYPE: bullish chatter
    {"author": "threads_perps", "platform": "threads", "ts": mins_ago(7),
     "text": "$HYPE breakout watch, Hyperliquid volume spike, this thing wants to rip.",
     "likes": 88, "comments": 19, "followers": 9400},
    {"author": "forum_user_55", "platform": "forum", "ts": mins_ago(18),
     "text": "HYPE token unlock coming but buyers keep absorbing. Bullish divergence on the chart.",
     "likes": 11, "comments": 26, "followers": 600},
    # XRP: bearish-leaning
    {"author": "fb_xrp_army_dan", "platform": "facebook", "ts": mins_ago(21),
     "text": "XRP bleeding again, SEC lawsuit headlines won't quit. Bagholding hurts.",
     "likes": 27, "comments": 84, "followers": 1300},
    {"author": "threads_alts", "platform": "threads", "ts": mins_ago(33),
     "text": "Ripple breakdown below 0.80 would trigger more liquidation. Bearish structure.",
     "likes": 39, "comments": 12, "followers": 5200},
    # NEAR: sparse, arousal only (ambiguous-word test: bare 'near' w/o context must NOT count)
    {"author": "ig_ai_coins", "platform": "instagram", "ts": mins_ago(15),
     "text": "$NEAR partnership announcement, AI narrative heating up, volatile day for NEAR protocol.",
     "likes": 203, "comments": 21, "followers": 54000},
    {"author": "random_lifestyle", "platform": "instagram", "ts": mins_ago(10),
     "text": "Sunset near the lake tonight was unreal, best hike in months.",
     "likes": 512, "comments": 44, "followers": 88000},
    # ZEC: bullish privacy chatter
    {"author": "forum_privacy", "platform": "forum", "ts": mins_ago(12),
     "text": "Zcash accumulation is real, $ZEC breakout above 800 and shorts are trapped. Squeeze setup.",
     "likes": 19, "comments": 31, "followers": 800},
    {"author": "threads_zec", "platform": "threads", "ts": mins_ago(26),
     "text": "$ZEC quietly making higher highs while everything else dumps. Privacy bid is back.",
     "likes": 47, "comments": 9, "followers": 4100},
    # BNB: almost nothing (tests low-mention handling)
    {"author": "fb_bnb_holder", "platform": "facebook", "ts": mins_ago(40),
     "text": "BNB just sits there. Green today at least.",
     "likes": 6, "comments": 2, "followers": 700},
]

if __name__ == "__main__":
    out = {"sample": True,
           "note": "SAMPLE fabricated posts for testing only — not real, not from the maintainer's accounts.",
           "generated_at": NOW, "posts": POSTS}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "sample_social_feed.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(f"Wrote {len(POSTS)} SAMPLE posts to {path}")
