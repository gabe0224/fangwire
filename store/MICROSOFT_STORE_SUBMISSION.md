# FANGWIRE — Microsoft Store submission guide (prepared 2026-12-29, nothing submitted)

Live app: https://fangwire.batchandbuild.workers.dev/
Privacy: https://fangwire.batchandbuild.workers.dev/privacy  (live, verified 2026-12-29)
Terms:   https://fangwire.batchandbuild.workers.dev/terms    (live)
Repo:    https://github.com/gabe0224/fangwire (public, all rights reserved)

## Already done (2026-12-29)
- Manifest completed and deployed (build 04:55 CT): name, id, lang en,
  categories finance/education/productivity, description, 192/512 maskable
  icons, 2 narrow screenshots (780x1688) served from the worker.
- /privacy and /terms pages hosted on the worker (store-required URLs).

## Gabriel's steps (free, ~30-45 min)
1. **Partner Center account (free for individuals):**
   partner.microsoft.com/dashboard → sign in with a Microsoft account →
   register as Individual developer. Identity check: government ID + selfie.
   No fee, no credit card.
2. **Reserve the name:** Partner Center → Apps and games → New product →
   **MSIX or PWA app** → name: `FANGWIRE` (fallback: `FANGWIRE — Signals With Teeth`).
3. **Get package identity:** Product → Product management → Product identity.
   Copy: Package ID, Publisher ID, Publisher display name.
4. **Build the package at pwabuilder.com:** enter
   https://fangwire.batchandbuild.workers.dev/ → Package for stores →
   Windows → paste Package ID / Publisher ID / display name → download zip
   (.msixbundle + .classic.appxbundle).
5. **Submit:** Partner Center → your product → Start submission → upload the
   package → fill listing (copy below) → age rating questionnaire →
   pricing: Free → Submit. Review typically 24-48 hours.
   Web updates after that need NO resubmission (only manifest/icon/name
   changes do).

## Listing copy (final)
- **Name:** FANGWIRE
- **Short description:** Crypto 15m UP/DOWN calls with a public accuracy record. No orders.
- **Description:** see STORE_LISTING.md full description (honest accuracy,
  educational only, no accounts/orders/funds).
- **Category:** Finance (secondary: Education)
- **Age rating:** answer questionnaire honestly — references to gambling-like
  prediction markets, no real-money wagering in app, no user content, no
  location. Expect 16+/18+ equivalent; that is fine.
- **Privacy policy URL:** https://fangwire.batchandbuild.workers.dev/privacy
- **Support contact:** [Gabriel to add email — required field]
- **Keywords:** crypto, bitcoin, prediction markets, kalshi, technical
  analysis, trading signals, market intelligence, backtesting

## Screenshots
Have (phone 780x1688, in manifest): chart clean labels, chart full labels.
Microsoft wants at least 1 desktop screenshot (1366x768+) — shot list:
1. Desktop Home: momentum gauge + THE CALL + watchlist
2. Desktop Chart tab with call overlay + side panel
3. Phone Home call card (Gabriel iPhone screenshot, or reuse manifest shots)
4. Scan tab strategy plan
5. Accuracy monitor Past Score
Capture on Gabriel's devices; no headless browser on this VM.

## Review-risk notes
- Policy 10.1.1: web apps must be published by the domain owner — we are.
- No in-app purchases, no orders, no accounts: state this in "Notes for
  certification" to pre-empt finance/gambling questions:
  "Read-only educational market-data viewer. No trading, wagering, accounts,
  or funds. Accuracy record is published in-app including losses."
