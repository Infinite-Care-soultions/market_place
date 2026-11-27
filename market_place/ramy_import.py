# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Import the Ramy shop catalog (Ramy-site/*.xlsx) and point the storefront at it.

    bench --site 123pets.localhost execute market_place.ramy_import.import_items --kwargs "{'limit': 30}"
    bench --site 123pets.localhost execute market_place.ramy_import.import_items
    bench --site 123pets.localhost execute market_place.ramy_import.setup_storefront

Decisions (from the shop owner):
- Items are listed without prices. Checkout stays refused until a Price List rate exists.
- Stock items start with zero stock. Services are non-stock items.
- Live animals and two misfiled rows are imported but not listed (V1 excludes live animals).
- The 27 demo products, demo groups, and demo brands are removed.

`import_items` can run again: existing Item codes are updated, not duplicated.
"""

import re
from collections import Counter
from pathlib import Path

import frappe
from frappe.utils import cint

SOURCE = Path(__file__).resolve().parents[1] / "Ramy-site" / "Item.xlsx"
UNLISTED_GROUPS = {"كلاب حيه", "All Item Groups", "Asset"}
NON_STOCK_GROUPS = {"Services"}
FALLBACK_GROUP = "Products"
UOM_FIX = {"1/2 KG": "Nos", "5 cm": "Nos"}
PET_TYPES = {
	"dog": "Dog",
	"cat": "Cat",
	"bird": "Bird",
	"brids": "Bird",
	"fish": "Fish",
	"hamster": "Small Animal",
	"turtle": "Other",
	"horse": "Other",
}
COMMIT_EVERY = 200


def read_rows(path=None):
	import openpyxl

	workbook = openpyxl.load_workbook(Path(path or SOURCE), read_only=True, data_only=True)
	rows = list(workbook.worksheets[0].iter_rows(values_only=True))
	header = [str(cell or "").strip() for cell in rows[0]]
	result = []
	for raw in rows[1:]:
		row = {header[i]: _clean(raw[i]) for i in range(min(len(header), len(raw)))}
		if row.get("Item Code"):
			result.append(row)
	return result


def import_items(path=None, limit=None):
	frappe.set_user("Administrator")
	rows = read_rows(path)
	if limit:
		rows = rows[: cint(limit)]
	brands = _brand_names(rows)
	created = updated = 0
	for index, row in enumerate(rows, start=1):
		group = row.get("Item Group") or FALLBACK_GROUP
		if group != "All Item Groups":
			_ensure_group(group)
		else:
			group = FALLBACK_GROUP
			_ensure_group(group)
		brand = brands.get(_brand_key(row))
		if brand and not frappe.db.exists("Brand", brand):
			frappe.get_doc({"doctype": "Brand", "brand": brand}).insert(ignore_permissions=True)
		values = _item_values(row, group, brand)
		code = row["Item Code"]
		if frappe.db.exists("Item", code):
			frappe.db.set_value("Item", code, values)
			updated += 1
		else:
			doc = frappe.get_doc({"doctype": "Item", "item_code": code, **values})
			barcode = row.get("codebar")
			if barcode and not frappe.db.exists("Item Barcode", {"barcode": barcode}):
				doc.append("barcodes", {"barcode": barcode})
			doc.insert(ignore_permissions=True)
			created += 1
		if index % COMMIT_EVERY == 0:
			frappe.db.commit()
			print(f"{index}/{len(rows)}")
	frappe.db.commit()
	return {"rows": len(rows), "created": created, "updated": updated, "brands": len(set(brands.values()))}


def _item_values(row, group, brand):
	english = row.get("Item Name") or row["Item Code"]
	arabic = row.get("Arabic Name")
	description = english
	extra = row.get("Description")
	if extra and extra != english:
		description = f"{english}\n{extra}"
	uom = UOM_FIX.get(row.get("Default Unit of Measure"), row.get("Default Unit of Measure") or "Nos")
	if not frappe.db.exists("UOM", uom):
		uom = "Nos"
	family = (row.get("Family") or "").strip().lower()
	listed = group not in UNLISTED_GROUPS and row.get("Item Group") not in UNLISTED_GROUPS
	return {
		"item_name": (arabic or english)[:140],
		"item_group": group,
		"stock_uom": uom,
		"description": description,
		"brand": brand,
		"is_stock_item": 0 if group in NON_STOCK_GROUPS else 1,
		"include_item_in_manufacturing": 0,
		"is_sales_item": 1,
		"disabled": 0,
		"show_on_website": 1 if listed else 0,
		"pet_type": PET_TYPES.get(family, ""),
	}


def _brand_key(row):
	return _norm(row.get("Brand") or row.get("Brand Name") or "")


def _brand_names(rows):
	"""Merge spellings that differ only by case or spacing. Keep the most common spelling."""
	spellings = {}
	for row in rows:
		raw = row.get("Brand") or row.get("Brand Name")
		if raw:
			spellings.setdefault(_norm(raw), Counter())[" ".join(str(raw).split())] += 1
	return {key: counter.most_common(1)[0][0][:140] for key, counter in spellings.items()}


def _norm(value):
	return " ".join(str(value or "").split()).lower()


def _clean(value):
	if value is None:
		return None
	text = re.sub(r"\s+", " ", str(value)).strip()
	return text or None


def _ensure_group(name):
	if frappe.db.exists("Item Group", name):
		return
	frappe.get_doc(
		{"doctype": "Item Group", "item_group_name": name, "parent_item_group": "All Item Groups", "is_group": 0}
	).insert(ignore_permissions=True)


# storefront

DEPARTMENTS = (
	("Food", "طعام", "Food"),
	("Treats , Chews & Bones", "مكافآت وعظام", "Treats and chews"),
	("Accessories", "إكسسوارات", "Accessories"),
	("Litter & Litter box", "رمل وصناديق", "Litter"),
	("Grooming & Grooming Tools", "العناية والجرومينج", "Grooming"),
	("Pharmacy", "الصيدلية", "Pharmacy"),
	("Flea & Tick", "البراغيث والقراد", "Flea and tick"),
	("Toys", "ألعاب", "Toys"),
)


def setup_storefront():
	"""Point the home page, header, and footer at the real catalog, remove the demo, then publish."""
	from market_place.demo_storefront import ART, BANNER, HERO, _icon, _scene, _store
	from market_place.install import _image_row, _insert_section, _link_row, _select_row, _text_row
	from market_place.publish import publish

	frappe.set_user("Administrator")
	listed = {"show_on_website": 1, "disabled": 0}
	groups = [name for name, _ar, _en in DEPARTMENTS if frappe.db.count("Item", {**listed, "item_group": name})]
	if frappe.db.count("Item", {**listed, "item_group": "Supplies"}):
		groups.append("Supplies")
	if frappe.db.count("Item", {**listed, "item_group": "Services"}):
		groups.append("Services")
	top_brands = [
		row.brand
		for row in frappe.get_all(
			"Item",
			filters={**listed, "brand": ["is", "set"], "item_code": ["not like", "DMO-%"]},
			fields=["brand", "count(name) as total"],
			group_by="brand",
			order_by="total desc",
			limit=12,
		)
	]

	# Reuse the original demo artwork for the hero and banners.
	ART["hero"] = [
		(_store(f"demo-hero-{i}", _scene(1600, 500, a, b, m)), _store(f"demo-hero-{i}-mobile", _scene(800, 800, a, b, m)))
		for i, (a, b, m) in enumerate(HERO, start=1)
	]
	ART["banner"] = [_store(f"demo-banner-{i}", _scene(1200, 500, a, b, m)) for i, (a, b, m) in enumerate(BANNER, start=1)]
	colours = ("#F6D5B8", "#D7E8F5", "#E3F1D4", "#D4F0EE", "#EFE0F3")
	motifs = ("bowl", "bone", "yarn", "paws", "fish")
	for index, group in enumerate(groups):
		if not frappe.db.get_value("Item Group", group, "image"):
			url = _store(f"ramy-group-{index}", _icon(colours[index % len(colours)], motifs[index % len(motifs)]))
			frappe.db.set_value("Item Group", group, "image", url)

	def links(field_key, url, row_key=""):
		return [_link_row(field_key, "ar", url, row_key), _link_row(field_key, "en", url, row_key)]

	def shop(group):
		return "/shop?item_group=" + group.replace(" ", "+").replace("&", "%26")

	for name in frappe.get_all("Component Instance", filters={"page": "home", "is_global": 0}, pluck="name"):
		frappe.delete_doc("Component Instance", name, ignore_permissions=True, force=1)

	hero = [
		_text_row("title", "ar", "كل ما يحتاجه حيوانك الأليف"),
		_text_row("title", "en", "Everything your pet needs"),
		_select_row("autoplay", "on"),
		_select_row("interval_seconds", "6"),
		_select_row("show_dots", "yes"),
		_select_row("show_arrows", "yes"),
	]
	slides = (
		("أكثر من 4000 منتج لحيوانك", "Over 4,000 products for your pet", "تسوق الآن", "Shop now", "/shop"),
		("طعام القطط والكلاب من أشهر العلامات", "Cat and dog food from top brands", "اكتشف", "Discover", shop("Food")),
		("الصيدلية البيطرية ومنتجات العناية", "Pet pharmacy and care products", "تصفح", "Browse", shop("Pharmacy")),
	)
	for index, (ar, en, button_ar, button_en, link) in enumerate(slides, start=1):
		key = f"slide-{index}"
		desktop, mobile = ART["hero"][index - 1]
		hero += [
			_image_row("slides.image_desktop", "ar", desktop, ar, key),
			_image_row("slides.image_desktop", "en", desktop, en, key),
			_image_row("slides.image_mobile", "ar", mobile, ar, key),
			_image_row("slides.image_mobile", "en", mobile, en, key),
			_text_row("slides.headline", "ar", ar[:60], key),
			_text_row("slides.headline", "en", en[:60], key),
			_text_row("slides.button_label", "ar", button_ar, key),
			_text_row("slides.button_label", "en", button_en, key),
			*links("slides.link", link, key),
		]
	_insert_section("home", "hero", 1, hero)

	from market_place.demo_storefront import _badges

	_insert_section("home", "features_row", 2, _badges())
	categories = [_text_row("title", "ar", "تسوق حسب القسم"), _text_row("title", "en", "Shop by category"), _select_row("shape", "circle")]
	categories += [_select_row("categories.item_group", group, f"cat-{i}") for i, group in enumerate(groups, start=1)]
	_insert_section("home", "category_strip", 3, categories)
	_insert_section(
		"home",
		"product_carousel",
		4,
		[_text_row("title", "ar", "وصل حديثاً"), _text_row("title", "en", "New arrivals"), _select_row("source", "newest"), _select_row("limit", "12")],
	)
	banners = [_select_row("layout", "two_equal")]
	for index, (ar, en, link) in enumerate(
		(("مستلزمات الكلاب", "Dog supplies", "/shop?pet_type=Dog"), ("مستلزمات القطط", "Cat supplies", "/shop?pet_type=Cat")), start=1
	):
		key = f"banner-{index}"
		banners += [
			_image_row("banners.image", "ar", ART["banner"][index - 1], ar, key),
			_image_row("banners.image", "en", ART["banner"][index - 1], en, key),
			*links("banners.link", link, key),
		]
	_insert_section("home", "promo_banner_grid", 5, banners)
	tabs = [_text_row("title", "ar", "أفضل العروض لك"), _text_row("title", "en", "Best picks for you"), _select_row("limit", "10")]
	for index, (group, ar, en) in enumerate([d for d in DEPARTMENTS if d[0] in groups][:4], start=1):
		key = f"tab-{index}"
		tabs += [_text_row("tabs.tab_label", "ar", ar, key), _text_row("tabs.tab_label", "en", en, key), _select_row("tabs.item_group", group, key)]
	_insert_section("home", "product_tabs", 6, tabs)
	_insert_section(
		"home",
		"product_carousel",
		7,
		[
			_text_row("title", "ar", "كل ما تحتاجه قطتك"),
			_text_row("title", "en", "Everything for your cat"),
			_select_row("source", "by_pet_type"),
			_select_row("pet_type", "Cat"),
			_select_row("limit", "12"),
		],
	)
	_insert_section(
		"home",
		"product_carousel",
		8,
		[
			_text_row("title", "ar", "كل ما يحتاجه كلبك"),
			_text_row("title", "en", "Everything for your dog"),
			_select_row("source", "by_pet_type"),
			_select_row("pet_type", "Dog"),
			_select_row("limit", "12"),
		],
	)
	if len(top_brands) >= 3:
		brand_rows = [_text_row("title", "ar", "أشهر العلامات التجارية"), _text_row("title", "en", "Top brands")]
		brand_rows += [_select_row("brands.brand", brand, f"brand-{i}") for i, brand in enumerate(top_brands, start=1)]
		_insert_section("home", "brand_strip", 9, brand_rows)

	_header(groups, links, shop, ART)
	_footer(links, shop)
	remove_demo()
	frappe.db.commit()
	publication = publish()
	frappe.db.commit()
	return {"version": publication.version, "departments": groups[:8], "brands": top_brands}


def _header(groups, links, shop, art):
	from market_place.install import _image_row, _select_row, _text_row

	theme = frappe.get_doc("Site Theme")
	rows = [
		_text_row("title", "ar", theme.shop_name_ar or "متجر الحيوانات"),
		_text_row("title", "en", theme.shop_name_en or "Pet Shop"),
		_text_row("announcement_text", "ar", "توصيل لكل محافظات مصر — اختر محافظتك لمعرفة رسوم الشحن"),
		_text_row("announcement_text", "en", "Delivery across Egypt — pick your governorate to see the shipping fee"),
		*links("announcement_link", "/shop"),
		_text_row("search_placeholder", "ar", "ابحث بالاسم أو العلامة التجارية…"),
		_text_row("search_placeholder", "en", "Search by name or brand…"),
		_select_row("show_delivery_location", "yes"),
	]
	labels = {name: (ar, en) for name, ar, en in DEPARTMENTS}
	for index, group in enumerate([g for g in groups if g in labels][:8], start=1):
		key = f"dept-{index}"
		ar, en = labels[group]
		banner = art["banner"][index % 2]
		rows += [
			_select_row("departments.item_group", group, key),
			_image_row("departments.featured_image", "ar", banner, ar, key),
			_image_row("departments.featured_image", "en", banner, en, key),
			*links("departments.featured_link", shop(group), key),
		]
	_replace_global("header", rows)


def _footer(links, shop):
	from market_place.demo_storefront import _footer as demo_footer
	from market_place.install import _text_row

	demo_footer()
	footer = frappe.get_doc("Component Instance", {"component_type": "footer", "is_global": 1})
	keep = [row.as_dict() for row in footer.contents if not (row.field_key or "").startswith(("popular_searches.", "col1_"))]
	rows = [{key: row.get(key) for key in ("field_key", "row_key", "language", "text_value", "rich_value", "image_value", "image_alt_text", "link_value", "select_value", "sort_order")} for row in keep]
	rows += [_text_row("col1_title", "ar", "تسوق"), _text_row("col1_title", "en", "Shop")]
	for index, (group, ar, en) in enumerate([d for d in DEPARTMENTS][:6], start=1):
		key = f"c1-{index}"
		rows += [_text_row("col1_links.label", "ar", ar, key), _text_row("col1_links.label", "en", en, key), *links("col1_links.link", shop(group), key)]
	searches = (
		("رويال كانين", "Royal Canin", "/shop?q=Royal+Canin"),
		("طعام القطط", "Cat food", "/shop?item_group=Food&pet_type=Cat"),
		("طعام الكلاب", "Dog food", "/shop?item_group=Food&pet_type=Dog"),
		("رمل القطط", "Cat litter", shop("Litter & Litter box")),
		("أطواق", "Collars", "/shop?q=collar"),
		("شامبو", "Shampoo", "/shop?q=shampoo"),
	)
	for index, (ar, en, link) in enumerate(searches, start=1):
		key = f"ps-{index}"
		rows += [_text_row("popular_searches.label", "ar", ar, key), _text_row("popular_searches.label", "en", en, key), *links("popular_searches.link", link, key)]
	_replace_global("footer", rows)


def _replace_global(kind, rows):
	from market_place.demo_storefront import _replace_global as replace

	replace(kind, rows)


def remove_demo():
	"""Delete the DMO-* products (cancelling their opening stock), the demo groups, and the demo brands."""
	from market_place.demo_storefront import BRANDS, DEPARTMENTS as DEMO_DEPARTMENTS

	codes = frappe.get_all("Item", filters={"item_code": ["like", "DMO-%"]}, pluck="name")
	if codes:
		entries = set(frappe.get_all("Stock Entry Detail", filters={"item_code": ["in", codes]}, pluck="parent"))
		for name in entries:
			entry = frappe.get_doc("Stock Entry", name)
			if entry.docstatus == 1:
				entry.flags.ignore_permissions = True
				entry.cancel()
			frappe.delete_doc("Stock Entry", name, ignore_permissions=True, force=1)
		for code in codes:
			image = frappe.db.get_value("Item", code, "image")
			for price in frappe.get_all("Item Price", filters={"item_code": code}, pluck="name"):
				frappe.delete_doc("Item Price", price, ignore_permissions=True, force=1)
			frappe.delete_doc("Item", code, ignore_permissions=True, force=1)
			if image:
				for file in frappe.get_all("File", filters={"file_url": image}, pluck="name"):
					frappe.delete_doc("File", file, ignore_permissions=True, force=1)
	for _ar, _en, _colour, children in DEMO_DEPARTMENTS:
		for leaf, _leaf_en in children:
			if frappe.db.exists("Item Group", leaf) and not frappe.db.count("Item", {"item_group": leaf}):
				frappe.delete_doc("Item Group", leaf, ignore_permissions=True, force=1)
	for department, _en, _colour, _children in DEMO_DEPARTMENTS:
		if frappe.db.exists("Item Group", department) and not frappe.db.count("Item Group", {"parent_item_group": department}):
			frappe.delete_doc("Item Group", department, ignore_permissions=True, force=1)
	for brand in BRANDS:
		if frappe.db.exists("Brand", brand) and not frappe.db.count("Item", {"brand": brand}):
			frappe.delete_doc("Brand", brand, ignore_permissions=True, force=1)
	return {"items": len(codes)}
