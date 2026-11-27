# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import copy
import json
import os

import frappe
from frappe.utils import cint
from frappe.website.page_renderers.base_renderer import BaseRenderer

STORE_PATHS = {"", "index", "shop", "about", "terms"}
SYSTEM_PATHS = {"cart", "wishlist", "checkout", "order-confirmation"}
RADIUS = {"Small": "4px", "Medium": "12px", "Large": "24px"}
CACHE_TTL = 60 * 60
CATALOG_TTL = 5 * 60
DEFAULT_THEME = {
	"primary_color": "#0F6E56",
	"secondary_color": "#E8F3EF",
	"accent_color": "#F4A261",
	"background_color": "#FFFFFF",
	"text_color": "#1F2933",
	"button_text_color": "#FFFFFF",
	"heading_font": "Cairo",
	"body_font": "Cairo",
	"base_font_size": 16,
	"border_radius": "Medium",
	"button_style": "Filled",
	"english_enabled": 1,
}


def is_system_path(path):
	return path in SYSTEM_PATHS or path == "sitemap.xml" or (path or "").startswith("product/")


def resolve_storefront_path(path):
	cleaned = (path or "").strip("/ ")
	if cleaned in STORE_PATHS or is_system_path(cleaned):
		return cleaned or "index"
	from frappe.website.path_resolver import resolve_path

	return resolve_path(path)


class StorefrontRenderer(BaseRenderer):
	def can_render(self):
		return self.path in STORE_PATHS or is_system_path(self.path)

	def render(self):
		language = requested_language()
		if self.path == "sitemap.xml":
			from market_place.sitemap import sitemap_xml

			return self.build_response(sitemap_xml(), 200, {"Cache-Control": "public, max-age=600"})
		if is_system_path(self.path):
			if self.path == "checkout":
				posted = self._post_checkout()
				if posted is not None:
					return posted
			self._apply_cart_form()
			html, status = render_system(self.path, language)
			return self.build_response(html, status, {"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
		html = render_path(self.path, language)
		return self.build_response(html)

	def _apply_cart_form(self):
		request = getattr(frappe.local, "request", None)
		if request is None or request.method != "POST":
			return
		from market_place.storefront import add_to_cart, add_to_wishlist, remove_from_cart, update_cart_qty

		form = request.form
		action = (form.get("action") or "").strip()
		item_code = form.get("item_code")
		if action == "add":
			add_to_cart(item_code, form.get("qty") or 1)
		elif action == "update":
			update_cart_qty(item_code, form.get("qty"))
		elif action == "remove":
			remove_from_cart(item_code)
		elif action == "wish":
			add_to_wishlist(item_code)
		frappe.flags.redirect_location = request.path
		raise frappe.Redirect

	def _post_checkout(self):
		request = getattr(frappe.local, "request", None)
		if request is None or request.method != "POST":
			return None
		from market_place.checkout import place_order

		form = request.form
		try:
			result = place_order(
				idempotency_key=form.get("idempotency_key"),
				customer_name=form.get("customer_name"),
				mobile=form.get("mobile"),
				governorate_key=form.get("governorate_key"),
				address=form.get("address"),
				order_notes=form.get("order_notes"),
				company_website=form.get("company_website"),
			)
		except frappe.ValidationError as exc:
			frappe.flags.checkout_error = exc.args[0] if exc.args else ""
			return None
		if result.get("sales_order"):
			frappe.flags.redirect_location = "/order-confirmation"
			raise frappe.Redirect
		frappe.flags.checkout_notice = True
		return None


def render_path(path, language):
	snapshot = load_snapshot()
	page_key = "home" if path in ("", "index") else path
	if not snapshot:
		return placeholder_html(language)
	page = next((row for row in snapshot.get("pages") or [] if row.get("page_key") == page_key), None)
	if not page:
		return placeholder_html(language)
	if snapshot.get("theme", {}).get("english_enabled") != 1:
		language = "ar"
	has_catalog = any(section.get("component_type") == "product_grid" for section in page.get("sections") or [])
	version = cint(snapshot.get("version"))
	cache_key = f"market_place:page:{version}:{asset_version()}:{language}:{page_key}"
	# Shop listings follow the query string, so the full page is not cached.
	cached = None if has_catalog else frappe.cache().get_value(cache_key, expires=True)
	if cached:
		return cached
	html = _render_storefront(
		language,
		snapshot["theme"],
		snapshot["header"],
		snapshot["footer"],
		page,
		catalog=_catalog_for(page) if has_catalog else None,
		route=page.get("route") or "/",
		version=version,
	)
	if not has_catalog:
		frappe.cache().set_value(cache_key, html, expires_in_sec=_page_cache_ttl(snapshot.get("header"), page))
	return html


def render_system(path, language):
	from market_place.storefront import cart_details, get_product, get_wishlist

	snapshot = load_snapshot()
	theme, header, footer, language = _chrome(snapshot, language)
	title = _system_title(path, language)
	page = {
		"seo_title_ar": title,
		"seo_title_en": title,
		"seo_description_ar": "",
		"seo_description_en": "",
		"sections": [],
	}
	extra = {"view": "cart", "cart": {"lines": [], "total": 0}, "product": None, "wishlist_items": []}
	if path == "cart":
		from market_place.checkout import shipping_preview

		extra["cart"] = _guest_call(cart_details, {"lines": [], "total": 0})
		extra["cart"]["shipping"] = shipping_preview(delivery_governorate(), extra["cart"]["total"], language)
	elif path == "wishlist":
		extra["view"] = "wishlist"
		codes = _guest_call(get_wishlist, [])
		extra["wishlist_items"] = [item for item in (get_product(code) for code in codes) if item]
	elif path.startswith("product/"):
		extra["view"] = "product"
		product = get_product(path.split("/", 1)[1])
		if not product:
			return "Not Found", 404
		extra["product"] = product
	elif path == "checkout":
		from market_place.checkout import checkout_governorates, new_idempotency_key

		extra["view"] = "checkout"
		extra["checkout"] = {
			"governorates": checkout_governorates(language),
			"selected_governorate": delivery_governorate(),
			"idempotency_key": new_idempotency_key(),
			"error": getattr(frappe.flags, "checkout_error", "") or "",
			"notice": bool(getattr(frappe.flags, "checkout_notice", False)),
		}
	elif path == "order-confirmation":
		from market_place.checkout import confirmation_order

		extra["view"] = "confirmation"
		extra["confirmation"] = confirmation_order()
	html = _render_storefront(
		language,
		theme,
		header,
		footer,
		page,
		route="/" + path,
		version=cint((snapshot or {}).get("version")),
		**extra,
	)
	return html, 200


def _guest_call(reader, fallback):
	try:
		return reader()
	except frappe.ValidationError:
		return fallback


def _chrome(snapshot, language):
	if not snapshot:
		return DEFAULT_THEME, _fallback_header(), _fallback_footer(), language
	theme = snapshot.get("theme") or DEFAULT_THEME
	if theme.get("english_enabled") != 1:
		language = "ar"
	return theme, snapshot.get("header") or _fallback_header(), snapshot.get("footer") or _fallback_footer(), language


def _fallback_header():
	return {"fields": {"title": {"ar": "المتجر", "en": "Shop"}}}


def _fallback_footer():
	return {"fields": {"note": {"ar": "", "en": ""}}}


def _system_title(path, language):
	english = language == "en"
	if path == "cart":
		return "Cart" if english else "السلة"
	if path == "wishlist":
		return "Wishlist" if english else "المفضلة"
	if path == "checkout":
		return "Checkout" if english else "إتمام الطلب"
	if path == "order-confirmation":
		return "Order confirmation" if english else "تأكيد الطلب"
	return "Product" if english else "المنتج"


def _catalog_for(page):
	from market_place.storefront import catalog_from_request

	if any(section.get("component_type") == "product_grid" for section in page.get("sections") or []):
		return catalog_from_request()
	return None


def _render_storefront(language, theme, header, footer, page, catalog=None, view="page", product=None, cart=None, wishlist_items=None, checkout=None, confirmation=None, route="/", preview=False, version=None):
	from market_place.catalog_blocks import attach_blocks, section_visible
	from market_place.phone import whatsapp_href

	header = copy.deepcopy(header or _fallback_header())
	footer = copy.deepcopy(footer or _fallback_footer())
	page = copy.deepcopy(page or {"sections": []})
	_sanitize_page(page)
	attach_blocks(header, page, language, version)
	return frappe.render_template(
		"market_place/templates/storefront_page.html",
		{
			"language": language,
			"direction": "ltr" if language == "en" else "rtl",
			"theme": theme,
			"header": header,
			"footer": footer,
			"page": page,
			"css": theme_css(theme),
			"radius": RADIUS.get(theme.get("border_radius"), "12px"),
			"catalog": catalog,
			"view": view,
			"product": product,
			"cart": cart,
			"wishlist_items": wishlist_items or [],
			"checkout": checkout,
			"confirmation": confirmation,
			"alternates": language_alternates(route, theme.get("english_enabled")),
			"preview": preview,
			"mp_icon": inline_icon,
			"wa_href": whatsapp_href,
			"section_visible": section_visible,
			"governorates": _governorates(language),
			"free_shipping_threshold": cint(frappe.db.get_single_value("Shop Settings", "free_shipping_threshold")),
			"csrf_token": _csrf_token(),
			"asset_version": asset_version(),
		},
	)


def language_alternates(route, english_enabled):
	"""Arabic and English share one unprefixed URL. The cookie selects the language."""
	route = route if str(route).startswith("/") else "/" + str(route or "")
	href = frappe.utils.get_url(route)
	alternates = [{"lang": "ar", "href": href}]
	if cint(english_enabled):
		alternates.append({"lang": "en", "href": href})
	return alternates


def _sanitize_page(page):
	from market_place.validation import clean_rich_text

	for section in page.get("sections") or []:
		fields = section.get("fields") or {}
		for value in fields.values():
			if not isinstance(value, dict):
				continue
			for language in ("ar", "en"):
				html = value.get(language)
				if isinstance(html, str) and "<" in html:
					value[language] = clean_rich_text(html) or ""


def load_snapshot():
	raw = frappe.db.get_single_value("Website Publication", "snapshot")
	if not raw:
		return None
	version = cint(frappe.db.get_single_value("Website Publication", "version"))
	if not version:
		return None
	cache_key = f"market_place:snapshot:{version}"
	cached = frappe.cache().get_value(cache_key, expires=True)
	if isinstance(cached, dict):
		return cached
	snapshot = json.loads(raw)
	snapshot["version"] = version
	frappe.cache().set_value(cache_key, snapshot, expires_in_sec=CACHE_TTL)
	return snapshot


def clear_renderer_cache():
	frappe.cache().delete_keys("market_place:page:")
	frappe.cache().delete_keys("market_place:snapshot:")
	frappe.cache().delete_keys("market_place:block:")


def _page_cache_ttl(header, page):
	fields = (header or {}).get("fields") or {}
	if fields.get("departments"):
		return CATALOG_TTL
	for section in (page or {}).get("sections") or []:
		if section.get("component_type") in ("product_carousel", "product_tabs", "category_strip", "brand_strip"):
			return CATALOG_TTL
	return CACHE_TTL


PINNED_GOVERNORATES = ("cairo", "giza", "alexandria")


def _governorates(language):
	"""The three largest cities first, then the rest in alphabetical order for this language."""
	label = "name_en" if language == "en" else "name_ar"
	# Display only. Checkout reads the fee again from Shop Settings.
	fees = {
		row.governorate: row.fee
		for row in frappe.get_all(
			"Shop Shipping Fee", filters={"parent": "Shop Settings", "enabled": 1}, fields=["governorate", "fee"]
		)
	}
	rows = [
		{"key": row.name, "label": row.get(label) or row.name, "fee": fees.get(row.name)}
		for row in frappe.get_all("Governorate", fields=["name", "name_ar", "name_en"])
	]
	pinned = [row for key in PINNED_GOVERNORATES for row in rows if row["key"] == key]
	rest = sorted((row for row in rows if row["key"] not in PINNED_GOVERNORATES), key=lambda row: row["label"])
	return pinned + rest


_ASSET_VERSION = {}


def asset_version():
	"""A short hash of the storefront CSS and JS, so browsers refetch them after a change."""
	import hashlib

	folder = os.path.join(frappe.get_app_path("market_place"), "public")
	stamps = []
	for relative in ("css/storefront.css", "js/storefront.js"):
		try:
			info = os.stat(os.path.join(folder, relative))
			stamps.append(f"{relative}:{info.st_mtime_ns}:{info.st_size}")
		except OSError:
			stamps.append(relative)
	key = "|".join(stamps)
	if key not in _ASSET_VERSION:
		_ASSET_VERSION.clear()
		_ASSET_VERSION[key] = hashlib.sha1(key.encode()).hexdigest()[:10]
	return _ASSET_VERSION[key]


def _csrf_token():
	try:
		return frappe.sessions.get_csrf_token()
	except Exception:
		return ""


_ICON_CACHE = {}


def inline_icon(name):
	from market_place.validation import ICONS

	if name not in ICONS:
		return ""
	if name not in _ICON_CACHE:
		path = os.path.join(frappe.get_app_path("market_place"), "public", "icons", f"{name}.svg")
		try:
			with open(path) as handle:
				svg = handle.read()
		except OSError:
			svg = ""
		_ICON_CACHE[name] = f'<span class="mp-icon mp-icon-{name}">{svg}</span>'
	return _ICON_CACHE[name]


DELIVERY_COOKIE = "mp_governorate"


def delivery_governorate():
	"""Governorate key from the header delivery selector, or None.

	It only previews the fee and preselects the checkout field. Checkout prices
	from the submitted governorate_key, never from this cookie.
	"""
	request = getattr(frappe.local, "request", None)
	if request is None:
		return None
	key = str(request.cookies.get(DELIVERY_COOKIE) or "")
	if not key or len(key) > 40 or not frappe.db.exists("Governorate", key):
		return None
	return key


def requested_language():
	lang = None
	request = getattr(frappe.local, "request", None)
	if request is not None:
		lang = request.args.get("lang") or request.cookies.get("preferred_lang")
	if lang not in ("ar", "en"):
		return "ar"
	return lang


def placeholder_html(language):
	language = language if language in ("ar", "en") else "ar"
	title = "The shop is not published yet" if language == "en" else "المتجر غير منشور بعد"
	direction = "ltr" if language == "en" else "rtl"
	return frappe.render_template(
		"market_place/templates/unpublished.html",
		{"language": language, "direction": direction, "title": title},
	)


def theme_css(theme):
	from market_place.validation import ink_for, readable_on

	# Keep 4.5:1 contrast whatever colours the owner picks: text on the primary
	# colour falls back to white or dark, and primary-coloured text is shaded.
	on_primary = readable_on(theme["primary_color"], theme["button_text_color"])
	on_accent = readable_on(theme["accent_color"], theme["text_color"])
	primary_ink = ink_for(theme["primary_color"], theme["background_color"])
	return "\n".join(
		[
			":root {",
			f"  --mp-primary: {theme['primary_color']};",
			f"  --mp-primary-ink: {primary_ink};",
			f"  --mp-secondary: {theme['secondary_color']};",
			f"  --mp-accent: {theme['accent_color']};",
			f"  --mp-on-accent: {on_accent};",
			f"  --mp-background: {theme['background_color']};",
			f"  --mp-text: {theme['text_color']};",
			f"  --mp-button-text: {on_primary};",
			f'  --mp-heading-font: "{theme["heading_font"]}", sans-serif;',
			f'  --mp-body-font: "{theme["body_font"]}", sans-serif;',
			f"  --mp-font-size: {cint(theme['base_font_size'])}px;",
			f"  --mp-radius: {RADIUS.get(theme.get('border_radius'), '12px')};",
			"}",
			"body { margin: 0; background: var(--mp-background); color: var(--mp-text);",
			"  font-family: var(--mp-body-font); font-size: var(--mp-font-size); }",
			"img { max-width: 100%; height: auto; }",
			"h1, h2 { font-family: var(--mp-heading-font); }",
			".mp-wrap { max-width: 1100px; margin-inline: auto; padding-inline: 24px; }",
			".mp-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 16px; }",
			".mp-card { border: 1px solid var(--mp-secondary); border-radius: var(--mp-radius); padding: 12px; }",
			"@media (max-width: 640px) { .mp-wrap { padding-inline: 16px; } .mp-grid { grid-template-columns: 1fr; } }",
		]
	)


def field_text(field, language):
	if isinstance(field, list):
		return [item.get(language) or "" for item in field]
	if not isinstance(field, dict):
		return ""
	return field.get(language) or ""
