# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Component field definitions for the storefront upgrade.

A product reference is an Item with show_on_website set. It is not a
Website Item document.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint

from market_place.phone import validate_contact_phone
from market_place.validation import ICONS, clean_rich_text, validate_link

REFERENCE_TYPES = ("item_group", "brand", "product", "icon")


def _text(key, label, required=False, max_length=120, repeatable=False):
	return {
		"key": key,
		"label": label,
		"value_type": "text",
		"required": required,
		"repeatable": repeatable,
		"translatable": True,
		"max_length": max_length,
	}


def _select(key, label, options, required=False):
	return {
		"key": key,
		"label": label,
		"value_type": "select",
		"required": required,
		"repeatable": False,
		"translatable": False,
		"select_options": list(options),
	}


def _link(key, label, required=False, https_only=False):
	return {
		"key": key,
		"label": label,
		"value_type": "link",
		"required": required,
		"repeatable": False,
		"translatable": True,
		"https_only": https_only,
	}


def _image(key, label, required=False):
	return {
		"key": key,
		"label": label,
		"value_type": "image",
		"required": required,
		"repeatable": False,
		"translatable": True,
	}


def _ref(key, label, value_type, required=False):
	return {
		"key": key,
		"label": label,
		"value_type": value_type,
		"required": required,
		"repeatable": False,
		"translatable": False,
	}


def _group(key, label, children, min_rows=0, max_rows=12, required=False):
	return {
		"key": key,
		"label": label,
		"value_type": "group",
		"required": required,
		"repeatable": True,
		"min_rows": min_rows,
		"max_rows": max_rows,
		"fields": children,
	}


SPECS = {
	"header": [
		_text("title", "Title", required=True, max_length=120),
		_text("announcement_text", "Announcement", max_length=120),
		_link("announcement_link", "Announcement link"),
		_text("search_placeholder", "Search placeholder", required=True, max_length=60),
		_select("show_delivery_location", "Show delivery location", ("yes", "no")),
		_group(
			"departments",
			"Departments",
			[
				_ref("item_group", "Item Group", "item_group", required=True),
				_image("featured_image", "Featured image"),
				_link("featured_link", "Featured link"),
			],
			min_rows=1,
			max_rows=8,
			required=True,
		),
	],
	"hero": [
		_text("title", "Title", required=True, max_length=120),
		_text("subtitle", "Subtitle", max_length=120),
		_image("image", "Image"),
		_link("button_link", "Button link"),
		_group(
			"slides",
			"Slides",
			[
				_image("image_desktop", "Desktop image", required=True),
				_image("image_mobile", "Mobile image"),
				_link("link", "Link"),
				_text("headline", "Headline", max_length=60),
				_text("subtext", "Subtext", max_length=120),
				_text("button_label", "Button label", max_length=24),
			],
			min_rows=1,
			max_rows=8,
			required=True,
		),
		_select("autoplay", "Autoplay", ("on", "off")),
		_select("interval_seconds", "Interval", ("4", "5", "6", "8", "10")),
		_select("show_dots", "Show dots", ("yes", "no")),
		_select("show_arrows", "Show arrows", ("yes", "no")),
	],
	"category_strip": [
		_text("title", "Title", max_length=60),
		_group(
			"categories",
			"Categories",
			[
				_ref("item_group", "Item Group", "item_group", required=True),
				_image("image_override", "Image"),
			],
			min_rows=3,
			max_rows=16,
			required=True,
		),
		_select("shape", "Shape", ("circle", "rounded")),
	],
	"product_carousel": [
		_text("title", "Title", required=True, max_length=60),
		_select("source", "Source", ("newest", "by_item_group", "by_pet_type", "manual"), required=True),
		_ref("item_group", "Item Group", "item_group"),
		_select("pet_type", "Pet type", ("Dog", "Cat", "Bird", "Fish", "Small Animal", "Other")),
		_group(
			"products",
			"Products",
			[_ref("product", "Product", "product", required=True)],
			min_rows=1,
			max_rows=12,
		),
		_select("limit", "Limit", ("6", "8", "10", "12")),
		_link("see_all_link", "See all link"),
	],
	"promo_banner_grid": [
		_select("layout", "Layout", ("two_equal", "three_equal", "one_wide_two_small"), required=True),
		_group(
			"banners",
			"Banners",
			[
				_image("image", "Image", required=True),
				_link("link", "Link", required=True),
			],
			min_rows=1,
			max_rows=6,
			required=True,
		),
	],
	"product_tabs": [
		_text("title", "Title", required=True, max_length=60),
		_group(
			"tabs",
			"Tabs",
			[
				_text("tab_label", "Tab label", required=True, max_length=24),
				_ref("item_group", "Item Group", "item_group", required=True),
			],
			min_rows=2,
			max_rows=6,
			required=True,
		),
		_select("limit", "Limit", ("6", "8", "10")),
	],
	"brand_strip": [
		_text("title", "Title", max_length=60),
		_group(
			"brands",
			"Brands",
			[_ref("brand", "Brand", "brand", required=True)],
			min_rows=3,
			max_rows=12,
			required=True,
		),
	],
	"features_row": [
		_text("title", "Title", required=True, max_length=60),
		_group(
			"badges",
			"Badges",
			[
				_ref("icon", "Icon", "icon", required=True),
				_text("title", "Title", required=True, max_length=30),
				_text("text", "Text", max_length=80),
			],
			min_rows=2,
			max_rows=5,
			required=True,
		),
	],
	"footer": [
		_text("note", "Note", required=True, max_length=120),
		_text("copyright_text", "Copyright", max_length=120),
		_text("col1_title", "Column 1 title", max_length=30),
		_text("col2_title", "Column 2 title", max_length=30),
		_text("col3_title", "Column 3 title", max_length=30),
		_text("col4_title", "Column 4 title", max_length=30),
		_group("col1_links", "Column 1 links", [_text("label", "Label", max_length=40), _link("link", "Link")], max_rows=8),
		_group("col2_links", "Column 2 links", [_text("label", "Label", max_length=40), _link("link", "Link")], max_rows=8),
		_group("col3_links", "Column 3 links", [_text("label", "Label", max_length=40), _link("link", "Link")], max_rows=8),
		_group("col4_links", "Column 4 links", [_text("label", "Label", max_length=40), _link("link", "Link")], max_rows=8),
		_group(
			"popular_searches",
			"Popular searches",
			[_text("label", "Label", max_length=40), _link("link", "Link")],
			max_rows=12,
		),
		{
			"key": "seo_text",
			"label": "SEO text",
			"value_type": "rich",
			"required": False,
			"repeatable": False,
			"translatable": True,
			"max_length": 2000,
		},
		{"key": "contact_phone", "label": "Phone", "value_type": "text", "required": False, "repeatable": False, "translatable": False, "max_length": 20, "format": "phone"},
		{"key": "contact_whatsapp", "label": "WhatsApp", "value_type": "text", "required": False, "repeatable": False, "translatable": False, "max_length": 20, "format": "phone"},
		{"key": "contact_email", "label": "Email", "value_type": "text", "required": False, "repeatable": False, "translatable": False, "max_length": 140, "format": "email"},
		_group(
			"social_links",
			"Social links",
			[
				_select("network", "Network", ("facebook", "instagram", "tiktok", "youtube", "x"), required=True),
				_link("link", "Link", required=True, https_only=True),
			],
			max_rows=5,
		),
	],
}

TYPE_META = {
	"header": ("Header", "market_place/templates/components/header.html", ""),
	"footer": ("Footer", "market_place/templates/components/footer.html", ""),
	"hero": ("Hero", "market_place/templates/components/hero.html", "home"),
	"category_strip": ("Category strip", "market_place/templates/components/category_strip.html", "home"),
	"product_carousel": ("Product carousel", "market_place/templates/components/product_carousel.html", "home,about"),
	"promo_banner_grid": ("Promo banners", "market_place/templates/components/promo_banner_grid.html", "home"),
	"product_tabs": ("Product tabs", "market_place/templates/components/product_tabs.html", "home"),
	"brand_strip": ("Brand strip", "market_place/templates/components/brand_strip.html", "home"),
	"features_row": ("Features", "market_place/templates/components/features_row.html", "home"),
}


def field_definitions(component_type):
	raw = frappe.db.get_value("Component Type", component_type, "field_definitions")
	if not raw:
		return SPECS.get(component_type) or []
	parsed = json.loads(raw)
	return parsed if isinstance(parsed, list) else []


def sync_component_types():
	"""Write the upgraded definitions onto Component Type."""
	for name, fields in SPECS.items():
		title, template, pages = TYPE_META[name]
		payload = json.dumps(fields, ensure_ascii=False)
		if frappe.db.exists("Component Type", name):
			frappe.db.set_value(
				"Component Type",
				name,
				{"title": title, "template_path": template, "allowed_pages": pages, "field_definitions": payload},
				update_modified=False,
			)
			continue
		frappe.get_doc(
			{
				"doctype": "Component Type",
				"name": name,
				"type_key": name,
				"title": title,
				"template_path": template,
				"allowed_pages": pages,
				"field_definitions": payload,
			}
		).insert(ignore_permissions=True)


def validate_section(doc):
	definitions = field_definitions(doc.component_type)
	if not definitions:
		return
	flat = _flatten(definitions)
	for row in doc.contents or []:
		spec = flat.get(row.field_key)
		if spec:
			_validate_row(row, spec)
	for spec in definitions:
		if spec.get("value_type") == "group":
			_validate_group_count(doc, spec, publishing=False)
	_validate_carousel_source(doc)


def validate_publish_section(doc):
	"""Publish gate for the upgraded sections. Hidden sections are skipped by the caller."""
	definitions = field_definitions(doc.component_type)
	if not definitions:
		return
	for spec in definitions:
		if spec.get("value_type") != "group":
			continue
		_validate_group_count(doc, spec, publishing=True)
	if doc.component_type == "header" and _defines(doc, "search_placeholder"):
		_require_text(doc, "search_placeholder")
		if _defines(doc, "departments") and _live_group_count(doc, "departments", "item_group") < 1:
			frappe.throw(_("The header needs a department"), frappe.ValidationError)
	if doc.component_type == "hero":
		_validate_hero_publish(doc)
	_validate_carousel_source(doc)


def reference_available(value_type, value):
	if not value:
		return False
	if value_type == "icon":
		return value in ICONS
	if value_type == "item_group":
		return bool(frappe.db.exists("Item Group", value))
	if value_type == "brand":
		return bool(frappe.db.exists("Brand", value))
	if value_type == "product":
		item = frappe.db.get_value(
			"Item",
			value,
			["disabled", "is_sales_item", "show_on_website"],
			as_dict=True,
		)
		return bool(item and not item.disabled and item.is_sales_item and item.show_on_website)
	return True


def _flatten(definitions):
	flat = {}
	for spec in definitions:
		if spec.get("value_type") == "group":
			for child in spec.get("fields") or []:
				flat[f"{spec['key']}.{child['key']}"] = child
			continue
		flat[spec["key"]] = spec
	return flat


def _validate_row(row, spec):
	value_type = spec.get("value_type")
	if value_type == "link" or spec.get("https_only"):
		if spec.get("https_only"):
			_validate_https(row.link_value)
		else:
			validate_link(row.link_value)
	if value_type == "text":
		text = row.text_value or ""
		if "<" in text:
			frappe.throw(_("Enter plain text"), frappe.ValidationError)
		max_length = cint(spec.get("max_length"))
		if max_length and len(text.strip()) > max_length:
			frappe.throw(_("Use at most {0} characters").format(max_length), frappe.ValidationError)
		if spec.get("format") == "phone":
			validate_contact_phone(text)
		if spec.get("format") == "email" and text.strip():
			if "@" not in text or text.startswith("@") or text.endswith("@"):
				frappe.throw(_("Enter a valid email address"), frappe.ValidationError)
	if value_type == "rich" and row.rich_value:
		cleaned = clean_rich_text(row.rich_value) or ""
		row.rich_value = cleaned
		max_length = cint(spec.get("max_length"))
		if max_length and len(cleaned) > max_length:
			frappe.throw(_("Use at most {0} characters").format(max_length), frappe.ValidationError)
	if value_type == "select" and spec.get("select_options") and (row.select_value or ""):
		if row.select_value not in spec["select_options"]:
			frappe.throw(_("Choose a value from the list"), frappe.ValidationError)
	if value_type == "icon" and row.select_value and row.select_value not in ICONS:
		frappe.throw(_("Choose an icon from the list"), frappe.ValidationError)
	if value_type in ("item_group", "brand", "product") and row.select_value:
		if not reference_available(value_type, row.select_value):
			frappe.throw(_("Choose a published {0}").format(spec.get("label") or value_type), frappe.ValidationError)
	if value_type == "image" and row.image_value and row.language == "ar" and not (row.image_alt_text or "").strip():
		if spec.get("required"):
			frappe.throw(_("Arabic alt text is required"), frappe.ValidationError)


def _validate_https(value):
	if not value:
		return
	if not value.strip().lower().startswith("https://"):
		frappe.throw(_("Enter an https link"), frappe.ValidationError)


def _validate_group_count(doc, spec, publishing):
	count = _group_row_count(doc, spec["key"])
	minimum = cint(spec.get("min_rows"))
	maximum = cint(spec.get("max_rows"))
	if maximum and count > maximum:
		frappe.throw(_("Use at most {0} {1}").format(maximum, spec["label"]), frappe.ValidationError)
	if spec["key"] == "products" and _select_value(doc, "source") != "manual":
		return
	if publishing and count:
		# A row whose Item Group, Brand, or product is gone is skipped at render.
		count = _live_row_count(doc, spec)
	if not minimum or count >= minimum:
		return
	if count == 0 and not publishing and doc.component_type != "header":
		return
	if _legacy_waiver(doc, spec, publishing):
		return
	frappe.throw(_("Add at least {0} {1}").format(minimum, spec["label"]), frappe.ValidationError)


def _legacy_waiver(doc, spec, publishing):
	"""Keep the current pages publishable until the owner fills the new fields."""
	if doc.component_type == "hero" and spec["key"] == "slides" and _has_text(doc, "title"):
		return True
	if doc.component_type == "features_row" and spec["key"] == "badges" and _group_row_count(doc, "badges") == 0:
		return True
	if doc.component_type == "category_strip" and spec["key"] == "categories" and doc.hidden:
		return True
	if spec["key"] in {"brands", "tabs", "banners", "products"} and _group_row_count(doc, spec["key"]) == 0 and not publishing:
		return True
	return False


def _validate_hero_publish(doc):
	if _group_row_count(doc, "slides") == 0:
		if _has_text(doc, "title"):
			return
		frappe.throw(_("The hero needs a slide"), frappe.ValidationError)
	english = cint(frappe.db.get_single_value("Site Theme", "english_enabled"))
	for row in doc.contents or []:
		if row.field_key != "slides.image_desktop" or not row.image_value:
			continue
		if row.language == "ar" and not (row.image_alt_text or "").strip():
			frappe.throw(_("Arabic alt text is required"), frappe.ValidationError)
		if row.language == "en" and english and not (row.image_alt_text or "").strip():
			frappe.throw(_("English alt text is required"), frappe.ValidationError)


def _require_text(doc, field_key):
	english = cint(frappe.db.get_single_value("Site Theme", "english_enabled"))
	values = {row.language: (row.text_value or "").strip() for row in doc.contents or [] if row.field_key == field_key}
	if not values.get("ar"):
		frappe.throw(_("Arabic content is required"), frappe.ValidationError)
	if english and not values.get("en"):
		frappe.throw(_("English content is required"), frappe.ValidationError)


def _live_group_count(doc, group, child_key):
	count = 0
	for row_key in _row_keys(doc, group):
		for row in doc.contents or []:
			if row.field_key == f"{group}.{child_key}" and row.row_key == row_key and row.select_value:
				if reference_available("item_group", row.select_value):
					count += 1
				else:
					frappe.msgprint(
						_("Skipped a department that is no longer available"),
						indicator="orange",
						alert=True,
					)
				break
	return count


def _live_row_count(doc, spec):
	references = {
		f"{spec['key']}.{child['key']}": child["value_type"]
		for child in spec.get("fields") or []
		if child.get("value_type") in REFERENCE_TYPES
	}
	dead = {
		row.row_key
		for row in doc.contents or []
		if row.field_key in references
		and row.select_value
		and not reference_available(references[row.field_key], row.select_value)
	}
	return len([key for key in _row_keys(doc, spec["key"]) if key not in dead])


def _group_row_count(doc, group):
	return len(_row_keys(doc, group))


def _row_keys(doc, group):
	"""Row keys of a repeater, ordered by the builder's sort_order, then table order."""
	prefix = group + "."
	first = {}
	for index, row in enumerate(doc.contents or []):
		if (row.field_key or "").startswith(prefix) and row.row_key not in first:
			first[row.row_key] = (cint(row.sort_order), index)
	return sorted(first, key=lambda key: first[key])


def _validate_carousel_source(doc):
	if doc.component_type != "product_carousel":
		return
	source = _select_value(doc, "source") or "newest"
	if source == "by_item_group" and not _select_value(doc, "item_group"):
		frappe.throw(_("Choose an Item Group"), frappe.ValidationError)
	if source == "by_pet_type" and not _select_value(doc, "pet_type"):
		frappe.throw(_("Choose a pet type"), frappe.ValidationError)
	if source == "manual" and _group_row_count(doc, "products") < 1:
		frappe.throw(_("Add at least 1 Products"), frappe.ValidationError)


def _select_value(doc, field_key):
	for row in doc.contents or []:
		if row.field_key == field_key and (row.select_value or ""):
			return row.select_value
	return ""


def _defines(doc, key):
	return any(spec.get("key") == key for spec in field_definitions(doc.component_type))


def _has_text(doc, field_key):
	return any(row.field_key == field_key and (row.text_value or "").strip() for row in doc.contents or [])
