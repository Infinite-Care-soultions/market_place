# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import copy
import json
import os
from pathlib import Path

import frappe
import requests
from frappe import _
from frappe.utils import cint

from market_place.builder import (
	PAGE_FIELDS,
	add_section,
	move_section,
	remove_section,
	save_draft,
	save_global,
	save_page,
	save_theme,
	set_section_hidden,
	_check_builder_permission,
	_require_page,
)
from market_place.validation import ICONS, validate_link

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TOKEN_LIMIT = 7000
MESSAGE_LIMIT = 500
DEFAULT_MODEL = "qwen/qwen3.8-27b"

THEME_KEYS = (
	"shop_name_ar",
	"shop_name_en",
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
ROW_FIELDS = (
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
VALUE_FIELDS = (
	"text_value",
	"rich_value",
	"image_value",
	"image_alt_text",
	"link_value",
	"select_value",
	"sort_order",
)
ADD_TYPES = (
	"hero",
	"category_strip",
	"product_carousel",
	"promo_banner_grid",
	"product_tabs",
	"brand_strip",
	"features_row",
	"banner",
	"image_text",
	"rich_text",
)

SYSTEM_PROMPT = """The user may ask to change a color, the base font size, or any saved field inside a component. They may also add, remove, hide, or reorder a section. You cannot edit the site. Return one JSON object and no other text. Change only what they asked for.

{"reply_ar":"","reply_en":"","theme":{},"page":{},"sections":[],"header":[],"footer":[],"actions":[]}

Leave out any key you are not changing.

theme keys: shop_name_ar, shop_name_en, primary_color, secondary_color, accent_color, background_color, text_color, button_text_color, heading_font, body_font, base_font_size, border_radius, button_style, english_enabled.
Colors are #RRGGBB. Fonts: Cairo, Tajawal, IBM Plex Sans Arabic, Noto Naskh Arabic. Radius: Small, Medium, Large. Button: Filled, Outline, Soft. english_enabled is 0 or 1. base_font_size is 14 to 20.
Keep a pet palette. Do not use #FFCC00 or #000000 as the primary color.

page keys: enabled, seo_title_ar, seo_title_en, seo_description_ar, seo_description_en.

sections, header, and footer hold content for components that already exist. A section object is {"name":"...","contents":[rows]}. Header and footer are row lists.
A row has field_key, row_key, language (ar or en), and one of text_value, rich_value, image_value, image_alt_text, link_value, select_value.
Plain text only. Do not put < in text_value. A link starts with / or https://.
image_value and select_value must already appear in the state. select_value is an Item Group, Brand, Item code, or icon name from that state.

actions run in order:
{"op":"add","component_type":"hero"}
{"op":"remove","name":"..."}
{"op":"hide","name":"...","hidden":1}
{"op":"move","name":"...","direction":"up"}
Allowed types: hero, category_strip, product_carousel, promo_banner_grid, product_tabs, brand_strip, features_row, banner, image_text, rich_text.
Do not remove or hide the header, the footer, or the shop product grid.

Do not change prices, stock, orders, customers, or shipping. Do not publish.
reply_ar and reply_en are one sentence each."""


@frappe.whitelist()
def suggest_changes(message, page_key):
	"""Ask Groq for a JSON plan, then save it on this site. Never publishes."""
	_check_builder_permission()
	_require_page(page_key)
	message = (message or "").strip()[:MESSAGE_LIMIT]
	if not message:
		frappe.throw(_("Describe the change you want"), frappe.ValidationError)
	key = _api_key()
	if not key:
		frappe.throw(_("أضف مفتاح Groq قبل استخدام المساعد"), frappe.ValidationError)
	user_text = _fit(message, _state(page_key))
	plan = _call_groq(key, user_text, page_key)
	return apply_plan(page_key, plan)


def apply_plan(page_key, plan):
	"""Save one assistant plan with the builder methods. Does not publish."""
	_check_builder_permission()
	_require_page(page_key)
	if not isinstance(plan, dict):
		frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
	_preflight(page_key, plan)
	theme = plan.get("theme") or {}
	if theme:
		save_theme({field: _theme_value(field, theme[field]) for field in THEME_KEYS if field in theme})
	page = plan.get("page") or {}
	if page:
		save_page(page_key, {field: page[field] for field in PAGE_FIELDS if field in page})
	if plan.get("header"):
		save_global("header", _merged("header", plan["header"]))
	if plan.get("footer"):
		save_global("footer", _merged("footer", plan["footer"]))
	sections = []
	for section in plan.get("sections") or []:
		doc = frappe.get_doc("Component Instance", section["name"])
		sections.append({"name": doc.name, "contents": _merge_rows(_stored_rows(doc), section["contents"])})
	if sections:
		save_draft(page_key, sections)
	for action in plan.get("actions") or []:
		_run_action(page_key, action)
	return {
		"reply_ar": _reply(plan.get("reply_ar")),
		"reply_en": _reply(plan.get("reply_en")),
		"applied": True,
	}


def _call_groq(key, user_text, page_key):
	try:
		response = requests.post(
			GROQ_URL,
			headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
			json={
				"model": _model(),
				"temperature": 0.2,
				"response_format": {"type": "json_object"},
				"reasoning_effort": "none",
				"messages": [
					{"role": "system", "content": SYSTEM_PROMPT},
					{"role": "user", "content": user_text},
				],
			},
			timeout=30,
		)
	except requests.RequestException:
		frappe.logger("market_place").info("assistant page=%s status=error", page_key)
		frappe.throw(_("The assistant could not be reached"), frappe.ValidationError)
	frappe.logger("market_place").info("assistant page=%s status=%s", page_key, response.status_code)
	if response.status_code != 200:
		frappe.throw(_("The assistant could not be reached"), frappe.ValidationError)
	try:
		content = response.json()["choices"][0]["message"]["content"]
		plan = json.loads(content) if isinstance(content, str) else content
	except (ValueError, KeyError, IndexError, TypeError):
		frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
	if not isinstance(plan, dict):
		frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
	return plan


def _preflight(page_key, plan):
	theme = plan.get("theme") or {}
	page = plan.get("page") or {}
	if theme and not isinstance(theme, dict):
		frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
	if page and not isinstance(page, dict):
		frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
	for field in theme:
		if field not in THEME_KEYS:
			frappe.throw(_("This theme field cannot be changed here"), frappe.ValidationError)
	for field in page:
		if field not in PAGE_FIELDS:
			frappe.throw(_("This page field cannot be changed here"), frappe.ValidationError)
	for label in ("header", "footer"):
		rows = plan.get(label) or []
		if rows and not isinstance(rows, list):
			frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
		_check_rows(rows)
	sections = plan.get("sections") or []
	if sections and not isinstance(sections, list):
		frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
	for section in sections:
		if not isinstance(section, dict) or not section.get("name") or not isinstance(section.get("contents"), list):
			frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
		if not frappe.db.exists("Component Instance", section["name"]):
			frappe.throw(_("Choose a section on this page"), frappe.ValidationError)
		doc = frappe.get_doc("Component Instance", section["name"])
		if doc.is_global or doc.page != page_key:
			frappe.throw(_("This section belongs to one page"), frappe.ValidationError)
		_check_rows(section["contents"])
	actions = plan.get("actions") or []
	if actions and not isinstance(actions, list):
		frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
	for action in actions:
		_check_action(page_key, action)


def _check_action(page_key, action):
	if not isinstance(action, dict):
		frappe.throw(_("This assistant action is not available"), frappe.ValidationError)
	op = action.get("op")
	if op == "add":
		component_type = action.get("component_type")
		if component_type not in ADD_TYPES:
			frappe.throw(_("This section cannot be added here"), frappe.ValidationError)
		allowed = frappe.db.get_value("Component Type", component_type, "allowed_pages") or ""
		pages = [item.strip() for item in allowed.split(",") if item.strip()]
		if pages and page_key not in pages:
			frappe.throw(_("This section cannot be added to this page"), frappe.ValidationError)
		if action.get("contents"):
			_check_rows(action["contents"])
		return
	if op in ("remove", "hide", "move"):
		name = action.get("name")
		if not name or not frappe.db.exists("Component Instance", name):
			frappe.throw(_("Choose a section on this page"), frappe.ValidationError)
		doc = frappe.get_doc("Component Instance", name)
		if doc.is_global or doc.page != page_key:
			frappe.throw(_("This section belongs to one page"), frappe.ValidationError)
		if op != "move" and _protected(doc):
			frappe.throw(_("This section stays on the page"), frappe.ValidationError)
		if op == "move" and action.get("direction") not in ("up", "down"):
			frappe.throw(_("This assistant action is not available"), frappe.ValidationError)
		if op == "hide" and cint(action.get("hidden")) not in (0, 1):
			frappe.throw(_("This assistant action is not available"), frappe.ValidationError)
		return
	frappe.throw(_("This assistant action is not available"), frappe.ValidationError)


def _run_action(page_key, action):
	op = action.get("op")
	if op == "add":
		created = add_section(page_key, action["component_type"])
		if action.get("contents"):
			save_draft(page_key, [{"name": created["name"], "contents": action["contents"]}])
		return
	if op == "remove":
		remove_section(action["name"])
		return
	if op == "hide":
		set_section_hidden(action["name"], action.get("hidden"))
		return
	move_section(action["name"], action["direction"])


def _protected(doc):
	return doc.component_type == "product_grid" and doc.page == "shop"


def _check_rows(rows):
	known_images = _known_images()
	for row in rows:
		if not isinstance(row, dict) or not row.get("field_key") or row.get("language") not in ("ar", "en"):
			frappe.throw(_("The assistant returned an unreadable plan"), frappe.ValidationError)
		text = row.get("text_value") or ""
		if "<" in text:
			frappe.throw(_("Enter plain text"), frappe.ValidationError)
		if row.get("link_value"):
			validate_link(row.get("link_value"))
		if row.get("select_value") and not _select_allowed(row.get("select_value")):
			frappe.throw(_("Choose a value that already exists on the site"), frappe.ValidationError)
		if row.get("image_value") and not _image_allowed(row.get("image_value"), known_images):
			frappe.throw(_("Choose an image that is already on the site"), frappe.ValidationError)


def _select_allowed(value):
	if value in ICONS:
		return True
	if frappe.db.exists("Item Group", value) or frappe.db.exists("Brand", value):
		return True
	item = frappe.db.get_value("Item", value, ["disabled", "is_sales_item", "show_on_website"], as_dict=True)
	return bool(item and not item.disabled and item.is_sales_item and item.show_on_website)


def _image_allowed(value, known):
	if value in known:
		return True
	if value.startswith("/assets/market_place/placeholders/"):
		return True
	return value.startswith("/files/") and bool(frappe.db.exists("File", {"file_url": value}))


def _known_images():
	images = set(_placeholder_paths())
	for name in frappe.get_all("Component Instance", pluck="name"):
		for row in _stored_rows(frappe.get_doc("Component Instance", name)):
			if row.get("image_value"):
				images.add(row["image_value"])
	return images


def _merged(component_type, updates):
	name = frappe.db.get_value("Component Instance", {"component_type": component_type, "is_global": 1}, "name")
	doc = frappe.get_doc("Component Instance", name)
	return _merge_rows(_stored_rows(doc), updates)


def _merge_rows(existing, updates):
	merged = [dict(row) for row in existing]
	index = {
		(row.get("field_key"), row.get("row_key") or "", row.get("language")): position
		for position, row in enumerate(merged)
	}
	for update in updates:
		key = (update.get("field_key"), update.get("row_key") or "", update.get("language"))
		if key in index:
			current = merged[index[key]]
			for field in VALUE_FIELDS:
				if field in update:
					current[field] = update.get(field)
			continue
		merged.append({field: update.get(field) for field in ROW_FIELDS if field in update or field in ("field_key", "row_key", "language")})
	return merged


def _stored_rows(doc):
	return [{field: row.get(field) for field in ROW_FIELDS} for row in doc.contents or []]


def _theme_value(field, value):
	if field == "english_enabled":
		return 1 if cint(value) else 0
	if field == "base_font_size":
		return cint(value)
	return value


def _reply(value):
	return (value or "").strip()[:500]


def _state(page_key):
	theme = frappe.get_doc("Site Theme")
	page = frappe.get_doc("Site Page", page_key)
	sections = []
	for name in frappe.get_all(
		"Component Instance",
		filters={"page": page_key, "is_global": 0},
		order_by="sort_order asc, creation asc",
		pluck="name",
	):
		doc = frappe.get_doc("Component Instance", name)
		sections.append(
			{
				"name": doc.name,
				"component_type": doc.component_type,
				"hidden": cint(doc.hidden),
				"sort_order": cint(doc.sort_order),
				"contents": _compact_rows(doc),
			}
		)
	return {
		"page_key": page_key,
		"theme": {field: theme.get(field) for field in THEME_KEYS},
		"page": {field: page.get(field) for field in PAGE_FIELDS},
		"sections": sections,
		"header": _compact_rows(_global_doc("header")),
		"footer": _compact_rows(_global_doc("footer")),
		"item_groups": frappe.get_all("Item Group", pluck="name", limit=40, order_by="name asc"),
		"brands": frappe.get_all("Brand", pluck="name", limit=20, order_by="name asc"),
		"items": _listed_items(),
		"icons": list(ICONS),
		"images": sorted(_known_images()),
	}


def _global_doc(component_type):
	name = frappe.db.get_value("Component Instance", {"component_type": component_type, "is_global": 1}, "name")
	return frappe.get_doc("Component Instance", name) if name else None


def _compact_rows(doc):
	if not doc:
		return []
	rows = []
	for row in _stored_rows(doc):
		compact = {"field_key": row.get("field_key"), "row_key": row.get("row_key") or "", "language": row.get("language")}
		for field in VALUE_FIELDS:
			if row.get(field) not in (None, ""):
				compact[field] = row.get(field)
		rows.append(compact)
	return rows


def _listed_items():
	filters = {"disabled": 0, "is_sales_item": 1}
	if frappe.get_meta("Item").has_field("show_on_website"):
		filters["show_on_website"] = 1
	return frappe.get_all("Item", filters=filters, pluck="name", limit=20, order_by="modified desc")


def _placeholder_paths():
	folder = Path(frappe.get_app_path("market_place")) / "public" / "placeholders"
	if not folder.exists():
		return []
	return [f"/assets/market_place/placeholders/{path.name}" for path in sorted(folder.iterdir()) if path.is_file()]


def _fit(message, state):
	message = (message or "")[:MESSAGE_LIMIT]
	payload = copy.deepcopy(state)
	for _step in range(40):
		user_text = _user_text(message, payload)
		if _tokens(SYSTEM_PROMPT) + _tokens(user_text) <= TOKEN_LIMIT:
			return user_text
		if not _shrink(payload):
			break
	return _user_text(message, {"page_key": payload.get("page_key"), "theme": payload.get("theme")})


def _shrink(payload):
	if not payload.get("_text_trimmed") and _truncate_text(payload, 80):
		payload["_text_trimmed"] = 1
		return True
	payload["_text_trimmed"] = 1
	for key in ("items", "brands", "item_groups"):
		rows = payload.get(key) or []
		if len(rows) > 5:
			payload[key] = rows[:5]
			return True
	if payload.get("footer"):
		payload["footer"] = []
		return True
	if payload.get("header"):
		payload["header"] = []
		return True
	for section in reversed(payload.get("sections") or []):
		if section.get("contents"):
			section["contents"] = []
			return True
	sections = payload.get("sections") or []
	if len(sections) > 1:
		payload["sections"] = sections[:1]
		return True
	return False


def _truncate_text(payload, limit):
	changed = False

	def walk(rows):
		nonlocal changed
		for row in rows or []:
			for field in ("text_value", "rich_value", "image_alt_text"):
				value = row.get(field)
				if isinstance(value, str) and len(value) > limit:
					row[field] = value[:limit]
					changed = True

	walk(payload.get("header"))
	walk(payload.get("footer"))
	for section in payload.get("sections") or []:
		walk(section.get("contents"))
	return changed


def _user_text(message, payload):
	clean = {key: value for key, value in payload.items() if not str(key).startswith("_")}
	return f"{message}\n{json.dumps(clean, ensure_ascii=False, default=str)}"


def _tokens(text):
	return len(text or "") // 4


def _api_key():
	conf = str(frappe.conf.get("groq_api_key") or "").strip()
	if conf:
		return conf
	env = (os.environ.get("GROQ_API_KEY") or "").strip()
	if env:
		return env
	return _agent_value("GROQ_API_KEY")


def _model():
	env = (os.environ.get("GROQ_MODEL") or "").strip()
	if env:
		return env
	return _agent_value("GROQ_MODEL") or DEFAULT_MODEL


def _agent_value(name):
	path = Path(frappe.get_app_path("market_place")).resolve().parent / "agent.md"
	if not path.exists():
		return ""
	prefix = f"{name}="
	for line in path.read_text(encoding="utf-8").splitlines():
		if line.startswith(prefix):
			return line.split("=", 1)[1].strip()
	return ""
