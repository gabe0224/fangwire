# FANGWIRE forum/community post drafts — DO NOT auto-post; maintainer posts manually

Rules-aware notes: disclose it's your project everywhere; no profit
promises; lead with the honest accuracy record (it's the differentiator);
one community at a time, reply to comments, don't cross-post same day.

---

## Product Hunt
**Tagline:** Crypto 15-minute UP/DOWN calls, graded in public — losses included
**First comment:** I built FANGWIRE to answer one question: will this
15-minute crypto window resolve up or down? It combines TA, prediction
markets (Kalshi/Polymarket/Limitless), social sentiment, and settlement
mechanics for 9 coins — then grades every call publicly. Core model is
~50% so far and we say so in the app; selective voices (trade model,
sign-agree) run 63-70% on small samples; locked calls 24/27. Nothing
gets promoted without 200+ paper-forward windows beating the market's
own price. No accounts, no orders, free PWA. Feedback on the accuracy
monitor especially welcome.

## Indie Hackers
**Title:** I built a crypto signal app that publishes its own losing record
**Body:** FANGWIRE (link) makes 15-minute UP/DOWN calls on 9 coins and
grades itself in public — calibration, Brier score, day-by-day Past
Score. The honest numbers: core ~50.3% (126 windows), which is why most
voices stay in shadow until they prove 200+ windows. Built solo with AI
pair-programming on Cloudflare free tier ($0/mo). Lessons: deleting
fee/edge filters doubled surfaced accuracy; a signed-vs-absolute disagreement bug hid market-ahead warnings. AMA on the
quant rigor (purged walk-forward, beat-the-mid null test).

## r/algotrading (check current self-promo rules first; many subs require
participation/karma and ban signal-selling — this is free + educational,
still disclose)
**Title:** 15m binary direction: momentum 49.1% OOS, exhaustion fade
54.4% over 730d — full methodology + public paper-forward log
**Body:** Sharing methodology/results, not selling signals. Purged
walk-forward, cluster bootstrap, multiple-testing correction; fade and
trade-model survive, momentum/breakout don't. Live app grades every call
against official Kalshi results; beat-the-mid test so far: no voice
clears Bonferroni. Code/report links in comments if mods allow.

## Hacker News — Show HN
**Title:** Show HN: FANGWIRE – 15-min crypto UP/DOWN calls with a public accuracy record
**Body:** Read-only PWA, Cloudflare free tier. Deterministic quant layer
(regime classifier, 4 shadow strategies, calibration, locked-call
registry graded on official settlement) + LLM only for interpretation,
with a caption verifier so it can't invent numbers. We publish the bad
numbers: core 50.3%. Ask me anything about the grading pipeline.
