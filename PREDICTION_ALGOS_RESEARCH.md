# Most successful prediction algorithms/products — what FANGWIRE can model (2026-12-28)

*the maintainer: "investigate the most successful prediction algorithms, even if it's a
product for stocks [we] can alter [it] to work for our crypto. Look at how those
products work and we can model our process after that." Research sweep across
quant firms, stock-prediction products, crypto/prediction-market operators, and
academic short-horizon evidence. Evidence graded A (audited/live/peer-reviewed
OOS) to D (marketing). Live scoring unchanged; adaptations enter as shadow /
measurement only.*

## Brutal headline

**Nobody verifiably profits from directional prediction at minute 3 of a 15m
binary as a taker.** The proven money is: (1) being the maker with inventory
control, (2) arbitrage at sub-second speed, (3) late-window settlement
lock-in with queue position, (4) pricing volatility correctly, and
(5) disciplined abstention/sizing. Stock-prediction products mostly sell
scores with marketing-grade evidence; the honest exceptions (Zacks' live
record, Danelfin's audit page) show small, decaying edges. Quant firms win
on process — thousands of tiny uncorrelated bets, lockbox research
factories, execution, sizing that assumes the edge estimate is wrong — not
on a secret directional formula.

FANGWIRE's arithmetic: taker fee at 50¢ is 1.75¢, so breakeven is ~51.75%
true win rate *at that price* before spread. Directional hit rate without
price is meaningless; edge over entry price after fees, CLV, and Brier vs
the Kalshi mid are the metrics. Our core (51.7% decided, negative P&L) and
the literature agree: momentum-chasing at 15m is below bar; reversal/fade,
settlement σ pricing, and the AI-enhanced UP side are the live candidates.

## 1. Quant firms — process lessons (no secret formulas)

| Firm | What actually makes money | Evidence | Transfers to FANGWIRE | Doesn't transfer |
|---|---|---|---|---|
| Renaissance | Thousands of tiny short-horizon bets, one shared model, capacity caps (Medallion closed 1993, employee-only; ~66% gross/39% net 1988–2018 reported, 5%+44% fees) | B (Zuckerman reconstruction; nothing audited public; outside funds ordinary — same process, different capacity/horizon = no edge) | One feature store/model registry; reward = portfolio CLV after fees; cap size per coin/window (thin books = we are the capacity); never override SIT OUT on a hot streak | Diversification across thousands of instruments, tick-data decades, leverage |
| Two Sigma | Idea→feature→alpha→portfolio→execution pipeline, alt-data feature factory, ensembles | C scale claims; **A for governance failure**: SEC 2025, unauthorized changes to 14+ live models, ~$165m repaid + $90m penalties | Versioned features, point-in-time correctness, **model-change control**: hash/version every signal row, no silent weight tweaks mid-sample (invalidates the 200-window bar) | Alt-data scale; days–months horizons |
| Jane Street / Citadel Securities | Market making: spread capture, cross-asset hedging, inventory mean-reversion, pricing models, latency. JS ~$20.5bn trading revenue 2024, Citadel Sec ~$9.7bn (reported) | B (Bloomberg/lender disclosures) | **Most relevant lesson:** quote around HAR fair value instead of taking; skew by inventory across correlated coins; measure fill-conditional markout; maker-free fees make this structural | PFOF/internalization, colocation, ETF arb, balance sheet; on Kalshi we get picked off around jumps — quote width must price that |
| D.E. Shaw | Statistically robust inefficiencies, risk committee allocating across strategies, collaboration | C (firm description) | Allocate across coins/voices by realized CLV with shrinkage; correlation (9 coins ≈ 1–2 effective bets in stress) inside the signal | Multi-asset diversification, discretionary overlay |

Cross-firm: most resources go to data infrastructure, validation,
execution, risk — not a cleverer directional model. Solo-build substitute
for a risk committee: automate the kill decision (pre-registered bar,
lockbox, trial registry).

Sources: jamesfolk.me/writing/how-renaissance-technologies-makes-money ·
sec.gov/newsroom/press-releases/2025-15 · careers.twosigma.com ·
navnoorbawaresearch.com/p/market-making-in-derivatives-crushes ·
qa.deshaw.com/what-we-do/investment-management

## 2. Academic short-horizon evidence

- **Order-flow imbalance** (Cont-Kukanov-Stoikov 2014): Δmid ≈ β·OFI,
  R²≈65% *contemporaneous*, lagged prediction decays in seconds–minutes.
  Grade A description / B-C prediction. Transfer: timing/quote-skew
  feature from tick book; candle taker-flow is a degraded proxy.
  arxiv.org/abs/1011.6402
- **HAR volatility** (Corsi 2009): variance is forecastable, sign mostly
  isn't. Grade A. Transfer: settlement fair value Φ(d/σ√τ), σ validated
  by QLIKE/Brier by regime; model settlement averaging explicitly.
- **Reversal at minutes, momentum at months.** Intraday equity momentum
  (Gao et al. 2018) is mechanism-specific (close rebalancing) — no Kalshi
  analogue. Our fade (54.4% 730d) fits short-horizon liquidity premium,
  but must be re-graded net of Kalshi price: fading a move the market
  already faded earns nothing.
- **15m crypto sign reversal** (Kitron & Wengrowicz, arXiv 2608.21888):
  90% of 183 Binance pairs, AUC +0.011..0.031, gross ~1.3bp vs ~5bp spot
  costs — detectable, not capturable in spot; Kalshi taker fee at 50¢ is
  ~175bp of stake. Maker entry or veto only. Grade B (preprint, frozen
  holdout).
- **Cross-coin predictability**: lagged returns of other coins predict
  focal coin intraday (slow diffusion), peer-reviewed. Transfer: BTC/ETH
  lead-lag features for alts at minute 3, per-coin tested.
- **Options-implied** (Cremers-Weinbaum; Xing-Zhang-Zhao): weekly equity
  alpha, decayed, definition-sensitive. Transfer: Deribit IV/skew as
  vol input for BTC/ETH only, not direction.
- **Sentiment** (Tetlock; Garcia): daily index effects reversing in ~5
  days. At 15m crypto, social is contemporaneous/manipulated — regime/
  vol conditioner and event veto at most. CryptoBERT stays zero-weight
  until it beats the mid conditional on price (see §5 test: z=−0.58 so far).
- **ML asset pricing** (Gu-Kelly-Xiu 2020): best NN OOS R²=0.40% monthly,
  gross Sharpe 1.35 at 127%/mo turnover. Regularization + interactions;
  expect R²≈0. 9 correlated coins ≠ 6,200 stocks — effective n is small.
- **Backtest overfitting** (Bailey & López de Prado): deflated Sharpe,
  PBO, purged/embargoed CV. Log every variant tried as trial count N;
  split by day; lockbox = future paper only. Note: 55% at n=200 is only
  ~1.4 SE from 50% — bar should also be expressed in CLV ¢/trade.
- **Kelly under estimation error**: half-Kelly ≈75% growth at half vol;
  overbetting is catastrophic, underbetting cheap. Size on lower
  confidence bound of edge, 0.1–0.25 Kelly, cluster cap across coins.
- **Prediction-market calibration**: well calibrated >10¢ near resolution;
  favorite–longshot bias concentrated <20¢ (Kalshi <20¢ ask-side −53.7%
  in one 64,507-contract study); slope ≈0.99 within 1h (no extremizing
  at 15m). Prior = market price is strong; beat it conditional on bucket.

## 3. Stock prediction products — mostly marketing, useful machinery

| Product | How it works | Evidence | Steal this | Don't copy |
|---|---|---|---|---|
| Zacks Rank | 1–5 rank from earnings-estimate revision magnitude/agreement/trend/surprise, daily since 1988 | **B+ strongest here**: live-published lists, accountant-reviewed hypothetical +23.7%/yr vs S&P +11.5%, no costs, trailed S&P 4 of last 8 years | Revision velocity as signal (crypto analogue: cross-venue mid revision speed leading Kalshi); publish losing years; one stable rule > 10k features | Earnings data; monthly rebalance economics |
| Danelfin AI Score | 1–10 prob. of beating S&P over 3mo; 10k+ features, hundreds of trees, sub-scores | C+ transparency, weak results: public audit (not external), Strong Buy +6.6%/yr pre-cost **not significant**, live-only period −7.1%/yr; sell side significant | **The audit page**: bucket×horizon alpha, live-vs-backtest split, significance labels; sub-score explainability | 3mo cross-section; score≠calibrated probability |
| TipRanks Smart Score | 1–10 from 8 factors; ranks 96k experts by success/significance | Expert history B; Smart Score backtest C−; 5★ analysts 57.6% target hits vs 52.5% avg | **Weight voices by measured accuracy with shrinkage**, grade vs market price not win rate; star leaderboard UI | "Rose = correct" grading; 12mo horizons |
| Trade Ideas Holly | Nightly backtest tournament of intraday strategies, promotes winners; entry/stop/target | D+ winners-only results page; ~62% simulated win rate excl. costs | **Nightly strategy tournament** — with purged walk-forward + multiple-testing control Holly lacks; concrete max-entry-price framing | Stops/targets (binary settles); selecting yesterday's luck |
| Kavout Kai Score | 1–9 rank, 200+ factors, ensemble DL/RL; intraday variant 30m | D vendor backtests, no live record | Many weak factors → one glanceable rank; NL screener | Rank with no probability/price calibration |
| Tickeron | Pattern/trend engines, "Odds of Success" from similar setups, AI robots | D self-reported 68–87% win rates, inflated success definition | **Analogue base-rate UX**: "38/41 similar setups" → conditional frequency by vol×time×distance bucket beside model P | Pattern-shape forecasting; non-settlement success definitions |
| TrendSpider | TA workstation, scanner, no-code backtester, alerts, bots | E tool; patterns C− after costs/snooping | Research surface: rule builder→backtest with costs→alert; multi-timeframe overlay | Zero-slippage defaults; trendlines as 15m inputs |
| AltIndex | 0–100 score from 25+ alt-data signals vs baseline | D+ ~70% win rate self-reported, full pick list published | **Signal-vs-baseline anomaly alerts** (our unusual-buzz, done rigorously); API/MCP pattern | Daily/monthly alt-data for 15m |
| Quiver | Congress/insider/13F disclosure data + strategy backtesters | Data B; copy-Congress alpha D (event studies: alpha ≈0 post-disclosure) | Disclosure-lag honesty = point-in-time discipline; per-actor leaderboards | Lagged-info copying (whale-copy analogue needs same test) |
| Unusual Whales | Options flow tape, sweeps/blocks, GEX, dark pool | Data B; mechanism B− (Pan-Poteshman: opening leveraged flow predicts ~40bp next day); GEX predicts vol magnitude not direction | **Flow tape UI**: perp taker imbalance/liquidations/OI breaks vs baseline, feeding vol/SIT-OUT gating first | Treating every print as informed; direction from positioning |
| Stock Rover | Screener/factor percentiles, Monte Carlo, warnings | E no alpha claim | Percentile framing, weighted-rank builder, warnings system | Fundamentals/fair value |

AI forecasters: **Kronos** (K-line-pretrained transformer, open weights) is
the only finance-native one — author benchmarks strong, no live trading
record; highest-priority shadow voice: sampled paths → P(settle ≥ strike)
graded vs HAR pricing. **Chronos-2** (covariate-aware) and **Moirai**
(any-variate) as vol/path shadow voices; **TimesFM** robust-but-generic.
Generic TSFMs: zero-shot direction ≈ coin flip, negative R² on returns in
large evaluations. Use TSFMs to price the settlement distribution, never
direction, until ≥200 decided windows promote them.
Sources: zacks.com/zrank · audit.danelfin.com/faq.html · tipranks.com ·
arxiv.org/abs/2508.02739 (Kronos) · arxiv.org/html/2510.15821 (Chronos-2)

## 4. Crypto / prediction-market operators — where money verifiably is

- **Polymarket census** (Akey et al., 588M trades): top 1% captured 76.5%
  of profits, ~69% lost; maker-volume share strongest predictor of
  finishing ahead. Grade A/B. Ordinary maker fills held to resolution
  still lost −2.94%/$ (EdgeOrMyth, 82,647 fills) — quoting must be
  conditioned on fair value/vol/time/inventory. Grade B.
- **Late-window lock-in is the best verifiable short-horizon result**
  (pmclone, BTC 5m): only persistent profitable strategy = resting bids
  ≥0.99 in last ~30s, +0.84%/$ across 11,021 markets; takers at 0.99 had
  no edge. Kalshi caveat: 60s-average settlement, winning side often has
  no offer, 99¢ queue huge — edge is queue position. Grade B+.
  Transfer: separate shadow lock-in logger at T-60/30/10, never mixed
  into minute-3 directional score.
- **Both-sides accumulation mostly myth**: wallet forensics show average
  pair cost $1.02–1.11, pairs lose; profits came from favorite-buying +
  Polymarket rebates (which Kalshi 15m doesn't pay). Grade B.
- **Arbitrage**: $39.6M extracted Apr24–Apr25 (IMDEA, AFT 2025), 73%
  captured by sub-100ms bots; spot-lag edge exists at T-30s, noise at
  T-180s, tiny capacity. Not winnable from a phone-signal app; shadow-log
  cross-venue basis + T-60/30 spot-lag only.
- **Favorite buying taker loses**: KXBTC15M buy favorite 3min before end
  won 86.7%, lost 1.1¢/contract after fees, every bucket ≤0. Grade B.
  Longshot veto (<10–15¢ taker) + ~1¢ recalibration nudge as prior only.
- **Wintermute/GSR**: delta-neutral MM, inventory caps, kill switches,
  risk committees; audited corporate financials (GSR) but no desk alpha
  disclosure. Transfer process: separate quoting vs directional books,
  feed-staleness kill switch, weekly strategy review with kill criteria.
- **Retail bots** (3Commas/Cryptohopper/Bitsgap/Mudrex): automation real,
  alpha evidence D; >80% of users fail to beat DCA after fees (secondary
  citations, direction matches census). DCA/grid/martingale logic is
  actively dangerous in expiring binaries.
- **FreqAI**: transferable engineering — purged walk-forward retraining,
  feature/label discipline, **meta-label do-not-trade classifier**
  (SIT OUT as learned regime gate), label = net-of-fee CLV not direction.
  Live evidence mixed/negative (−61.6% in one independent test).
- **Stoic**: market-neutral cross-sectional construction, alpha-decay
  monitoring; fact-sheet metrics mix backtest+live, unaudited. Transfer:
  9-coin relative mispricing rank + correlation-capped sizing.

## 5. Implemented from this sweep: beat-the-mid null test

Highest-value process improvement, shipped 2026-12-28 (`beat_the_mid.py`,
hooked into `signal_engine.py --score`, synthetic tests in
`test_beat_the_mid.py`): for each voice, fit
`logit(P(up)) = a + b·logit(Kalshi mid) + c·voice_correction` on graded
paper windows, cluster-robust SE by window close (9 correlated coins ≠
9 independent bets), Bonferroni bar across voices (trial counting).
c>0 beyond the bar = incremental information beyond the crowd price —
the acceptance test every voice must pass alongside ≥200 decided ≥55%
after fees.

First read (665 rows / 85 windows, Bonferroni z bar 2.73): **no voice
clears it yet.** settlement_har z=+1.71 (closest; σ pricing is our most
A-grade predictability), allaboutai z=+1.32, ai_enhanced z=+1.24,
trade_model z=+1.00, lgbm_blend z=+1.03, core z=−0.09, ai_sentiment
z=−0.58, meanrev_fade z=+0.02. Corrections are positive-signed but
85 windows is far too few clustered — exactly why the bar exists.
Re-read at 200 windows; voices that can't beat the mid are decoration.

## 6. Ranked adaptation plan for FANGWIRE process

**Data pipeline**
1. Point-in-time feature store + version hash on every paper-log row
   (Two Sigma governance); immutable schema, changes = new version.
2. Tick book capture for BTC/ETH spot+perp (OFI/microprice) if a free
   websocket route holds up; candle taker-flow stays degraded proxy.
3. Flow tape logging: perp taker imbalance, liquidations, OI/funding
   breaks vs per-coin/hour baseline (Unusual Whales pattern) → vol/
   SIT-OUT gating first.

**Validation / lockbox**
4. Beat-the-mid test (done) + trial registry: every variant/threshold
   ever tried logged as N; deflated significance; split by day,
   embargo adjacent windows.
5. Danelfin-style audit readout: calibration buckets, Brier/log-loss vs
   mid, CLV by price bucket × side × coin, live-paper only, n +
   significance labeled. (Test whether AI-enhanced UP edge is
   favorite/longshot recalibration rather than direction.)
6. Holly-style nightly tournament done honestly: rank voices on trailing
   paper windows, purged splits, promote only on pre-registered criteria.
7. TipRanks-style voice weighting: weight by past Brier/CLV with
   shrinkage toward equal; fixed re-weight schedule.

**Signals (shadow, ranked by evidence × implementability)**
8. Maker-entry twin: every call also graded as resting bid ask−1¢/−2¢,
   fill on trade-through, markout/CLV. (Maker-taker gap is A/B evidence.)
9. Late lock-in logger T-60/30/10: settlement-average fixed %, distance
   bp, 98/99¢ queue, hypothetical maker fill. Separate book.
10. Kronos shadow voice: sampled-path P(YES)+vol vs HAR settlement.
11. Cross-coin lead-lag + cross-venue revision velocity (Zacks analogue).
12. Meta-label SIT OUT classifier (FreqAI): predict net-of-fee CLV>0,
    not direction; purged walk-forward.
13. Pair-cost accumulator + inventory-skew quoter shadows (expect
    unmatched-leg variance; label directional, not arb).
14. Analogue base-rate display (Tickeron): conditional frequency by
    vol × minutes-left × distance-in-σ beside model P.

**Execution / entry**
15. Maker-first entry design with adverse-selection accounting
    (realized spread = captured − mid move 1s/5s/60s post-fill);
    pull/widen quotes minutes 12–15 except lock-in mode.
16. Max acceptable entry price per call (Holly framing); alert only on
    edge-after-fees crossing, frequency-capped, every alert graded.

**Risk / sizing**
17. Cluster Kelly: size on LCB of edge, 0.1–0.25 Kelly, aggregate
    same-direction cap across 9 coins, drawdown stop, SIT OUT default.
18. Longshot veto: no taker <10–15¢; recalibration nudge by bucket only.

**Monitoring**
19. Alpha-decay dashboard per voice (rolling Brier skill vs mid, CLV);
    automatic de-weight/kill on pre-registered decay rule (Stoic/RenTech).
20. Weekly strategy review with kill criteria (GSR template); feed-
    staleness kill switch (Wintermute template).

## Bottom line for the maintainer

The successful products/firms don't have a better crystal ball for 15m
direction — they have better **pricing, execution, validation, and
abstention**. FANGWIRE already out-rigors most retail products (paper log,
CLV, shadow discipline, reliability cap). The model to copy is:
Jane Street/Wintermute execution + RenTech capacity/abstention + Two Sigma
pipeline governance + Danelfin/TipRanks evaluation machinery + Zacks
simplicity — while every borrowed signal stays zero-weight until our own
decided windows, graded against the market price itself, promote it.
