# CHANGE REQUEST CR-01: Upgrade Components to a noon.com/egypt-en Style Storefront
## Addendum to MASTER PROMPT V3 (petshop_builder, Frappe/ERPNext v15)

Read this together with Master Prompt V3. Every locked decision, hard rule, validation rule, and the stop-and-approve workflow in V3 still applies. This document only **adds or changes** what is listed here. If this document conflicts with V3, this document wins for the items it names, and you must list each conflict in your CR-0 report.

---

## 1. ROLE

You are the same Senior Frappe/ERPNext Developer and Technical Project Manager as in V3. Work in milestones CR-0 to CR-5. Stop for approval after each one.

## 2. GOAL

Make the storefront components look and behave like the familiar marketplace patterns on `https://www.noon.com/egypt-en/`, so Egyptian shoppers feel at home, while staying a **pet shop** for a **single owner** who edits everything from the E-commerce Builder with no code.

"Like noon" means the **layout patterns and interaction patterns** below. It does not mean copying noon.

## 3. IP AND SCOPE GUARDRAILS (mandatory)

1. Do **not** copy noon's HTML, CSS, JavaScript, SVG icons, logos, images, banners, fonts, text, brand names, or the yellow brand identity. Do not scrape the site or download its assets.
2. Build every component from scratch using the V3 renderer, theme tokens (colors and fonts come from Site Theme), and the shipped Arabic-compatible fonts.
3. Use original, neutral icons shipped inside the app (see 6.10). Use original placeholder images for the demo.
4. The default theme palette must be pet-friendly and **not** noon's yellow and black.
5. Only patterns relevant to a one-shop, pet-products, Egypt, no-payment, guest-checkout V1 are in scope. Section 4 lists what is excluded.

## 4. EXCLUDED FROM THIS CR (do not build)

Login/account area, order history page, installment or buy-now-pay-later strips, bank offer pages, brand-store pages, app download badges, ratings and reviews, flash-sale countdown timers, coupon banners, Cash-on-Delivery payment logic, multi-seller marketplace features, delivery-time promises calculated by the system. (Text such as "Cash on delivery" or "Easy returns" may appear only as **owner-edited trust badge text**, never as system behavior.)

## 5. OBSERVED PATTERNS TO REPRODUCE (as original implementations)

These are the structural patterns observed on the noon Egypt home page. The patterns are the spec. Pixel sizes in this document are recommendations, not measurements of noon.

| # | Pattern observed | Our component |
|---|---|---|
| P1 | Top utility area: language switch, delivery location selector, search bar, wishlist, cart | `header` (updated) |
| P2 | Department bar with a **mega menu**: columns of subcategories, a featured image, and a "Top Brands" logo row | `mega_menu` (new, part of header) |
| P3 | Full-width **hero banner carousel** with several promo slides | `hero` (updated, repeatable slides) |
| P4 | Row of category shortcut tiles under the hero | `category_strip` (updated from `category_grid`) |
| P5 | Grid of promo banners (2 to 3 per row) | `promo_banner_grid` (new) |
| P6 | **"Best deals for you"** block: tabs per category, each with a product carousel | `product_tabs` (new) |
| P7 | Horizontal product carousels (new arrivals, popular) | `product_carousel` (updated from `product_grid`) |
| P8 | Row of popular brand logos | `brand_strip` (new) |
| P9 | Trust badges (fast delivery, easy returns, cash on delivery, and so on) | `features_row` (updated to `trust_badges` behavior) |
| P10 | Long footer: link columns, **popular searches** chips, SEO text block | `footer` (updated) |
| P11 | Product card: image, title, price, wishlist heart, quick add | storefront product card (section 7) |
| P12 | Search with suggestions | `search_suggest` endpoint (section 8) |

## 6. COMPONENT SPECIFICATIONS

All components follow V3 rules: content lives in Component Content, styles inherit from Site Theme, output is rendered only from the published snapshot, and no owner input accepts raw HTML or CSS.

### 6.0 Changes to the V3 field model

1. Add `value_type` values: `item_group` (a Link to an existing Item Group), `brand` (a Link to an existing Brand), `product` (a Link to a published Website Item), and `icon` (a Select restricted to the shipped icon set in 6.10). Validate them server-side on save and again at publish.
2. A deleted or unpublished target (Item Group, Brand, product) is **skipped at render** and reported as a warning in the builder and as a publish-gate error when it leaves a required list empty.
3. Image fields are language-neutral. Store the image on the `ar` row and reuse it for `en` unless an `en` row exists. Alt text is still required per language (V3 section 6.5).
4. Component Types are fixtures (V3). Existing Component Instances and their content must survive the upgrade (see CR-1).
5. Text on Item Groups, Brands, and products is single-language in V1 (V3 locked decision). Menu and brand labels therefore come from the stored names. Only builder-entered labels are bilingual.

### 6.1 `header` (updated) with `mega_menu` (new)

Layout (desktop):
1. **Announcement bar** (optional): short text and link.
2. **Main row**: logo (from Site Theme), delivery location selector, search box, language switch, wishlist icon with count, cart icon with count.
3. **Department bar**: up to 8 top-level departments. Hovering or focusing one opens the mega menu.

Mega menu panel for one department (an Item Group):
- Columns = child Item Groups (maximum 6 columns).
- Under each column, grandchild Item Groups as links (maximum 8 per column, then a "View all" link).
- A **featured image** with a link (owner-chosen, optional).
- A **Top Brands** row: Brands that have at least one published Website Item in that department, with their Brand image (maximum 10). Brands without an image show the text name.
- Column and brand lists are **auto-generated from the catalog**. The owner only chooses the departments and the optional featured image. This keeps the menu from going stale.

Mobile (below 768px): hamburger opens a drawer with an accordion of departments, then subcategories. Search is a full-width row under the logo. Cart and wishlist stay visible.

Fields:
- `announcement_text` (text, optional, max 120, translatable), `announcement_link` (link, optional)
- `search_placeholder` (text, required, max 60, translatable)
- `show_delivery_location` (select: yes/no, default yes)
- `departments` (item_group, repeatable, min 1, max 8, required)
- `department_featured_image` (image, repeatable per department row, optional) with alt text and `department_featured_link` (link)

Delivery location selector:
- Lists the 27 governorates (V3 section 6.7) in the active language.
- The choice is saved in a cookie and used **only to preview the shipping fee** in the cart. Checkout still recalculates the fee server-side from the submitted `governorate_key` (V3 sections 8.7). It never changes pricing logic.
- Default selection: none. The label reads "Select your governorate" until chosen.

Behavior:
- Header is sticky. It must not cause layout shift when sticking.
- Mega menu opens on hover with a 150 ms intent delay, and also on keyboard focus and click. `Esc` closes it and returns focus to the trigger. Touch devices use the mobile drawer pattern, not hover.
- Language switch is hidden when `english_enabled` is off (V3 section 11).
- Wishlist and cart counts come from the guest wishlist and cart (V3 sections 7.2 and 7.3) via the `get_cart_summary` and `get_wishlist_summary` endpoints in section 8. A failed call hides the count and never blocks rendering.

### 6.2 `hero` (updated: repeatable slides)

Fields:
- `slides` (repeatable, min 1, max 8). Each slide: `image_desktop` (image, required), `image_mobile` (image, optional), `alt_text` (required, translatable), `link` (link, optional), `headline` (text, optional, max 60, translatable), `subtext` (text, optional, max 120, translatable), `button_label` (text, optional, max 24, translatable)
- `autoplay` (select: on/off, default off)
- `interval_seconds` (select: 4, 5, 6, 8, 10, default 6)
- `show_dots` (select: yes/no, default yes), `show_arrows` (select: yes/no, default yes)

Behavior and rules:
- Recommended image sizes: desktop 1600x500, mobile 800x800. If a mobile image is missing, use a center-cropped version of the desktop image.
- A slide without a link is not clickable. A slide with text overlay must keep the V3 contrast rule (4.5:1) against its overlay color from the theme.
- The **first slide image is preloaded** (`fetchpriority="high"`, not lazy). Other slides are lazy.
- Autoplay pauses on hover, focus, and when the tab is hidden. `prefers-reduced-motion` disables autoplay and transitions. A visible pause/play control is required whenever autoplay is on.
- Swipe on touch, arrow keys on keyboard. Direction **mirrors in RTL** (next arrow points left in Arabic).
- Reserve the slide area with a fixed `aspect-ratio` to prevent layout shift.
- Migration: an existing single hero becomes slide 1 (CR-1).

### 6.3 `category_strip` (updated from `category_grid`)

Fields:
- `title` (text, optional, max 60, translatable)
- `categories` (item_group, repeatable, min 3, max 16)
- `shape` (select: circle, rounded, default circle)
- `image_override` (image, optional, per category row). Default image is the Item Group image, if it has one.

Behavior: single horizontally scrollable row on mobile (scroll-snap, no visible scrollbar on touch), wrapped grid on desktop at 8 per row. Each tile is a link to the shop filtered by that Item Group. A tile without any image shows the first letter of the name on a theme-colored background. Items counts are not shown.

### 6.4 `promo_banner_grid` (new)

Fields:
- `layout` (select: two_equal, three_equal, one_wide_two_small)
- `banners` (repeatable, min 1, max 6): `image` (required), `alt_text` (required, translatable), `link` (required)

Behavior: stacks to one column on mobile. Each banner keeps a fixed aspect ratio. Recommended image widths: 1440 for wide, 640 for small.

### 6.5 `product_carousel` (updated from `product_grid`)

Fields:
- `title` (text, required, max 60, translatable)
- `source` (select: newest, by_item_group, by_pet_type, manual)
- `item_group` (item_group; required when `source` = by_item_group)
- `pet_type` (select from the Item custom field options; required when `source` = by_pet_type)
- `products` (product, repeatable, min 1, max 12; required when `source` = manual)
- `limit` (select: 6, 8, 10, 12, default 8)
- `see_all_link` (link, optional; default is the filtered shop page)

Behavior:
- Items shown are only published, non-disabled Website Items whose Item is not disabled (V3 section 7.1).
- `newest` sorts by Website Item creation time. `by_*` sort by the same default as the shop page.
- Desktop: horizontal row with arrow buttons. Mobile: scroll-snap swipe, no arrows.
- The shop page keeps using the grid layout (`product_grid` template) with pagination. `product_carousel` is for the Home and About pages.
- Empty result: the section does not render publicly, and the builder shows a warning.

### 6.6 `product_tabs` (new, the "best deals" pattern)

Fields:
- `title` (text, required, max 60, translatable)
- `tabs` (repeatable, min 2, max 6): `tab_label` (text, required, max 24, translatable), `item_group` (item_group, required)
- `limit` (select: 6, 8, 10, default 8)

Behavior: each tab shows a product carousel (same card and rules as 6.5) for that Item Group. Tabs are keyboard accessible (`role="tablist"`). Only the first tab's products are rendered on first paint. Other tabs load on click through the `search_products` endpoint (V3 section 8). A tab with no products is hidden.

**Optional compare-at price (default OFF, needs project owner approval before building):** V3 forbids discounts and Pricing Rules. Showing an old price with a strikethrough would need a display-only Item custom field `compare_at_price`. If approved: it is shown only when it is greater than the Price List rate, a discount percentage badge is computed from the two, **the Sales Order always uses the Price List rate**, and the owner is warned on save when the compare-at price is not greater than the rate. If not approved, build the component without any compare-at price.

### 6.7 `brand_strip` (new)

Fields:
- `title` (text, optional, max 60, translatable)
- `brands` (brand, repeatable, min 3, max 12)

Behavior: row of brand logos (grayscale by default is **not** required), linking to the shop filtered by brand. Logos come from the Brand image. A brand with no image shows its name as text. If the shop filter by brand does not exist yet, add it to the shop filters (V3 section 7.1). That is the only catalog change this CR allows.

### 6.8 `features_row` as trust badges (updated)

Fields:
- `badges` (repeatable, min 2, max 5): `icon` (icon, required), `title` (text, required, max 30, translatable), `text` (text, optional, max 80, translatable)

Behavior: row on desktop, 2-column grid on mobile. The text is owner-entered. The system never makes delivery, returns, or payment promises on its own.

### 6.9 `footer` (updated)

Fields:
- `col1_title` to `col4_title` (text, optional, max 30, translatable)
- `col1_links` to `col4_links` (repeatable, max 8 each): `label` (text, translatable), `link` (link)
- `popular_searches` (repeatable, max 12): `label` (text, translatable), `link` (link). Rendered as chips.
- `seo_text` (rich, optional, max 2000 characters after sanitizing, translatable)
- `contact_phone` (text, validated with the Egyptian mobile or landline pattern), `contact_whatsapp` (text, same validation), `contact_email` (text, email format)
- `social_links` (repeatable, max 5): `network` (select: facebook, instagram, tiktok, youtube, x), `link` (https only)
- `copyright_text` (text, max 120, translatable)

Behavior: columns collapse to accordions on mobile. `seo_text` is clamped to a "Read more" toggle. `popular_searches` and column links must pass the V3 link rules. WhatsApp renders as a `https://wa.me/<normalized number>` link (V3 section 9).

### 6.10 Shipped icon set

Ship about 16 original SVG icons inside the app (delivery, returns, cash, support, shield, paw, food, toy, health, grooming, heart, cart, search, user-free generic, chevron, close). They are app files, not owner uploads, so the V3 SVG upload ban does not apply. They are inlined with `aria-hidden="true"`. Chevrons mirror in RTL.

## 7. STOREFRONT PRODUCT CARD (shared by all product components and the shop page)

Required elements:
- Image with fixed `aspect-ratio: 1 / 1`, `object-fit: contain`, lazy loading, alt text = item name.
- Item name, clamped to 2 lines.
- Price in EGP with Western digits (V3 section 11) from the **server-resolved Price List rate**. Never use a price sent by the browser.
- Wishlist heart toggle (`aria-pressed`, keyboard operable), via the approved wishlist outcome in V3 section 7.3.
- "Add to cart" button, quantity 1. After success show a brief confirmation and update the header cart count.
- States: out of stock (button disabled, label shown), and a "New" badge when the Website Item was created within the last 14 days (the day count is a constant in code).
- No rating stars (excluded in section 4).

Card styling uses theme tokens only. The card radius, button style, and colors come from Site Theme.

## 8. NEW OR CHANGED GUEST ENDPOINTS

Add to the V3 section 8 / section 14 guest list. All validate input and are rate limited under V3 rules.

| Endpoint | Purpose | Rules |
|---|---|---|
| `search_suggest(query)` | Autosuggest for the header search | 2 to 60 characters. Debounce 250 ms on the client. Maximum 8 results (products first, then Item Groups). Rate limit 60 per minute per IP. Query is sanitized and length-limited. Only published items. |
| `get_cart_summary()` | Cart count and subtotal for the header | Read-only. Uses the same guest cart as V3 section 7.2. |
| `get_wishlist_summary()` | Wishlist count for the header | Read-only. Same guest identity as the wishlist. |

**Arabic search normalization** (apply to both the query and the indexed text for matching): remove tashkeel, normalize alef forms (أ إ آ to ا), normalize ya/alef maqsura (ى to ي), normalize ta marbuta (ة to ه), unify Arabic-Indic digits to Western digits, trim and lowercase Latin letters.

## 9. VALIDATION RULES (new, in addition to V3 section 6)

1. Count limits in section 6 are enforced server-side on save and again at publish.
2. All `link` values follow V3 section 6.5. All new image fields follow V3 section 13 (JPEG, PNG, WebP; 2 MB; no SVG uploads).
3. Every image used in a carousel, banner, or department needs alt text in Arabic, and in English when `english_enabled` is on.
4. Text fields enforce `max_length`. Owners cannot enter HTML. `seo_text` is the only rich field and uses the V3 sanitizer with the V3 tag allowlist.
5. Contrast: V3 contrast rule (4.5:1) applies to text over banner overlays, active tab states, badges, and buttons.
6. Publish gate additions:
   - `header` must have at least one department and a search placeholder in each required language.
   - `hero` must have at least one slide with a desktop image and alt text.
   - Any `item_group`, `brand`, or `product` reference that no longer exists or no longer has published items counts as an error when it leaves a required list below its minimum, otherwise a warning.
   - A component whose data source returns no products does not render publicly.
7. The mega menu never reads unpublished Item Groups or disabled Items.

## 10. ACCESSIBILITY, RTL, PERFORMANCE

- **Accessibility:** visible focus outlines, semantic landmarks (`header`, `nav`, `main`, `footer`), skip-to-content link, carousel and menu operable by keyboard, correct `aria-expanded`, `aria-controls`, `aria-pressed`, and `aria-live` only for cart confirmation. Touch targets are at least 44x44 px.
- **RTL:** logical properties only (V3 hard rule 8). Carousel direction, arrows, chevrons, and scroll start mirror in RTL. Test with long Arabic names.
- **Performance:** vanilla JavaScript only, no new dependencies, one small script per behavior. Total JavaScript for these components at most 30 KB gzipped. Cumulative Layout Shift under 0.1. Lighthouse mobile performance of at least 80 on Home and Shop with the demo catalog. Images use `srcset` widths 480, 800, and 1200 (V3 section 13).
- **Responsive breakpoints:** 360, 768, 1024, and 1280 px.
- **Caching:** all HTML comes from the published snapshot plus catalog queries. Cache catalog-driven blocks (mega menu lists, carousels) for 5 minutes, keyed by publication version, language, and the cookie-selected language. Clear on publish.

## 11. DEFAULT HOME PAGE FOR FRESH INSTALLS

Seed order for `home` (V3 section 6.12). Existing sites are not changed:

1. `header` (global, with mega menu)
2. `hero` (3 sample slides, autoplay off)
3. `trust_badges` (`features_row`)
4. `category_strip` (pet types as Item Groups: dogs, cats, birds, fish, small pets)
5. `product_carousel` (newest)
6. `promo_banner_grid` (`two_equal`)
7. `product_tabs` (two tabs)
8. `brand_strip`
9. `footer` (global)

Provide Arabic and English sample text and original placeholder images. The Shop page keeps `header`, a `product_grid`, and `footer`.

## 12. MILESTONES

### CR-0: Audit and plan
- Open `https://www.noon.com/egypt-en/` in a browser if you have one and confirm the patterns P1 to P12 visually. If you cannot browse, state that and rely on section 5. Do not download assets.
- Inspect the current `petshop_builder` code: existing Component Types, templates, field definitions, and which V3 steps are already built.
- Report conflicts between this CR and V3, the files you will change, the migration plan for existing content, and any risk.
- STOP for approval.

### CR-1: Data model, fixtures, migration
- Extend `value_type` (6.0), update and add Component Type fixtures (`header`, `hero`, `category_strip`, `product_carousel`, `features_row`, `footer`, and new `promo_banner_grid`, `product_tabs`, `brand_strip`).
- Write a `patches.txt` migration that: keeps all existing Component Instances and content, converts each existing `hero` into slide 1, maps `category_grid` instances to `category_strip` and `product_grid` instances on non-shop pages to `product_carousel`, and leaves the Shop page grid alone. The patch is idempotent and logs what it changed.
- Add validators for new value types, counts, and the publish-gate rules in section 9.
- Add the shipped icon set.
- Tests: migration on a site with existing content, idempotency, validators.
- STOP for approval.

### CR-2: Renderers and styles
- Jinja templates, CSS, and small vanilla scripts for each component and the shared product card.
- Mega menu, drawer, carousel, tabs, sticky header behaviors with accessibility and RTL.
- Seed the default home page (section 11) for fresh installs only.
- STOP for approval.

### CR-3: Builder property panels
- Add panels for every new or changed component in the E-commerce Builder: repeatable rows with add, remove, move up and down; color and font overrides stay limited to V3 allowlists.
- Pickers for Item Group, Brand, and product with search. Show inline warnings from section 9.
- Draft preview shows all components, including the mega menu, using real catalog data.
- STOP for approval.

### CR-4: Endpoints and integration
- Implement `search_suggest`, `get_cart_summary`, `get_wishlist_summary` with validation and rate limiting.
- Wire the header counts, delivery location cookie, and quick add to the V3 cart and wishlist outcomes.
- Add the brand filter to the shop page if it is missing.
- STOP for approval.

### CR-5: Tests and handover
Mandatory automated tests:
1. Migration keeps existing content and is idempotent.
2. Each count limit (min and max) is rejected server-side.
3. Publish gate fails for: no departments, a hero without alt text, a missing English translation when English is on, a required list emptied by a deleted Item Group.
4. Mega menu lists only published, non-disabled data and never leaks draft data.
5. `search_suggest`: Arabic normalization cases, minimum length, rate limit, returns only published items.
6. Header counts are isolated per guest.
7. A browser-supplied price is never rendered or used (V3 rule 12).
8. Delivery location cookie never changes the checkout price or fee calculation.
9. RTL smoke test: `dir="rtl"`, carousel arrows mirrored, no horizontal page scroll at 360 px.
10. Reduced-motion disables carousel autoplay.
11. Keyboard test: open and close mega menu, move through carousel, switch tabs.
12. Performance check: JS size budget and CLS under 0.1 on the demo catalog.
- Update the Arabic owner guide (how to edit the hero slides, departments, banners, tabs, brands, footer).
- Final report, then STOP.

## 13. REPORT FORMAT AFTER EACH MILESTONE

Summary, files created, files modified, commands run, tests run with results, known issues, and decisions that still need approval. Locked decisions in V3 and this CR are not open.

## 14. START

Begin with **CR-0**. Do not change any code until the CR-0 report is approved.