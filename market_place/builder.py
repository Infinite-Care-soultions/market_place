# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import base64

import frappe
from frappe import _
from frappe.utils import cint, parse_json
from frappe.website.page_renderers.base_renderer import BaseRenderer

from market_place.images import store_builder_image
from market_place.install import SECTIONS, _seed_section
from market_place.publish import _component_payload, _theme_payload, publish
from market_place.renderer import requested_language
from market_place.validation import (
	BORDER_RADIUS,
	BUTTON_STYLES,
	FONTS,
	GLOBAL_COMPONENTS,
	ICONS,
	MANDATORY_PAGES,
	PADDING_SIZES,
	theme_contrast_warnings,
)

PREVIEW_PATH = "builder-preview"
CONTENT_FIELDS = (
	"field_key",
	"row_key",
	"language",
	"text_value",
	"rich_value",
	"image_value",
	"image_alt_text",
	"link_value",
	"select_value",
	"sort_order",
)
THEME_FIELDS = (
	"shop_name_ar",
	"shop_name_en",
	"logo",
	"favicon",
	"primary_color",
	"secondary_color",
	"accent_color",
	"background_color",
	"text_color",
	"button_text_color",
	"heading_font",
	"body_font",
	"base_font_size",
	"border_radius",
	"button_style",
	"english_enabled",
)
PAGE_FIELDS = (
	"enabled",
	"seo_title_ar",
	"seo_title_en",
	"seo_description_ar",
	"seo_description_en",
)


class PreviewRenderer(BaseRenderer):
	def can_render(self):
		return self.path == PREVIEW_PATH

	def render(self):
		headers = {"X-Robots-Tag": "noindex", "Cache-Control": "no-store"}
		if not _can_build():
			return self.build_response("Forbidden", 403, headers)
		page_key = "home"
		request = getattr(frappe.local, "request", None)
		if request is not None and request.args.get("page") in MANDATORY_PAGES:
			page_key = request.args.get("page")
		language = requested_language()
		html = render_draft(page_key, language)
		return self.build_response(html, 200, headers)


def render_draft(page_key, language):
	theme = _theme_payload(frappe.get_doc("Site Theme"))
	if theme.get("english_enabled") != 1:
		language = "ar"
	page = frappe.get_doc("Site Page", page_key)
	sections = [
		_component_payload(frappe.get_doc("Component Instance", name), strict=False)
		for name in frappe.get_all(
			"Component Instance",
			filters={"page": page_key, "is_global": 0, "hidden": 0},
			order_by="sort_order asc",
			pluck="name",
		)
	]
	from market_place.renderer import _render_storefront
	from market_place.storefront import catalog_from_request

	catalog = None
	if any(section.get("component_type") == "product_grid" for section in sections):
		catalog = catalog_from_request()
	return _render_storefront(
		language,
		theme,
		_draft_global("header"),
		_draft_global("footer"),
		{
			"page_key": page.page_key,
			"route": page.route,
			"seo_title_ar": page.seo_title_ar,
			"seo_title_en": page.seo_title_en,
			"seo_description_ar": page.seo_description_ar,
			"seo_description_en": page.seo_description_en,
			"sections": sections,
		},
		catalog=catalog,
		preview=True,
		route=page.route,
	)


@frappe.whitelist()
def get_builder_state():
	_check_builder_permission()
	theme = frappe.get_doc("Site Theme")
	pages = frappe.get_all(
		"Site Page",
		fields=[
			"name",
			"page_key",
			"route",
			"enabled",
			"seo_title_ar",
			"seo_title_en",
			"seo_description_ar",
			"seo_description_en",
		],
		order_by="page_key asc",
	)
	types = []
	for row in frappe.get_all("Component Type", fields=["name", "title", "allowed_pages", "field_definitions"], order_by="name asc"):
		types.append(
			{
				"type_key": row.name,
				"title": row.title,
				"allowed_pages": row.allowed_pages or "",
				"field_definitions": parse_json(row.field_definitions) or [],
			}
		)
	return {
		"theme": {field: theme.get(field) for field in THEME_FIELDS},
		"fonts": list(FONTS),
		"radii": list(BORDER_RADIUS),
		"button_styles": list(BUTTON_STYLES),
		"padding_sizes": list(PADDING_SIZES),
		"pages": pages,
		"component_types": types,
		"sections": {page.page_key: _section_rows(page.name) for page in pages},
		"header": _global_row("header"),
		"footer": _global_row("footer"),
		"preview_route": "/builder-preview",
		"icons": list(ICONS),
		"theme_warnings": theme_contrast_warnings({field: theme.get(field) for field in THEME_FIELDS}),
	}


@frappe.whitelist()
def save_draft(page_key, sections):
	"""Update draft sections. This does not publish."""
	_check_builder_permission()
	_require_page(page_key)
	for section in _as_list(sections):
		name = section.get("name")
		if not name:
			continue
		doc = frappe.get_doc("Component Instance", name)
		if doc.is_global or doc.page != page_key:
			frappe.throw(_("This section belongs to one page"), frappe.ValidationError)
		_apply_section(doc, section)
		doc.save()
	return _section_rows(page_key)


@frappe.whitelist()
def save_global(component_type, contents):
	_check_builder_permission()
	if component_type not in GLOBAL_COMPONENTS:
		frappe.throw(_("Header and footer are the only global sections"), frappe.ValidationError)
	name = frappe.db.get_value("Component Instance", {"component_type": component_type, "is_global": 1}, "name")
	doc = frappe.get_doc("Component Instance", name)
	rows = _as_list(contents)
	if doc.contents and not rows:
		frappe.throw(_("Save the section fields before replacing its content"), frappe.ValidationError)
	_replace_contents(doc, rows)
	doc.save()
	return _global_row(component_type)


@frappe.whitelist()
def save_theme(values):
	_check_builder_permission()
	values = _as_dict(values)
	theme = frappe.get_doc("Site Theme")
	for field, value in values.items():
		if field not in THEME_FIELDS:
			frappe.throw(_("This theme field cannot be changed here"), frappe.ValidationError)
		theme.set(field, value)
	theme.save()
	return {field: theme.get(field) for field in THEME_FIELDS}


@frappe.whitelist()
def save_page(page_key, values):
	_check_builder_permission()
	_require_page(page_key)
	values = _as_dict(values)
	page = frappe.get_doc("Site Page", page_key)
	for field, value in values.items():
		if field not in PAGE_FIELDS:
			frappe.throw(_("This page field cannot be changed here"), frappe.ValidationError)
		page.set(field, value)
	page.save()
	return page.as_dict()


@frappe.whitelist()
def add_section(page_key, component_type):
	_check_builder_permission()
	_require_page(page_key)
	if component_type in GLOBAL_COMPONENTS:
		frappe.throw(_("Header and footer are already on every page"), frappe.ValidationError)
	current = frappe.get_all("Component Instance", filters={"page": page_key, "is_global": 0}, pluck="sort_order")
	doc = frappe.get_doc(
		{
			"doctype": "Component Instance",
			"component_type": component_type,
			"page": page_key,
			"is_global": 0,
			"hidden": 0,
			"sort_order": (max(current) if current else 0) + 1,
			"padding_size": "Medium",
		}
	).insert()
	return {"name": doc.name}


@frappe.whitelist()
def remove_section(name):
	_check_builder_permission()
	doc = frappe.get_doc("Component Instance", name)
	if doc.is_global:
		frappe.throw(_("The header and footer cannot be deleted"), frappe.ValidationError)
	frappe.delete_doc("Component Instance", doc.name, ignore_permissions=True)
	return {"deleted": name}


@frappe.whitelist()
def move_section(name, direction):
	_check_builder_permission()
	doc = frappe.get_doc("Component Instance", name)
	if doc.is_global or not doc.page:
		frappe.throw(_("This section belongs to one page"), frappe.ValidationError)
	rows = frappe.get_all(
		"Component Instance",
		filters={"page": doc.page, "is_global": 0},
		fields=["name", "sort_order"],
		order_by="sort_order asc, creation asc",
	)
	for index, row in enumerate(rows, start=1):
		if cint(row.sort_order) != index:
			frappe.db.set_value("Component Instance", row.name, "sort_order", index)
		row.sort_order = index
	index = next(position for position, row in enumerate(rows) if row.name == doc.name)
	swap = index - 1 if direction == "up" else index + 1
	if swap < 0 or swap >= len(rows):
		return _section_rows(doc.page)
	current = frappe.get_doc("Component Instance", rows[index].name)
	other = frappe.get_doc("Component Instance", rows[swap].name)
	current.sort_order, other.sort_order = other.sort_order, current.sort_order
	current.save()
	other.save()
	return _section_rows(doc.page)


@frappe.whitelist()
def set_section_hidden(name, hidden):
	_check_builder_permission()
	doc = frappe.get_doc("Component Instance", name)
	if doc.is_global:
		frappe.throw(_("Header and footer stay visible"), frappe.ValidationError)
	doc.hidden = 1 if cint(hidden) else 0
	doc.save()
	return {"name": doc.name, "hidden": doc.hidden}


@frappe.whitelist()
def reset_page(page_key):
	"""Restore one page from the shipped seed. Does not publish."""
	_check_builder_permission()
	_require_page(page_key)
	for name in frappe.get_all("Component Instance", filters={"page": page_key, "is_global": 0}, pluck="name"):
		frappe.delete_doc("Component Instance", name, ignore_permissions=True)
	for page, component_type, field_key, value_type, arabic, english in SECTIONS:
		if page == page_key:
			_seed_section(page, component_type, field_key, value_type, arabic, english)
	return _section_rows(page_key)


@frappe.whitelist()
def publish_site():
	_check_builder_permission()
	publication = publish()
	return {"version": publication.version}


@frappe.whitelist()
def upload_builder_image(filename=None, filedata=None):
	_check_builder_permission()
	content = _file_bytes(filedata)
	if content is None:
		from frappe.utils.file_manager import get_uploaded_content

		filename, content = get_uploaded_content()
	if not content:
		frappe.throw(_("Upload a JPEG, PNG, or WebP image"), frappe.ValidationError)
	return store_builder_image(filename or "upload.png", content)


def _draft_global(component_type):
	name = frappe.db.get_value("Component Instance", {"component_type": component_type, "is_global": 1}, "name")
	if not name:
		return {"component_type": component_type, "sort_order": 0, "fields": {}}
	return _component_payload(frappe.get_doc("Component Instance", name), strict=False)


def _section_rows(page_key):
	rows = []
	for name in frappe.get_all(
		"Component Instance",
		filters={"page": page_key, "is_global": 0},
		order_by="sort_order asc, creation asc",
		pluck="name",
	):
		rows.append(_section_row(frappe.get_doc("Component Instance", name)))
	return rows


def _global_row(component_type):
	name = frappe.db.get_value("Component Instance", {"component_type": component_type, "is_global": 1}, "name")
	return _section_row(frappe.get_doc("Component Instance", name)) if name else None


def _section_row(doc):
	return {
		"name": doc.name,
		"component_type": doc.component_type,
		"page": doc.page,
		"hidden": cint(doc.hidden),
		"sort_order": cint(doc.sort_order),
		"background_color": doc.background_color,
		"text_color": doc.text_color,
		"heading_font": doc.heading_font,
		"body_font": doc.body_font,
		"padding_size": doc.padding_size,
		"contents": [
			{field: row.get(field) for field in CONTENT_FIELDS}
			for row in doc.contents
		],
		"warnings": section_warnings(doc),
	}


def section_warnings(doc):
	"""Problems the owner should fix. They do not block a draft save."""
	from market_place.component_specs import field_definitions, reference_available

	english = cint(frappe.db.get_single_value("Site Theme", "english_enabled"))
	definitions = field_definitions(doc.component_type)
	labels = {}
	for spec in definitions:
		if spec.get("value_type") == "group":
			for child in spec.get("fields") or []:
				labels[f"{spec['key']}.{child['key']}"] = (child, spec)
		else:
			labels[spec["key"]] = (spec, None)
	warnings = []

	def add(message):
		if message not in warnings:
			warnings.append(message)

	for spec in definitions:
		if spec.get("value_type") != "group":
			continue
		if spec["key"] == "products" and _select(doc, "source") != "manual":
			continue
		count = len(_group_keys(doc, spec["key"]))
		minimum, maximum = cint(spec.get("min_rows")), cint(spec.get("max_rows"))
		if minimum and count < minimum:
			add(_("{0}: add at least {1} rows ({2} now)").format(_(spec["label"]), minimum, count))
		if maximum and count > maximum:
			add(_("{0}: use at most {1} rows ({2} now)").format(_(spec["label"]), maximum, count))
	for row in doc.contents or []:
		spec, group = labels.get(row.field_key, (None, None))
		if not spec:
			continue
		label = _(spec["label"]) if not group else f"{_(group['label'])} › {_(spec['label'])}"
		value_type = spec.get("value_type")
		if value_type in ("item_group", "brand", "product") and row.select_value:
			if not reference_available(value_type, row.select_value):
				add(_("{0}: {1} is no longer available and will be skipped").format(label, row.select_value))
		if value_type == "image" and row.image_value:
			if row.language == "ar" and not (row.image_alt_text or "").strip():
				add(_("{0}: Arabic alt text is missing").format(label))
		if value_type == "image" and row.language == "en" and english and _image_needs_en_alt(doc, row):
			add(_("{0}: English alt text is missing").format(label))
	if not _section_has_content(doc):
		add(_("This section has nothing to show and will be hidden on the public site"))
	return warnings


def _image_needs_en_alt(doc, row):
	has_image = row.image_value or any(
		other.field_key == row.field_key and other.row_key == row.row_key and other.language == "ar" and other.image_value
		for other in doc.contents
	)
	return bool(has_image) and not (row.image_alt_text or "").strip()


def _section_has_content(doc):
	if doc.component_type not in ("product_carousel", "product_tabs", "category_strip", "brand_strip", "promo_banner_grid"):
		return True
	from market_place.catalog_blocks import section_block, section_visible

	try:
		payload = _component_payload(doc, strict=False)
		payload["block"] = section_block(payload, "ar", None)
	except Exception:
		frappe.log_error(title="Builder section check failed", message=frappe.get_traceback())
		return True
	return section_visible(payload)


def _group_keys(doc, group):
	from market_place.component_specs import _row_keys

	return _row_keys(doc, group)


def _select(doc, field_key):
	return next((row.select_value for row in doc.contents or [] if row.field_key == field_key and row.select_value), "")


def _apply_section(doc, section):
	if "hidden" in section:
		doc.hidden = 1 if cint(section.get("hidden")) else 0
	if "sort_order" in section:
		doc.sort_order = cint(section.get("sort_order"))
	for field in ("background_color", "text_color", "heading_font", "body_font", "padding_size"):
		if field in section:
			doc.set(field, section.get(field))
	if "contents" in section:
		contents = _as_list(section.get("contents"))
		if doc.contents and not contents:
			frappe.throw(_("Save the section fields before replacing its content"), frappe.ValidationError)
		_replace_contents(doc, contents)


def _replace_contents(doc, contents):
	doc.set("contents", [])
	for row in contents:
		payload = {field: row.get(field) for field in CONTENT_FIELDS if field in row or field in ("field_key", "language", "row_key")}
		payload["field_key"] = row.get("field_key")
		payload["language"] = row.get("language")
		payload["row_key"] = row.get("row_key") or ""
		doc.append("contents", payload)


def _file_bytes(filedata):
	if not filedata:
		return None
	if isinstance(filedata, bytes):
		return filedata
	if "," in filedata:
		filedata = filedata.split(",", 1)[1]
	return base64.b64decode(filedata)


def _as_list(value):
	value = parse_json(value) if isinstance(value, str) else value
	return list(value or [])


def _as_dict(value):
	value = parse_json(value) if isinstance(value, str) else value
	return value or {}


def _require_page(page_key):
	if page_key not in MANDATORY_PAGES or not frappe.db.exists("Site Page", page_key):
		frappe.throw(_("Choose a shop page"), frappe.ValidationError)


def _check_builder_permission():
	if not _can_build():
		frappe.throw(_("You cannot edit the shop"), frappe.PermissionError)


def _can_build():
	user = frappe.session.user
	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True
	roles = set(frappe.get_roles())
	return "System Manager" in roles or "Shop Builder Manager" in roles
