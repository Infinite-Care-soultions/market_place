# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import cint

from market_place.assistant import (
	SYSTEM_PROMPT,
	_api_key,
	_fit,
	_model,
	_tokens,
	apply_plan,
	suggest_changes,
)
from market_place.builder import save_draft


class TestAssistant(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def test_guest_cannot_ask(self):
		frappe.set_user("Guest")
		with patch("market_place.assistant._call_groq", side_effect=AssertionError("called")):
			with self.assertRaises(frappe.PermissionError):
				suggest_changes("change the color", "home")

	def test_missing_key_does_not_call_groq(self):
		with patch("market_place.assistant._api_key", return_value=""):
			with patch("market_place.assistant._call_groq", side_effect=AssertionError("called")):
				with self.assertRaises(frappe.ValidationError) as caught:
					suggest_changes("change the color", "home")
		self.assertIn("مفتاح", str(caught.exception))

	def test_theme_change_stays_a_draft_and_hides_the_key(self):
		color = frappe.db.get_single_value("Site Theme", "primary_color")
		version = cint(frappe.db.get_single_value("Website Publication", "version"))
		snapshot = frappe.db.get_single_value("Website Publication", "snapshot") or ""
		plan = {
			"reply_ar": "تم تغيير اللون",
			"reply_en": "Color updated",
			"theme": {"primary_color": "#123456"},
		}
		try:
			with patch("market_place.assistant._call_groq", return_value=plan):
				result = suggest_changes("change the primary color", "home")
			key = _api_key()
			self.assertTrue(result["applied"])
			self.assertFalse(key and key in json.dumps(result))
			self.assertFalse(key and key in SYSTEM_PROMPT)
			self.assertEqual(frappe.db.get_single_value("Site Theme", "primary_color"), "#123456")
			self.assertEqual(cint(frappe.db.get_single_value("Website Publication", "version")), version)
			self.assertEqual(frappe.db.get_single_value("Website Publication", "snapshot") or "", snapshot)
		finally:
			frappe.set_user("Administrator")
			frappe.db.set_value("Site Theme", "Site Theme", "primary_color", color)

	def test_invalid_color_is_rejected(self):
		color = frappe.db.get_single_value("Site Theme", "primary_color")
		with self.assertRaises(frappe.ValidationError):
			apply_plan("home", {"theme": {"primary_color": "red"}})
		self.assertEqual(frappe.db.get_single_value("Site Theme", "primary_color"), color)

	def test_unreadable_plan_writes_nothing(self):
		color = frappe.db.get_single_value("Site Theme", "primary_color")

		def fake_post(*args, **kwargs):
			class Response:
				status_code = 200

				def json(self):
					return {"choices": [{"message": {"content": "hello"}}]}

			return Response()

		with patch("market_place.assistant.requests.post", fake_post):
			with self.assertRaises(frappe.ValidationError):
				suggest_changes("change the font size", "home")
		self.assertEqual(frappe.db.get_single_value("Site Theme", "primary_color"), color)

	def test_component_text_is_saved_on_the_draft(self):
		hero = frappe.db.get_value("Component Instance", {"page": "home", "component_type": "hero"}, "name")
		doc = frappe.get_doc("Component Instance", hero)
		original = [
			{field: row.get(field) for field in (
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
			)}
			for row in doc.contents
		]
		version = cint(frappe.db.get_single_value("Website Publication", "version"))
		try:
			apply_plan(
				"home",
				{
					"reply_ar": "تم تغيير العنوان",
					"reply_en": "Title updated",
					"sections": [
						{
							"name": hero,
							"contents": [
								{"field_key": "title", "row_key": "", "language": "ar", "text_value": "عنوان المساعد"}
							],
						}
					],
				},
			)
			doc.reload()
			titles = [row.text_value for row in doc.contents if row.field_key == "title" and row.language == "ar"]
			self.assertIn("عنوان المساعد", titles)
			self.assertEqual(cint(frappe.db.get_single_value("Website Publication", "version")), version)
		finally:
			frappe.set_user("Administrator")
			save_draft("home", [{"name": hero, "contents": original}])

	def test_shop_grid_cannot_be_removed(self):
		name = frappe.db.get_value("Component Instance", {"page": "shop", "component_type": "product_grid"}, "name")
		self.assertTrue(name)
		with self.assertRaises(frappe.ValidationError):
			apply_plan("shop", {"actions": [{"op": "remove", "name": name}]})
		self.assertTrue(frappe.db.exists("Component Instance", name))

	def test_prompt_stays_within_the_token_limit(self):
		state = {
			"page_key": "home",
			"theme": {"primary_color": "#0F6E56"},
			"header": [{"text_value": "x" * 5000}],
			"footer": [{"text_value": "y" * 5000}],
			"sections": [{"name": f"s{index}", "contents": [{"text_value": "z" * 4000}]} for index in range(20)],
			"items": [f"ITEM-{index}" for index in range(30)],
			"brands": [f"BRAND-{index}" for index in range(30)],
			"item_groups": [f"GROUP-{index}" for index in range(30)],
		}
		text = _fit("change the color", state)
		self.assertLessEqual(_tokens(SYSTEM_PROMPT) + _tokens(text), 7000)
		self.assertNotIn("gsk_", text)

	def test_groq_request_has_no_tools(self):
		captured = {}

		def fake_post(url, headers, json, timeout):
			captured["url"] = url
			captured["json"] = json
			captured["authorization"] = headers.get("Authorization")

			class Response:
				status_code = 200

				def json(self):
					return {"choices": [{"message": {"content": '{"reply_ar":"تم","reply_en":"Done"}'}}]}

			return Response()

		with patch("market_place.assistant.requests.post", fake_post):
			suggest_changes("make the font size 18", "home")
		self.assertEqual(captured["url"], "https://api.groq.com/openai/v1/chat/completions")
		self.assertEqual(captured["json"]["model"], _model())
		self.assertEqual(captured["json"]["temperature"], 0.2)
		self.assertEqual(captured["json"]["reasoning_effort"], "none")
		self.assertNotIn("tools", captured["json"])
		self.assertTrue(captured["authorization"].startswith("Bearer "))
		self.assertNotIn(captured["authorization"], captured["json"]["messages"][1]["content"])
