# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe.permissions import setup_custom_perms

ROLE = "Shop Builder Manager"

PAGES = (
	{
		"page_key": "home",
		"route": "/",
		"enabled": 1,
		"seo_title_ar": "الرئيسية",
		"seo_title_en": "Home",
		"seo_description_ar": "متجر الحيوانات الأليفة",
		"seo_description_en": "Pet shop",
	},
	{
		"page_key": "shop",
		"route": "/shop",
		"enabled": 1,
		"seo_title_ar": "المتجر",
		"seo_title_en": "Shop",
		"seo_description_ar": "تسوق منتجات الحيوانات",
		"seo_description_en": "Shop pet products",
	},
	{
		"page_key": "about",
		"route": "/about",
		"enabled": 1,
		"seo_title_ar": "من نحن",
		"seo_title_en": "About us",
		"seo_description_ar": "قصة المتجر",
		"seo_description_en": "Our story",
	},
	{
		"page_key": "terms",
		"route": "/terms",
		"enabled": 1,
		"seo_title_ar": "الشروط والأحكام",
		"seo_title_en": "Terms and conditions",
		"seo_description_ar": "شروط الاستخدام",
		"seo_description_en": "Terms of use",
	},
)

SECTIONS = (
	("home", "hero", "title", "text", "أهلاً بكم في متجر الحيوانات", "Welcome to the pet shop"),
	("shop", "product_grid", "title", "text", "منتجاتنا", "Our products"),
	("about", "rich_text", "body", "rich", "<p>نحب الحيوانات ونختار منتجاتها بعناية.</p>", "<p>We care for pets and choose their products carefully.</p>"),
	("terms", "rich_text", "body", "rich", "<p>باستخدام المتجر فإنك توافق على هذه الشروط.</p>", "<p>Using the shop means you accept these terms.</p>"),
)


def before_migrate():
	ensure_role()


def after_install():
	ensure_role()
	seed()
	ensure_sales_order_permissions()


def after_migrate():
	ensure_role()
	seed()
	ensure_sales_order_permissions()


def after_uninstall():
	for name in frappe.get_all("Custom Field", filters={"module": "Market Place"}, pluck="name"):
		frappe.delete_doc("Custom Field", name, ignore_missing=True, force=True)


def ensure_role():
	if frappe.db.exists("Role", ROLE):
		return
	frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(ignore_permissions=True)


def seed():
	"""Create owner-editable defaults only when they are missing."""
	if not frappe.db.exists("DocType", "Site Theme"):
		return
	_seed_theme()
	_seed_pages()
	_seed_global("header", "title", "text", "متجر الحيوانات", "Pet Shop")
	_seed_global("footer", "note", "text", "جميع الحقوق محفوظة", "All rights reserved")
	_seed_home_layout()
	for page_key, component_type, field_key, value_type, arabic, english in SECTIONS:
		_seed_section(page_key, component_type, field_key, value_type, arabic, english)
	_seed_shop_settings()


def ensure_sales_order_permissions():
	"""Copy standard Sales Order permissions before adding the shop role.

	A partial Custom DocPerm set would hide every other role from Sales Order.
	"""
	if not frappe.db.exists("DocType", "Sales Order"):
		return
	roles = set(frappe.get_all("Custom DocPerm", filters={"parent": "Sales Order"}, pluck="role"))
	if roles == {ROLE}:
		frappe.db.delete("Custom DocPerm", {"parent": "Sales Order"})
	setup_custom_perms("Sales Order")
	name = frappe.db.get_value(
		"Custom DocPerm",
		{"parent": "Sales Order", "role": ROLE, "permlevel": 0, "if_owner": 0},
		"name",
	)
	if name:
		doc = frappe.get_doc("Custom DocPerm", name)
	else:
		doc = frappe.new_doc("Custom DocPerm")
		doc.update(
			{
				"parent": "Sales Order",
				"parenttype": "DocType",
				"parentfield": "permissions",
				"role": ROLE,
				"permlevel": 0,
			}
		)
	doc.read = 1
	doc.write = 0
	doc.create = 0
	doc.delete = 0
	doc.submit = 1
	doc.cancel = 1
	doc.save(ignore_permissions=True)


SEED_THEME = {
	"shop_name_ar": "متجر الحيوانات",
	"shop_name_en": "Pet Shop",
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
	"default_language": "ar",
	"english_enabled": 1,
}


def _seed_theme():
	# Singles report as existing before the first save.
	if frappe.db.get_single_value("Site Theme", "shop_name_ar"):
		return
	frappe.get_doc({"doctype": "Site Theme", **SEED_THEME}).insert(ignore_permissions=True)


def _seed_pages():
	for page in PAGES:
		if frappe.db.exists("Site Page", page["page_key"]):
			continue
		frappe.get_doc({"doctype": "Site Page", **page}).insert(ignore_permissions=True)


def _seed_global(component_type, field_key, value_type, arabic, english):
	if frappe.db.exists("Component Instance", {"component_type": component_type, "is_global": 1}):
		return
	doc = frappe.get_doc(
		{
			"doctype": "Component Instance",
			"component_type": component_type,
			"is_global": 1,
			"sort_order": 0,
			"hidden": 0,
			"padding_size": "Medium",
		}
	)
	_append_bilingual(doc, field_key, value_type, arabic, english)
	if component_type == "header":
		_append_bilingual(doc, "announcement_text", "text", arabic, english)
		_append_bilingual(doc, "search_placeholder", "text", "ابحث عن منتج", "Search products")
		group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or frappe.db.get_value(
			"Item Group", {}, "name"
		)
		if group:
			doc.append(
				"contents",
				{
					"field_key": "departments.item_group",
					"row_key": "dept-1",
					"language": "ar",
					"select_value": group,
				},
			)
	doc.insert(ignore_permissions=True)


def _seed_home_layout():
	"""Seed the marketplace home once. A site that already has a home section is left alone."""
	if frappe.db.exists("Component Instance", {"page": "home"}):
		return
	groups = [_ensure_item_group(name) for name in ("كلاب", "قطط", "طيور", "أسماك", "حيوانات صغيرة")]
	brands = [_ensure_brand(name) for name in ("Paw Pantry", "Nile Nest", "Soft Paw")]
	_insert_section("home", "hero", 1, _hero_rows())
	_insert_section("home", "features_row", 2, _badge_rows())
	_insert_section("home", "category_strip", 3, _category_rows(groups))
	_insert_section("home", "product_carousel", 4, _carousel_rows())
	_insert_section("home", "promo_banner_grid", 5, _banner_rows())
	_insert_section("home", "product_tabs", 6, _tab_rows(groups[:2]))
	_insert_section("home", "brand_strip", 7, _brand_rows(brands))


def _ensure_item_group(name):
	if frappe.db.exists("Item Group", name):
		return name
	frappe.get_doc(
		{
			"doctype": "Item Group",
			"item_group_name": name,
			"parent_item_group": "All Item Groups",
			"is_group": 0,
		}
	).insert(ignore_permissions=True)
	return name


def _ensure_brand(name):
	if frappe.db.exists("Brand", name):
		return name
	frappe.get_doc({"doctype": "Brand", "brand": name}).insert(ignore_permissions=True)
	return name


def _insert_section(page, component_type, sort_order, rows):
	doc = frappe.get_doc(
		{
			"doctype": "Component Instance",
			"component_type": component_type,
			"page": page,
			"is_global": 0,
			"sort_order": sort_order,
			"hidden": 0,
			"padding_size": "Medium",
			"contents": rows,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _hero_rows():
	rows = [
		_text_row("title", "ar", "أهلاً بكم في متجر الحيوانات"),
		_text_row("title", "en", "Welcome to the pet shop"),
		_select_row("autoplay", "off"),
		_select_row("interval_seconds", "6"),
		_select_row("show_dots", "yes"),
		_select_row("show_arrows", "yes"),
	]
	slides = (
		("slide-1", "hero-1.webp", "كل ما يحتاجه حيوانك", "Everything your pet needs"),
		("slide-2", "hero-2.webp", "وصل حديثاً", "Just arrived"),
		("slide-3", "hero-3.webp", "اختيارات العناية", "Care picks"),
	)
	for row_key, filename, arabic, english in slides:
		url = f"/assets/market_place/placeholders/{filename}"
		rows.extend(
			[
				_image_row("slides.image_desktop", "ar", url, arabic, row_key),
				_image_row("slides.image_desktop", "en", url, english, row_key),
				_text_row("slides.headline", "ar", arabic, row_key),
				_text_row("slides.headline", "en", english, row_key),
				_link_row("slides.link", "ar", "/shop", row_key),
				_text_row("slides.button_label", "ar", "تسوق", row_key),
				_text_row("slides.button_label", "en", "Shop", row_key),
			]
		)
	return rows


def _badge_rows():
	rows = [
		_text_row("title", "ar", "لماذا تتسوق معنا"),
		_text_row("title", "en", "Why shop with us"),
	]
	badges = (
		("badge-1", "delivery", "توصيل سريع", "Fast delivery", "نجهز طلبك بعناية", "We pack every order with care"),
		("badge-2", "returns", "إرجاع سهل", "Easy returns", "راجع سياسة المتجر", "See the shop policy"),
	)
	for row_key, icon, arabic, english, arabic_text, english_text in badges:
		rows.extend(
			[
				_select_row("badges.icon", icon, row_key),
				_text_row("badges.title", "ar", arabic, row_key),
				_text_row("badges.title", "en", english, row_key),
				_text_row("badges.text", "ar", arabic_text, row_key),
				_text_row("badges.text", "en", english_text, row_key),
			]
		)
	return rows


def _category_rows(groups):
	rows = [
		_text_row("title", "ar", "تسوق حسب الحيوان"),
		_text_row("title", "en", "Shop by pet"),
		_select_row("shape", "circle"),
	]
	for index, group in enumerate(groups, start=1):
		rows.append(_select_row("categories.item_group", group, f"cat-{index}"))
	return rows


def _carousel_rows():
	return [
		_text_row("title", "ar", "وصل حديثاً"),
		_text_row("title", "en", "New arrivals"),
		_select_row("source", "newest"),
		_select_row("limit", "8"),
	]


def _banner_rows():
	rows = [_select_row("layout", "two_equal")]
	for index, filename in enumerate(("banner-1.webp", "banner-2.webp"), start=1):
		url = f"/assets/market_place/placeholders/{filename}"
		row_key = f"banner-{index}"
		rows.extend(
			[
				_image_row("banners.image", "ar", url, "عرض العناية" if index == 1 else "عرض الطعام", row_key),
				_image_row("banners.image", "en", url, "Care offer" if index == 1 else "Food offer", row_key),
				_link_row("banners.link", "ar", "/shop", row_key),
			]
		)
	return rows


def _tab_rows(groups):
	rows = [
		_text_row("title", "ar", "مختارات لك"),
		_text_row("title", "en", "Picked for you"),
		_select_row("limit", "8"),
	]
	labels = (("للكلاب", "Dogs"), ("للقطط", "Cats"))
	for index, group in enumerate(groups):
		row_key = f"tab-{index + 1}"
		arabic, english = labels[index]
		rows.extend(
			[
				_text_row("tabs.tab_label", "ar", arabic, row_key),
				_text_row("tabs.tab_label", "en", english, row_key),
				_select_row("tabs.item_group", group, row_key),
			]
		)
	return rows


def _brand_rows(brands):
	rows = [
		_text_row("title", "ar", "علامات نحبها"),
		_text_row("title", "en", "Brands we like"),
	]
	for index, brand in enumerate(brands, start=1):
		rows.append(_select_row("brands.brand", brand, f"brand-{index}"))
	return rows


def _text_row(field_key, language, value, row_key=""):
	return {"field_key": field_key, "row_key": row_key, "language": language, "text_value": value, "sort_order": 1}


def _select_row(field_key, value, row_key=""):
	return {"field_key": field_key, "row_key": row_key, "language": "ar", "select_value": value, "sort_order": 1}


def _image_row(field_key, language, url, alt, row_key=""):
	return {
		"field_key": field_key,
		"row_key": row_key,
		"language": language,
		"image_value": url,
		"image_alt_text": alt,
		"sort_order": 1,
	}


def _link_row(field_key, language, url, row_key=""):
	return {"field_key": field_key, "row_key": row_key, "language": language, "link_value": url, "sort_order": 1}


def _seed_section(page_key, component_type, field_key, value_type, arabic, english):
	if frappe.db.exists("Component Instance", {"page": page_key, "component_type": component_type}):
		return
	doc = frappe.get_doc(
		{
			"doctype": "Component Instance",
			"component_type": component_type,
			"page": page_key,
			"is_global": 0,
			"sort_order": 1,
			"hidden": 0,
			"padding_size": "Medium",
		}
	)
	_append_bilingual(doc, field_key, value_type, arabic, english)
	doc.insert(ignore_permissions=True)


def _append_bilingual(doc, field_key, value_type, arabic, english):
	for language, value in (("ar", arabic), ("en", english)):
		row = {"field_key": field_key, "row_key": "", "language": language, "sort_order": 1}
		if value_type == "rich":
			row["rich_value"] = value
		else:
			row["text_value"] = value
		doc.append("contents", row)


def _seed_shop_settings():
	if frappe.db.get_single_value("Shop Settings", "order_confirmation_message_ar"):
		return
	fees = []
	for key in frappe.get_all("Governorate", pluck="name", order_by="name asc"):
		fees.append({"governorate": key, "fee": 0, "enabled": 0})
	frappe.get_doc(
		{
			"doctype": "Shop Settings",
			"guest_checkout_enabled": 1,
			"order_confirmation_message_ar": "تم استلام طلبك. سنتواصل معك لتأكيد التوصيل.",
			"order_confirmation_message_en": "We received your order and will call you to confirm delivery.",
			"free_shipping_threshold": 0,
			"delivery_lead_days": 0,
			"shipping_fees": fees,
		}
	).insert(ignore_permissions=True)
