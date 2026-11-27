# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime, strip_html

from market_place.component_specs import reference_available, validate_publish_section
from market_place.renderer import clear_renderer_cache

VALUE_KEYS = {
	"text": "text_value",
	"rich": "rich_value",
	"image": "image_value",
	"link": "link_value",
	"select": "select_value",
	"item_group": "select_value",
	"brand": "select_value",
	"product": "select_value",
	"icon": "select_value",
}


def publish():
	"""Validate the draft, then replace the published snapshot in one request transaction."""
	_check_publish_permission()
	snapshot = build_snapshot()
	payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
	version = cint(frappe.db.get_single_value("Website Publication", "version")) + 1
	digest = hashlib.sha256(payload.encode()).hexdigest()
	published_on = now_datetime()
	published_by = frappe.session.user

	frappe.get_doc(
		{
			"doctype": "Website Publication Log",
			"version": version,
			"published_on": published_on,
			"published_by": published_by,
			"snapshot": payload,
			"snapshot_hash": digest,
		}
	).insert(ignore_permissions=True)

	publication = frappe.get_doc("Website Publication", "Website Publication")
	publication.version = version
	publication.published_on = published_on
	publication.published_by = published_by
	publication.snapshot = payload
	publication.snapshot_hash = digest
	publication.save(ignore_permissions=True)
	clear_renderer_cache()
	return publication


def build_snapshot():
	theme = frappe.get_doc("Site Theme")
	header = _global_component("header")
	footer = _global_component("footer")
	pages = []
	for page in frappe.get_all("Site Page", fields=["name", "page_key", "route", "enabled", "seo_title_ar", "seo_title_en", "seo_description_ar", "seo_description_en"], order_by="page_key asc"):
		if not page.enabled:
			continue
		sections = _visible_sections(page.name)
		if not sections:
			frappe.throw(_("Each enabled page needs a visible section"), frappe.ValidationError)
		if page.page_key == "shop" and not any(section["component_type"] == "product_grid" for section in sections):
			frappe.throw(_("Shop needs a visible product grid"), frappe.ValidationError)
		pages.append(
			{
				"page_key": page.page_key,
				"route": page.route,
				"seo_title_ar": page.seo_title_ar,
				"seo_title_en": page.seo_title_en,
				"seo_description_ar": page.seo_description_ar,
				"seo_description_en": page.seo_description_en,
				"sections": sections,
			}
		)
	if not any(page["page_key"] == "shop" for page in pages):
		frappe.throw(_("Shop needs a visible product grid"), frappe.ValidationError)
	return {
		"theme": _theme_payload(theme),
		"header": header,
		"footer": footer,
		"pages": pages,
	}


def _check_publish_permission():
	if frappe.session.user == "Administrator":
		return
	roles = set(frappe.get_roles())
	if "System Manager" in roles or "Shop Builder Manager" in roles:
		return
	frappe.throw(_("You cannot publish the website"), frappe.PermissionError)


def _theme_payload(theme):
	return {
		"shop_name_ar": theme.shop_name_ar,
		"shop_name_en": theme.shop_name_en,
		"logo": theme.logo,
		"favicon": theme.favicon,
		"primary_color": theme.primary_color,
		"secondary_color": theme.secondary_color,
		"accent_color": theme.accent_color,
		"background_color": theme.background_color,
		"text_color": theme.text_color,
		"button_text_color": theme.button_text_color,
		"heading_font": theme.heading_font,
		"body_font": theme.body_font,
		"base_font_size": cint(theme.base_font_size),
		"border_radius": theme.border_radius,
		"button_style": theme.button_style,
		"english_enabled": cint(theme.english_enabled),
	}


def _global_component(component_type):
	names = frappe.get_all(
		"Component Instance",
		filters={"component_type": component_type, "is_global": 1, "hidden": 0},
		pluck="name",
	)
	if len(names) != 1:
		frappe.throw(_("The website needs one header and one footer"), frappe.ValidationError)
	return _component_payload(frappe.get_doc("Component Instance", names[0]))


def _visible_sections(page):
	names = frappe.get_all(
		"Component Instance",
		filters={"page": page, "is_global": 0, "hidden": 0},
		order_by="sort_order asc",
		pluck="name",
	)
	return [_component_payload(frappe.get_doc("Component Instance", name)) for name in names]


def _component_payload(doc, strict=True):
	definitions = _definitions(doc.component_type)
	english_enabled = cint(frappe.db.get_single_value("Site Theme", "english_enabled"))
	if strict and not doc.hidden:
		validate_publish_section(doc)
	fields = {}
	for definition in definitions:
		fields[definition["key"]] = _field_payload(doc, definition, english_enabled, strict)
	return {
		"component_type": doc.component_type,
		"sort_order": cint(doc.sort_order),
		"fields": fields,
	}


def _definitions(component_type):
	raw = frappe.db.get_value("Component Type", component_type, "field_definitions")
	if not raw:
		return []
	parsed = json.loads(raw)
	return parsed if isinstance(parsed, list) else []


def _field_payload(doc, definition, english_enabled, strict=True):
	if definition.get("value_type") == "group":
		return _group_payload(doc, definition, english_enabled, strict)
	key = definition["key"]
	value_type = definition["value_type"]
	column = VALUE_KEYS[value_type]
	rows = [row for row in doc.contents if row.field_key == key]
	languages = ["ar"] + (["en"] if english_enabled else [])
	if definition.get("repeatable"):
		grouped = {}
		for row in rows:
			grouped.setdefault(row.row_key or "", []).append(row)
		items = []
		for row_key, group in grouped.items():
			item = {"row_key": row_key}
			for language in languages:
				item[language] = _value_for(group, language, column)
			items.append(item)
		if strict and definition.get("required") and not any(item.get("ar") for item in items):
			frappe.throw(_("Arabic content is required"), frappe.ValidationError)
		if strict and definition.get("required") and english_enabled and not any(item.get("en") for item in items):
			frappe.throw(_("English content is required"), frappe.ValidationError)
		return items
	payload = {}
	for language in languages:
		payload[language] = _value_for(rows, language, column, value_type)
		if value_type == "image":
			payload[f"alt_{language}"] = _value_for(rows, language, "image_alt_text")
	if not definition.get("translatable", True) and payload.get("ar") and "en" in languages:
		payload["en"] = payload["ar"]
	if strict and definition.get("required") and not payload.get("ar"):
		frappe.throw(_("Arabic content is required"), frappe.ValidationError)
	if strict and definition.get("required") and english_enabled and not payload.get("en"):
		frappe.throw(_("English content is required"), frappe.ValidationError)
	if strict:
		_validate_alt(rows, english_enabled)
	return payload


def _group_payload(doc, definition, english_enabled, strict):
	languages = ["ar"] + (["en"] if english_enabled else [])
	items = []
	dropped = False
	for row_key in _group_row_keys(doc, definition["key"]):
		item = {"row_key": row_key}
		live = True
		for child in definition.get("fields") or []:
			rows = [
				row
				for row in doc.contents
				if row.field_key == f"{definition['key']}.{child['key']}" and row.row_key == row_key
			]
			value_type = child["value_type"]
			column = VALUE_KEYS[value_type]
			payload = {}
			for language in languages:
				payload[language] = _value_for(rows, language, column, value_type)
				if value_type == "image":
					payload[f"alt_{language}"] = _value_for(rows, language, "image_alt_text")
			if not child.get("translatable", True) and payload.get("ar") and "en" in languages:
				payload["en"] = payload["ar"]
			item[child["key"]] = payload
			if value_type in ("item_group", "brand", "product", "icon") and payload.get("ar"):
				if not reference_available(value_type, payload["ar"]):
					live = False
		if not live:
			dropped = True
			continue
		items.append(item)
	if dropped and strict:
		frappe.msgprint(
			_("Skipped {0} that are no longer available").format(definition.get("label") or definition["key"]),
			indicator="orange",
			alert=True,
		)
	return items


def _group_row_keys(doc, group):
	"""Row keys of a repeater, ordered by the builder's sort_order, then table order."""
	prefix = group + "."
	first = {}
	for index, row in enumerate(doc.contents or []):
		if (row.field_key or "").startswith(prefix) and row.row_key not in first:
			first[row.row_key] = (cint(row.sort_order), index)
	return sorted(first, key=lambda key: first[key])


def _value_for(rows, language, column, value_type="text"):
	for row in rows:
		if row.language == language:
			value = row.get(column) or ""
			if column == "rich_value":
				return value
			if column == "image_value" and not value and language == "en":
				return _value_for(rows, "ar", column, value_type)
			return strip_html(str(value)).strip() if column == "text_value" else str(value).strip()
	if column == "image_value" and language == "en":
		return _value_for(rows, "ar", column, value_type)
	if value_type in ("select", "item_group", "brand", "product", "icon") and language == "en":
		return _value_for(rows, "ar", column, value_type)
	return ""


def _validate_alt(rows, english_enabled):
	for row in rows:
		if not row.image_value:
			continue
		if row.language == "ar" and not (row.image_alt_text or "").strip():
			frappe.throw(_("Arabic alt text is required"), frappe.ValidationError)
		if row.language == "en" and english_enabled and not (row.image_alt_text or "").strip():
			frappe.throw(_("English alt text is required"), frappe.ValidationError)
