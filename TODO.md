# TODO: market_place (Master Prompt V5 + CR-01 noon-style storefront)

Sources: `project.MD` (V5, Steps 0–6) and `phase2.md` (CR-01, milestones CR-0 to CR-5).
Status comes from reading the code on 2026-11-27. The test suites were **not** run while this list was written.
`[x]` = the code exists. `[~]` = partly done or needs checking. `[ ]` = missing.

Rules that apply to every item: stop for Beshoy's approval after each milestone. A milestone is done only when its test module passes on `123pets.localhost`. Re-run all earlier modules each time.

```bash
cd /home/beshoy/SAAS/frappe-press
bench --site 123pets.localhost run-tests --app market_place --module market_place.tests.<module>
```

---

## 0. Baseline check (do first)

- [x] Run every existing module and record pass/fail counts (2026-11-27: all green except one flaky step-05 run, see Known issues).
- [x] Fix any red module before starting new CR work. Never weaken an earlier test to make the suite pass.
- [ ] Confirm the CR-0 audit report (conflicts with V5, migration plan, risks) was delivered and approved. If it wasn't, write it.
- [ ] Get a decision from the project owner on the **optional `compare_at_price`** (phase2 §6.6). The default is OFF. Build nothing until it's approved.

---

## V5 Steps 0–6 (base platform)

The code suggests all of these exist (DocTypes, renderer, builder page, catalog, checkout, sitemap, docs, tests).

- [~] Step 0–6 modules all pass (see Baseline).
- [x] **Rate limiting on guest cart/wishlist methods**: `guest_limit()` (Frappe `rate_limit` per IP, 120/min) on every guest method in `storefront.py`. Page renders call `find_products`/`cart_details`, which have no limit.
- [x] **Remove from wishlist**: `storefront.remove_from_wishlist` (POST, rate limited).
- [x] **Guest identity bug (found in CR-4)**: Frappe gives every guest the sid `Guest`, so real browser carts were refused. Guests now get a random httponly `mp_guest` cookie (`storefront.guest_key`). Checked over HTTP. ⚠ Deviation from V5 "keyed by the guest session id". Needs approval.
- [ ] Pre-existing: guest methods accept a client-supplied `session_key` and lack type hints (semgrep). Proposal: drop `session_key` from whitelisted signatures (tests would call internal helpers instead).

---

## CR-1: Data model, fixtures, migration — mostly done

- [x] New value types `item_group`, `brand`, `product`, `icon` and `group` repeaters in `component_specs.py`
- [x] Fixtures for `header`, `hero`, `category_strip`, `product_carousel`, `features_row`, `footer`, `promo_banner_grid`, `product_tabs`, `brand_strip`
- [x] Migration patch `patches/v1_0/upgrade_storefront_components.py` is registered in `patches.txt`
- [x] Shipped icon set (16 SVGs in `public/icons/`)
- [x] Validators for count limits, max_length, links, icons, refs and hero alt text (`validate_section` / `validate_publish_section`)
- [~] Check: image fields are language-neutral (the `ar` image is reused for `en` unless an `en` row exists, §6.0.3)
- [~] Check: a deleted or unpublished ref is a **warning** when the list stays at or above its minimum and an **error** when it drops below the minimum (§9.6)
- [~] Check: the migration converts `product_grid` → `product_carousel` on non-shop pages only and logs each change
- [~] Check: footer `contact_phone`/`contact_whatsapp` use the Egyptian pattern, `contact_email` uses email format, and `social_links` accept https only

## CR-2: Renderers and styles — mostly done

- [x] Templates for every new or updated component, shared macros and the product card
- [x] Mega menu with a 150 ms hover delay, Esc key and drawer. The carousel and tabs have keyboard support
- [x] Catalog block cache (5 min, keyed by version + language) that is cleared on publish
- [x] Fresh-install home seed (§11) and placeholder images
- [x] Brand filter on the shop page (the test exists)
- [~] Check hero: first slide uses `fetchpriority="high"` and isn't lazy. Autoplay pauses on hover, focus and hidden tab. A pause/play control shows when autoplay is on. `prefers-reduced-motion` disables autoplay. Arrows and swipe mirror in RTL. Fixed `aspect-ratio`
- [~] Check the product card: "New" badge (`NEW_ITEM_DAYS = 14`), out-of-stock state, 2-line clamp, `aspect-ratio: 1/1`, no stars
- [~] Check: header counts load on page render. Right now `[data-cart-count]`/`[data-wish-count]` stay hidden until an add (this needs CR-4 endpoints)
- [~] Check: `category_strip` letter fallback, scroll-snap on mobile and 8 per row on desktop
- [~] Check: footer accordions on mobile, the seo_text "Read more" clamp, and a `wa.me/<normalized>` link for WhatsApp
- [~] Check: skip-to-content link, landmarks, 44×44 touch targets, and `aria-live` only for cart confirmation

## CR-3: Builder property panels — DONE, waiting for review

Test module: `market_place.tests.test_cr_03_builder` (6 tests, OK). Checked in Chromium as a temporary Shop Builder Manager user (no console errors, nothing saved).

- [x] `group` fields render as repeatable cards (hero slides, departments, banners, tabs, brands, badges, footer links, popular searches, social links)
- [x] Row controls: add, remove, move up, move down. They edit the panel in place, so unsaved values survive. Card position is saved as `sort_order`
- [x] Server row order follows `sort_order`, then table order (`publish._group_row_keys`, `component_specs._row_keys`). Existing content (all 0) keeps its order
- [x] Min/max in the UI: an `n/max` counter, Add disabled at the max, Remove disabled at the min. The server is still the authority
- [x] Fixed the column mapping: `item_group`, `brand`, `product`, `icon` and `select` are saved in `select_value`
- [x] Pickers: Frappe Link controls with search for Item Group, Brand and Product (Product is filtered to listed Items), a visual radio grid of the shipped icons, and a real `<select>` for selects
- [x] Language-neutral fields (selects, refs, contact fields) show one input. Images show one file and alt text per language
- [x] `max_length` counters on text inputs
- [x] Inline warnings (`builder.section_warnings`, sent with every section): rows below min or above max, missing Arabic or English alt text, a deleted Brand/Item Group/product, and a catalog section with nothing to show. The section list shows a ⚠ count
- [x] Preview: ar/en toggle (English is disabled when English is off). The draft preview renders the mega menu from the catalog (tested)
- [x] Colour and font overrides unchanged (V5 allowlists)
- [ ] Follow-up: the Shop Builder Manager role has no read permission on Item Group, Brand or Item. Link search still works, but the "open record" links in a picker would be refused. Decide whether to add read perms through Custom DocPerm fixtures

## CR-4: Endpoints and integration — DONE, waiting for review

Test module: `market_place.tests.test_cr_04_endpoints` (13 tests, OK).

- [x] `storefront.search_suggest(query)`: GET, 2–60 characters, HTML stripped, listed items only, ≤ 8 results (products first, then Item Groups), 60/min per IP. The index cache is keyed by listed-item count + newest `modified`, so an unpublished item disappears at once
  - [x] `normalize_search()`: tashkeel and tatweel, `أ إ آ ٱ`→`ا`, `ى`→`ي`, `ة`→`ه`, Arabic-Indic and Eastern digits → Western, trim, collapse spaces, lowercase
- [x] `storefront.get_cart_summary()`: GET, read-only, server-priced count + subtotal. It never creates a guest id
- [x] `storefront.get_wishlist_summary()`: GET, count + this guest's item codes (so hearts show as pressed)
- [x] Front end (`public/js/storefront.js`, 4.5 KB gzipped):
  - [x] Suggest listbox: 250 ms debounce, arrows/Enter/Esc, `aria-expanded`/`aria-activedescendant`, closes on error
  - [x] Header counts load from the summaries. A failure hides the badge
  - [x] Delivery selector writes the `mp_governorate` cookie and restores the label. The cart shows a display-only fee (`checkout.shipping_preview`). Checkout preselects it but still prices from the submitted `governorate_key`
  - [x] Quick add → `aria-live` confirmation + `get_cart_summary` count
  - [x] Heart toggles add/remove, updates `aria-pressed` and the count
  - [x] Lazy tabs render the full card (image, badge, heart, price, add/out-of-stock) and hide a tab that returns no products
- [x] Brand filter on the shop page

## CR-5: Tests and handover — DONE, waiting for review

Server module: `market_place.tests.test_cr_05_handover` (9 tests, OK).
Browser checks: `market_place/tests/browser/check_storefront.py` (22 checks, all pass). The page comes from `tests/storefront_fixture.py`, which renders the marketplace home with a demo catalog of long Arabic names inside a transaction that is always rolled back. The site's own data and publication are not touched.

- [x] 1. Migration keeps content and is idempotent (`test_cr_01_components`)
- [x] 2. Every group limit (min and max) is rejected on save. The test walks all groups in `SPECS` (hero slides, departments, categories, carousel products, banners, tabs, brands, badges, footer links, popular searches, social links)
- [x] 3. Publish gate: no departments, a hero without alt text, a missing English translation when English is on, and a required list emptied by a deleted Item Group. **Code change:** publish now counts only rows whose Item Group, Brand or product still exists (`component_specs._live_row_count`)
- [x] 4. The public mega menu never shows a draft department (draft preview does, public render does not)
- [x] 5. `search_suggest` cases (`test_cr_04_endpoints`)
- [x] 6. Header counts isolated per guest (`test_cr_04_endpoints`)
- [x] 7. A browser price is ignored in the listing card data, the header summary, and the cart page HTML
- [x] 8. With `mp_governorate=giza` (giza fee 99) a Cairo checkout still charges the Cairo fee (40)
- [x] 9. RTL: `dir="rtl"`, no horizontal scroll at 360/768/1024/1280, next arrow on the left and its chevron mirrored, next shows slide 2
- [x] 10. Reduced motion: autoplay stays on slide 1 and the track has no transition. Without it, autoplay advances
- [x] 11. Keyboard: focus opens the mega menu, Esc closes it and keeps focus, ArrowLeft moves the carousel and tabs forward in RTL, the skip link is first in tab order
- [x] 12. JS 4.5 KB gzipped (budget 30 KB). CLS 0.0000 at 360 px. **Fixed:** the logo link and the delivery button were under 44 px tall
- [ ] 12b. Lighthouse mobile ≥ 80 was **not run**: Lighthouse is not installed here, and the site has no published demo catalog

Handover:

- [x] `market_place/docs/owner-ar.md`: new section «أقسام الواجهة» (repeaters, warnings, header and departments, hero, categories, banners, products, brands, badges, footer, preview)
- [x] Full suite: `bench --site 123pets.localhost run-tests --app market_place`
- [x] Final report

---

## Known issues

- `test_step_05_checkout` failed once (`test_checkout_rejects_short_stock` IndexError, `test_cancel_uses_the_standard_sales_order_path` generic guest error), then passed 4 runs in a row. Suspect: the hourly per-IP success counter (`market_place:orders:ip:0.0.0.0:<hour>`) or an hour-bucket rollover during the run. Not fixed yet.

## Suggested order

1. Baseline test run, then fix anything red
2. CR-4 backend endpoints + rate limits + wishlist remove (small, unblocks the header and the card)
3. CR-4 front-end wiring (counts, suggest, cookie, heart toggle, lazy tabs)
4. CR-3 builder group repeaters, pickers and warnings (largest item)
5. CR-5 test gaps, owner guide, full run, report
