# FANGWIRE store / forum readiness (2026-12-29)

## Safest paths first (free, no review risk)
1. **PWA install** — already works: Safari/Chrome → Add to Home Screen.
   Manifest present (name/short_name/description, 192+512 icons,
   standalone). This is the zero-cost "app store" today.
2. **GitHub repo** — ready locally in `workspace/fangwire-github/`
   (sanitized, secret-scanned). Push after choosing license + visibility.
   GitHub Pages not needed; live app stays on Cloudflare.
3. **Forums/communities** — drafts in `FORUM_POSTS.md`. Post manually,
   one at a time, engage with comments. No spam, no cross-posting same day.

## Real app stores — reality check
- **Apple App Store:** $99/yr developer account. A wrapper around a
  website is commonly rejected (guideline 4.2 minimum functionality);
  crypto/prediction content draws extra review (5.2.1, 3.1.5 crypto
  rules: no facilitating trading of unapproved instruments). FANGWIRE
  places no orders, which helps, but expect scrutiny + age rating 17+
  (simulated/real gambling-adjacent content questions). Needs native
  shell (Capacitor), privacy policy URL, support URL, screenshots.
- **Google Play:** $25 one-time. Similar: financial-features declaration,
  real-money gambling policy — prediction-market *information* with no
  wagering in-app is usually allowed, but declaration + possibly
  country restrictions apply. Needs AAB (Capacitor/TWA via PWABuilder),
  data-safety form, privacy policy URL.
- **PWABuilder / Microsoft Store:** free-ish path to package the PWA;
  lowest friction real store listing.
- **Recommendation:** GitHub + PWA + community posts now; Play Store via
  TWA next if traction; Apple last (cost + rejection risk).

## Manifest check
- name/short_name: FANGWIRE ✓ · description ✓ · start_url/scope ✓
- display standalone ✓ · theme/background #000 ✓
- icons 192 (any) + 512 (any maskable) ✓; 180 apple-touch ✓; 32 favicon ✓
- Missing for stores: screenshots array in manifest (add 2-4 phone
  screenshots), categories, lang. Screenshots to capture: Home call card,
  Chart (clean labels), Scan strategy plan, Accuracy Past Score.
  Existing chart screenshots: `chart-clean-bnb-1h.png`,
  `chart-full-bnb-1h.png` (repo root).

## Before any public post
- [ ] Choose license (MIT vs proprietary) — LICENSE placeholder in place
- [ ] Decide repo public vs private
- [ ] Host privacy policy + terms at stable URLs (drafts in this folder)
- [ ] Confirm contact email for store/support listings
- [ ] Capture final screenshots on iPhone
