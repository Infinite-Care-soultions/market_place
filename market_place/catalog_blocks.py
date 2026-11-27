# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Catalog data for the storefront chrome.

Mega-menu columns and product blocks are cached for five minutes. The
cache key includes the publication version, so a publish starts fresh.
Draft preview passes no version and is not cached.
"""

import hashlib
import json
from urllib.parse import quote

import frappe
from frappe.utils import cint

BLOCK_TTL = 5 * 60
COLUMN_LIMIT = 6
LINK_LIMIT = 8
BRAND_LIMIT = 10


def attach_blocks(header, page, language, version=None):
	fields = (header or {}).get("fields") or {}
	header["menu"] = department_menu(fields.get("departments") or [], language, version)
	for index, section in enumerate((page or {}).get("sections") or []):
		section["block"] = section_block(section, language, version, index)


def section_visible(section):
	"""A catalog section with nothing to show is omitted from the public page."""
	kind = section.get("component_type")
	block = section.get("block") or {}
	if kind == "product_carousel":
		return bool(block.get("products"))
	if kind == "product_tabs":
		return bool(block.get("tabs"))
	if kind == "category_strip":
		return bool(block.get("tiles"))
	if kind == "brand_strip":
		return bool(block.get("brands"))
	if kind == "promo_banner_grid":
		return bool(block.get("banners"))
	return True


def department_menu(departments, language, version=None):
	names = []
	for row in departments or []:
		name = _text(row.get("item_group"), language)
		if name:
			names.append(name)
	key = _cache_key("menu", version, language, names)
	return _remember(key, lambda: _build_menu(departments or [], language), version is not None)


def section_block(section, language, version=None, index=0):
	kind = section.get("component_type")
	fields = section.get("fields") or {}
	marker = {"index": index, "fields": fields}
	if kind == "product_carousel":
		return _cached_section(version, language, marker, kind, lambda: _carousel_block(fields, language))
	if kind == "product_tabs":
		return _cached_section(version, language, marker, kind, lambda: _tabs_block(fields, language))
	if kind == "category_strip":
		return _cached_section(version, language, marker, kind, lambda: _category_block(fields, language))
	if kind == "brand_strip":
		return _cached_section(version, language, marker, kind, lambda: _brand_block(fields, language))
	if kind == "promo_banner_grid":
		return {"banners": _banners(fields, language)}
	if kind == "hero":
		return {"slides": _slides(fields, language)}
	return {}


def _cached_section(version, language, index, kind, builder):
	key = _cache_key(kind, version, language, index)
	return _remember(key, builder, version is not None)


def _build_menu(departments, language):
	menu = []
	for row in departments:
		name = _text(row.get("item_group"), language)
		if not name or not frappe.db.exists("Item Group", name):
			continue
		image = row.get("featured_image") if isinstance(row.get("featured_image"), dict) else {}
		link = _text(row.get("featured_link"), language)
		menu.append(
			{
				"id": row.get("row_key") or name,
				"name": name,
				"href": _shop({"item_group": name}),
				"featured": {
					"src": _image(image, language),
					"alt": _alt(image, language),
					"href": link,
				},
				"columns": _columns(name),
				"brands": _department_brands(name),
			}
		)
	return menu


def _columns(department):
	children = frappe.get_all(
		"Item Group",
		filters={"parent_item_group": department},
		fields=["name"],
		order_by="name asc",
		limit_page_length=COLUMN_LIMIT,
	)
	columns = []
	for child in children:
		total = frappe.db.count("Item Group", {"parent_item_group": child.name})
		links = frappe.get_all(
			"Item Group",
			filters={"parent_item_group": child.name},
			pluck="name",
			order_by="name asc",
			limit_page_length=LINK_LIMIT,
		)
		columns.append(
			{
				"name": child.name,
				"href": _shop({"item_group": child.name}),
				"links": [{"name": link, "href": _shop({"item_group": link})} for link in links],
				"view_all": _shop({"item_group": child.name}) if total > LINK_LIMIT else "",
			}
		)
	return columns


def _department_brands(department):
	groups = _descendant_groups(department)
	if not groups:
		return []
	from market_place.storefront import _listed_filters

	rows = frappe.get_all(
		"Item",
		filters={**_listed_filters(), "item_group": ["in", groups], "brand": ["!=", ""]},
		fields=["brand"],
		distinct=True,
		order_by="brand asc",
		limit_page_length=BRAND_LIMIT,
	)
	brands = []
	for row in rows:
		if not row.brand or not frappe.db.exists("Brand", row.brand):
			continue
		brands.append(
			{
				"name": row.brand,
				"image": frappe.db.get_value("Brand", row.brand, "image") or "",
				"href": _shop({"brand": row.brand}),
			}
		)
	return brands


def _descendant_groups(name):
	bounds = frappe.db.get_value("Item Group", name, ["lft", "rgt"], as_dict=True)
	if not bounds or bounds.lft is None or bounds.rgt is None:
		return [name] if frappe.db.exists("Item Group", name) else []
	return frappe.get_all(
		"Item Group",
		filters={"lft": [">=", bounds.lft], "rgt": ["<=", bounds.rgt]},
		pluck="name",
	)


def _carousel_block(fields, language):
	from market_place.storefront import find_products, get_product

	source = _text(fields.get("source"), "ar") or "newest"
	limit = _choice(fields.get("limit"), (6, 8, 10, 12), 8)
	if source == "manual":
		products = []
		for row in fields.get("products") or []:
			code = _text(row.get("product"), "ar")
			if not code:
				continue
			product = get_product(code)
			if product:
				products.append(product)
			if len(products) >= limit:
				break
	else:
		result = find_products(
			item_group=_text(fields.get("item_group"), "ar") if source == "by_item_group" else None,
			pet_type=_text(fields.get("pet_type"), "ar") if source == "by_pet_type" else None,
			sort="newest",
			page=1,
		)
		products = (result.get("items") or [])[:limit]
	return {"products": products, "see_all": _see_all(fields, language, source)}


def _tabs_block(fields, language):
	from market_place.storefront import _listed_filters, find_products

	limit = _choice(fields.get("limit"), (6, 8, 10), 8)
	tabs = []
	for index, row in enumerate(fields.get("tabs") or []):
		group = _text(row.get("item_group"), "ar")
		label = _text(row.get("tab_label"), language)
		if not group or not label or not frappe.db.exists("Item Group", group):
			continue
		filters = _listed_filters()
		filters["item_group"] = group
		if not frappe.db.count("Item", filters):
			continue
		products = []
		if not tabs:
			products = (find_products(item_group=group, sort="newest", page=1).get("items") or [])[:limit]
		tabs.append(
			{
				"id": row.get("row_key") or f"tab-{index}",
				"label": label,
				"group": group,
				"limit": limit,
				"products": products,
			}
		)
	return {"tabs": tabs}


def _category_block(fields, language):
	tiles = []
	for row in fields.get("categories") or []:
		name = _text(row.get("item_group"), "ar")
		if not name or not frappe.db.exists("Item Group", name):
			continue
		override = row.get("image_override") if isinstance(row.get("image_override"), dict) else {}
		image = _image(override, language) or frappe.db.get_value("Item Group", name, "image") or ""
		tiles.append(
			{
				"name": name,
				"image": image,
				"alt": _alt(override, language) or name,
				"href": _shop({"item_group": name}),
				"letter": name[:1],
			}
		)
	return {"tiles": tiles, "shape": _text(fields.get("shape"), "ar") or "circle"}


def _brand_block(fields, language):
	del language
	brands = []
	for row in fields.get("brands") or []:
		name = _text(row.get("brand"), "ar")
		if not name or not frappe.db.exists("Brand", name):
			continue
		brands.append(
			{
				"name": name,
				"image": frappe.db.get_value("Brand", name, "image") or "",
				"href": _shop({"brand": name}),
			}
		)
	return {"brands": brands}


def _banners(fields, language):
	banners = []
	for row in fields.get("banners") or []:
		image = row.get("image") if isinstance(row.get("image"), dict) else {}
		src = _image(image, language)
		link = _text(row.get("link"), language)
		if not src or not link:
			continue
		banners.append({"src": src, "alt": _alt(image, language), "href": link})
	return banners


def _slides(fields, language):
	slides = []
	for row in fields.get("slides") or []:
		image = row.get("image_desktop") if isinstance(row.get("image_desktop"), dict) else {}
		mobile = row.get("image_mobile") if isinstance(row.get("image_mobile"), dict) else {}
		src = _image(image, language)
		if not src:
			continue
		slides.append(
			{
				"src": src,
				"mobile": _image(mobile, language) or src,
				"alt": _alt(image, language),
				"href": _text(row.get("link"), language),
				"headline": _text(row.get("headline"), language),
				"subtext": _text(row.get("subtext"), language),
				"button": _text(row.get("button_label"), language),
			}
		)
	return slides


def _see_all(fields, language, source):
	link = _text(fields.get("see_all_link"), language)
	if link:
		return link
	if source == "by_item_group" and _text(fields.get("item_group"), "ar"):
		return _shop({"item_group": _text(fields.get("item_group"), "ar")})
	if source == "by_pet_type" and _text(fields.get("pet_type"), "ar"):
		return _shop({"pet_type": _text(fields.get("pet_type"), "ar")})
	return "/shop"


def _shop(query):
	parts = [f"{key}={quote(str(value))}" for key, value in query.items() if value]
	return "/shop" + (("?" + "&".join(parts)) if parts else "")


def _text(field, language):
	if not isinstance(field, dict):
		return ""
	return str(field.get(language) or field.get("ar") or "").strip()


def _image(field, language):
	if not isinstance(field, dict):
		return ""
	return str(field.get(language) or field.get("ar") or "").strip()


def _alt(field, language):
	if not isinstance(field, dict):
		return ""
	return str(field.get(f"alt_{language}") or field.get("alt_ar") or "").strip()


def _choice(field, allowed, default):
	number = cint(_text(field, "ar") or default)
	return number if number in allowed else default


def _cache_key(kind, version, language, marker):
	digest = hashlib.sha256(json.dumps(marker, default=str, sort_keys=True).encode()).hexdigest()[:16]
	return f"market_place:block:{version}:{language}:{kind}:{digest}"


def _remember(key, builder, enabled):
	if not enabled:
		return builder()
	cached = frappe.cache().get_value(key, expires=True)
	if cached is not None:
		return cached
	value = builder()
	frappe.cache().set_value(key, value, expires_in_sec=BLOCK_TTL)
	return value
