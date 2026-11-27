# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Upgrade storefront sections without deleting owner content.

The patch is safe to run again. A second run does not add a second slide,
department, or badge for a section that was already converted.
"""

import frappe

from market_place.component_specs import sync_component_types


def execute():
	sync_component_types()
	log = []
	log.extend(_convert_heroes())
	log.extend(_rename_category_grids())
	log.extend(_convert_product_grids())
	log.extend(_copy_header_announcement())
	log.extend(_copy_footer_copyright())
	log.extend(_convert_feature_rows())
	for line in log:
		print(f"market_place: {line}")
		frappe.logger("market_place").info(line)


def _convert_heroes():
	lines = []
	for name in frappe.get_all("Component Instance", filters={"component_type": "hero"}, pluck="name"):
		if _has_field(name, "slides.headline"):
			continue
		doc = frappe.get_doc("Component Instance", name)
		for language in ("ar", "en"):
			title = _text(doc, "title", language)
			subtitle = _text(doc, "subtitle", language)
			image = _row(doc, "image", language)
			link = _text_column(doc, "button_link", language, "link_value")
			alt = ""
			image_value = ""
			if image:
				image_value = image.image_value or ""
				alt = (image.image_alt_text or "").strip() or title
			if image_value:
				doc.append(
					"contents",
					{
						"field_key": "slides.image_desktop",
						"row_key": "slide-1",
						"language": language,
						"image_value": image_value,
						"image_alt_text": alt,
					},
				)
			if title:
				doc.append(
					"contents",
					{
						"field_key": "slides.headline",
						"row_key": "slide-1",
						"language": language,
						"text_value": title,
					},
				)
			if subtitle:
				doc.append(
					"contents",
					{
						"field_key": "slides.subtext",
						"row_key": "slide-1",
						"language": language,
						"text_value": subtitle,
					},
				)
			if link:
				doc.append(
					"contents",
					{
						"field_key": "slides.link",
						"row_key": "slide-1",
						"language": language,
						"link_value": link,
					},
				)
		doc.save(ignore_permissions=True)
		lines.append(f"hero {name} converted to slide 1")
	return lines


def _rename_category_grids():
	lines = []
	for name in frappe.get_all("Component Instance", filters={"component_type": "category_grid"}, pluck="name"):
		groups = _group_count(name, "categories")
		values = {"component_type": "category_strip"}
		if groups < 3:
			values["hidden"] = 1
		frappe.db.set_value("Component Instance", name, values, update_modified=True)
		lines.append(f"category_grid {name} mapped to category_strip")
	return lines


def _convert_product_grids():
	lines = []
	for row in frappe.get_all(
		"Component Instance",
		filters={"component_type": "product_grid"},
		fields=["name", "page"],
	):
		name, page = row.name, row.page
		if page == "shop":
			continue
		if _has_field(name, "source"):
			frappe.db.set_value("Component Instance", name, "component_type", "product_carousel")
			continue
		doc = frappe.get_doc("Component Instance", name)
		doc.component_type = "product_carousel"
		doc.append(
			"contents",
			{"field_key": "source", "row_key": "", "language": "ar", "select_value": "newest"},
		)
		doc.save(ignore_permissions=True)
		lines.append(f"product_grid {name} on {page} mapped to product_carousel")
	return lines


def _copy_header_announcement():
	lines = []
	name = frappe.db.get_value("Component Instance", {"component_type": "header", "is_global": 1}, "name")
	if not name:
		return lines
	doc = frappe.get_doc("Component Instance", name)
	changed = False
	if not _has_field(name, "announcement_text"):
		for language in ("ar", "en"):
			title = _text(doc, "title", language)
			if title:
				doc.append(
					"contents",
					{
						"field_key": "announcement_text",
						"row_key": "",
						"language": language,
						"text_value": title,
					},
				)
				changed = True
	if not _has_field(name, "search_placeholder"):
		doc.append("contents", {"field_key": "search_placeholder", "row_key": "", "language": "ar", "text_value": "ابحث عن منتج"})
		doc.append("contents", {"field_key": "search_placeholder", "row_key": "", "language": "en", "text_value": "Search products"})
		changed = True
	if not _has_field(name, "departments.item_group"):
		group = _first_item_group()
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
			changed = True
	if changed:
		doc.save(ignore_permissions=True)
		lines.append(f"header {name} kept its title and gained announcement, search, and a department")
	return lines


def _copy_footer_copyright():
	lines = []
	name = frappe.db.get_value("Component Instance", {"component_type": "footer", "is_global": 1}, "name")
	if not name or _has_field(name, "copyright_text"):
		return lines
	doc = frappe.get_doc("Component Instance", name)
	for language in ("ar", "en"):
		note = _text(doc, "note", language)
		if note:
			doc.append(
				"contents",
				{"field_key": "copyright_text", "row_key": "", "language": language, "text_value": note},
			)
	doc.save(ignore_permissions=True)
	lines.append(f"footer {name} copied its note into the copyright line")
	return lines


def _convert_feature_rows():
	lines = []
	for name in frappe.get_all("Component Instance", filters={"component_type": "features_row"}, pluck="name"):
		if _has_field(name, "badges.title"):
			continue
		doc = frappe.get_doc("Component Instance", name)
		row_keys = []
		for row in doc.contents:
			if row.field_key == "feature_title" and row.row_key not in row_keys:
				row_keys.append(row.row_key)
		if len(row_keys) < 2:
			if not doc.hidden:
				doc.hidden = 1
				doc.save(ignore_permissions=True)
				lines.append(f"features_row {name} hidden until it has two badges")
			continue
		for row_key in row_keys:
			doc.append(
				"contents",
				{
					"field_key": "badges.icon",
					"row_key": row_key or "badge",
					"language": "ar",
					"select_value": "paw",
				},
			)
			for language in ("ar", "en"):
				title = ""
				for row in doc.contents:
					if row.field_key == "feature_title" and row.row_key == row_key and row.language == language:
						title = row.text_value or ""
				if title:
					doc.append(
						"contents",
						{
							"field_key": "badges.title",
							"row_key": row_key or "badge",
							"language": language,
							"text_value": title,
						},
					)
		doc.save(ignore_permissions=True)
		lines.append(f"features_row {name} copied features into badges")
	return lines


def _first_item_group():
	name = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
	if name:
		return name
	return frappe.db.get_value("Item Group", {}, "name")


def _has_field(parent, field_key):
	return bool(
		frappe.db.exists("Component Content", {"parent": parent, "field_key": field_key})
	)


def _group_count(parent, group):
	rows = frappe.get_all(
		"Component Content",
		filters={"parent": parent, "field_key": ["like", f"{group}.%"]},
		pluck="row_key",
	)
	return len(set(rows))


def _text(doc, field_key, language):
	return _text_column(doc, field_key, language, "text_value")


def _text_column(doc, field_key, language, column):
	for row in doc.contents:
		if row.field_key == field_key and row.language == language:
			return row.get(column) or ""
	return ""


def _row(doc, field_key, language):
	for row in doc.contents:
		if row.field_key == field_key and row.language == language:
			return row
	return None
