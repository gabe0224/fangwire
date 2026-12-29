# FANGWIRE Premium UI Redesign — 2026-12-29

the maintainer's desktop institutional-terminal mockup (top nav, market summary
strip, big chart center, AI panel right, THE CALL / Top Assets / Recent
Alerts bottom; deep navy/graphite, cyan/blue/purple neon restrained,
tabular numbers) adapted mobile-first, bottom nav retained. Plus the
follow-up directive: **calls integrated ON the charts** — desktop chart
centerpiece with call markers/annotations/levels + side panel; mobile
chart with key markers + compact chip, full cards stay in flow.

Live: https://fangwire.batchandbuild.workers.dev/ — build
**2026-12-29 04:18 CT** (first premium deploy 04:17 CT, chip/scroll
polish redeploy 04:18 CT). Source: `app/index.html` only;
`worker.template.js` / `deploy.py` untouched.

## How it was done (feature preservation by construction)

1. **Mechanical neon remap** (color tokens only, counted replacements):
   acid `#c8ff00` → cyan `#22d3ee` (19 + 109 rgba), acid gradient stops →
   cyan family, violet `#b26bff` → soft purple `#a78bfa` (15 + 17 rgba),
   on-acid text `#0d1400` → `#04222b`. This recolors CSS, chart series
   (EMA9), legends, quant section and ChartScanAI in one pass.
2. **Premium design-system layer**: one appended
   `<style id="fw-premium-20261229">` (~480 lines) after the existing
   stylesheet. No existing rule deleted; the layer re-tokens and
   restyles every component family. Removing that one block + the strip
   + call-overlay script reverts the redesign.
3. **Market summary strip** (mockup row under the top nav): BTC / ETH /
   Market momentum / Live feed cells. A read-only mirror script reads
   the same `livePrices` / `lastSignals` / header gauge the app already
   shows — no new data source, no scoring input, `—` until loaded.
4. **Calls on chart** module (appended script, display only):
   - Strike price line (solid cyan, labeled; desktop label spells out
     "finish above = UP wins") — the strike is the prediction
     invalidation, since crossing it flips the window.
   - Call marker on the last candle: ▲ BUY UP / ▼ BUY DOWN / ○ SIT OUT,
     `LOCKED` prefix when `fwLockState` is LOCKED; desktop text adds
     model % and reliability. **Merged with Chart Intelligence
     formation/structure markers** (drawn after CI in the
     `uxApplyInd` chain) instead of replacing them.
   - Target = nearest S/R level in the call direction, invalidation
     zone = opposite level; drawn as dotted lines only when the S/R
     toggle is off, so levels never duplicate the existing S/R lines.
     CI pattern trigger/invalidation/target lines unchanged.
   - HTML call chip on main / focus / fullscreen charts: mobile =
     compact overlay (coin, call, LOCKED/LEANING, model %, edge pts,
     bp vs strike, close countdown), pointer-events none so chart
     touch is unblocked; desktop ≥1024px = 284px side panel with
     model probability, edge, reliability, strike, distance, target,
     invalidation, window close. Same signal object as the cards.
   - New **Call** indicator toggle beside EMA / VWAP / S/R / Patterns
     on all three chart toolbars (default on, persisted via the
     existing `uxInd` store), with an ⓘ explainer (`IND_INFO.call`).
5. **No emojis**: pictographic scan clean (▲▼★○✕ are geometric
   symbols, kept); the one `⏸` pause glyph became `▮▮`.

## Design system

- Tokens: bg `#050914` deep navy, panels graphite-navy gradient
  `#0d1528→#050914`, line `#1e2a47`, text `#eef2fb`, muted `#8b98b8`,
  cyan `#22d3ee`, blue `#3b82f6`, purple `#a78bfa`, up `#2ee6a8`,
  down `#fb5e7e`, gold `#fbbf24` (mispriced only, restrained).
- Type: system stack, upright (italics removed from headings/numbers/
  wordmark), tabular numbers globally, section labels 13px/0.26em
  tracking with cyan-blue tick, consistent radii 18/14/10.
- Hierarchy: sticky top nav (brand, BTC, live dot, refresh) → momentum
  gauge as summary instrument → segmented Prediction/Perp control →
  market summary strip → THE CALL premium cards (3px direction rail,
  metric row split by hairline, action line) → SIT OUT compact
  watchlist rows (= mockup Top Assets) → MISMATCHES alert feed
  (= Recent Alerts) with pill filters → trade model / 2.0 quant
  (cyan regime card, strategy bars) → cycler → momentum → chart
  centerpiece (296px phone / 348px / 420px desktop, blue segmented
  timeframe control) → feed/context/sources tabs.
- ChartScanAI keeps purple/cyan identity: purple selected coin +
  section titles, cyan toggles, purple Ask-AI center button.
- Prediction-market comparison: venue strips and `table.ind` /
  accuracy `scan-table` restyled as terminal tables (uppercase micro
  headers, hairline rows, tabular figures).
- Sheets (HUD, Ask AI, coin menu, guide, focus, fullscreen, tutorial)
  share the navy/graphite surface, radius and shadow; Ask AI keeps the
  purple identity from the mockup's AI panel.
- Bottom nav retained: full-width institutional tab bar, cyan active
  state, raised purple/blue Ask AI center button, 58px phone targets.
- Desktop ≥1024px: 1180px wrap, 4-cell strip, THE CALL 2-column grid,
  chart + call side panel, momentum minis 5-up, centered 760px tab bar.
- Progressive disclosure unchanged: detail expanders, guide popup,
  CI full reader, honesty lines all preserved and restyled.

## Verification

- Baseline fingerprint before editing; after: **0 ids lost, 0 onclick
  handlers lost, 0 functions lost** (only additions: strip, chips,
  Call toggles). Quant section (`quant-sec`, Part C) intact.
- `node --check` clean on all 3 inline scripts; premium CSS braces
  balanced; emoji scan clean.
- Headless Chromium CDP harness at 390×844 and 1280×900: no horizontal
  overflow, no page exceptions, body bg `rgb(5,9,20)`, wordmark cyan,
  tab targets 58px phone / 54px desktop, strip 2×2 phone / 4-up desktop.
- Sample-signal injection through the real draw chain (local only):
  phone chip rendered "BTC ▲ BUY UP · LEANING · model 68% up · edge
  +5.2pts · disagree · +30bp vs strike · closes 6:53", Call toggle on;
  desktop chart 844×420 + 284px side panel with full rows.
- Live check after deploy: page fetched at build 04:17 CT shows the
  market strip in the DOM; 04:18 CT redeploy status 200.
- Limits: the VM proxy blocks headless Chromium from workers.dev and
  the unpkg chart library, so canvas markers/strike line were verified
  by code path + chip render, not by live screenshot. the maintainer's iPhone
  confirmation is still the real test (build stamp visible in Ask AI).

## Coordination notes

- Concurrent 2.0/chart-intelligence work: file hash checked unchanged
  before the first edit; mtime/size re-checked before each deploy;
  CI annotations merged with, not overwritten. An "Appearance"
  settings entry from concurrent work was already in the file and is
  untouched.
- Page section order was deliberately not rearranged (THE CALL still
  precedes the chart in flow; HUD group show/hide and pred/perp
  wrappers make flex reordering fragile). Desktop gets the mockup
  proportions via width, strip, 2-column calls and chart side panel;
  mobile gets markers + chip on chart with cards in flow.
- Chart group remains off in the default HUD combo (existing choice);
  the call overlay appears whenever the chart is shown (Chart tab,
  focus view, fullscreen).
