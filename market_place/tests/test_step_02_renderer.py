# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import set_request
from frappe.website.serve import get_response_content

from market_place.publish import publish
from market_place.renderer import clear_renderer_cache
from market_place.tests.seed_state import restore_shipped_seed

DRAFT_HERO = "أهلاً بكم في متجر الحيوانات"
DRAFT_FOOTER = "جميع الحقوق محفوظة"
ENGLISH_HERO = "Welcome to the pet shop"


class TestStep02Renderer(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		restore_shipped_seed()
		clear_renderer_cache()

	def tearDown(self):
		clear_renderer_cache()
		super().tearDown()

	def test_placeholder_before_first_publish(self):
		self._clear_publication()
		frappe.set_user("Guest")
		html = self._render("/")
		self.assertIn("المتجر غير منشور بعد", html)
		self.assertNotIn(DRAFT_HERO, html)
		self.assertNotIn(ENGLISH_HERO, html)
		self.assertNotIn(DRAFT_FOOTER, html)

	def test_published_arabic_page(self):
		publish()
		html = self._render("/", "ar")
		self.assertIn('lang="ar"', html)
		self.assertIn('dir="rtl"', html)
		self.assertIn(DRAFT_HERO, html)
		self.assertIn("--mp-primary: #0F6E56;", html)

	def test_published_english_page(self):
		publish()
		html = self._render("/", "en")
		self.assertIn('lang="en"', html)
		self.assertIn('dir="ltr"', html)
		self.assertIn(ENGLISH_HERO, html)
		# The switcher offers the other language: an English page links back to Arabic.
		self.assertIn('href="?lang=ar"', html)

	def test_english_is_optional_when_disabled(self):
		theme = frappe.get_doc("Site Theme")
		theme.english_enabled = 0
		theme.save()
		removed = self._drop_language("en")
		try:
			publish()
			html = self._render("/", "en")
			self.assertIn('lang="ar"', html)
			self.assertNotIn('href="?lang=en"', html)
		finally:
			self._restore_rows(removed)
			theme = frappe.get_doc("Site Theme")
			theme.english_enabled = 1
			theme.save()

	def test_failed_publish_keeps_snapshot(self):
		publish()
		original = frappe.db.get_single_value("Website Publication", "snapshot")
		name = frappe.db.get_value(
			"Component Instance", {"page": "shop", "component_type": "product_grid"}, "name"
		)
		section = frappe.get_doc("Component Instance", name)
		section.hidden = 1
		section.save()
		try:
			with self.assertRaises(frappe.ValidationError):
				publish()
			self.assertEqual(frappe.db.get_single_value("Website Publication", "snapshot"), original)
			self.assertIn("منتجاتنا", self._render("/shop"))
		finally:
			section.hidden = 0
			section.save()

	def test_header_and_footer_render(self):
		publish()
		html = self._render("/about")
		self.assertIn('data-component="header"', html)
		self.assertIn('data-component="footer"', html)
		self.assertIn("متجر الحيوانات", html)
		self.assertIn(DRAFT_FOOTER, html)

	def test_hidden_section_is_omitted(self):
		section = frappe.get_doc(
			{
				"doctype": "Component Instance",
				"component_type": "category_grid",
				"page": "home",
				"is_global": 0,
				"sort_order": 2,
				"hidden": 1,
				"contents": [
					{"field_key": "title", "row_key": "", "language": "ar", "text_value": "HIDDEN-SECTION"},
					{"field_key": "title", "row_key": "", "language": "en", "text_value": "HIDDEN-SECTION"},
				],
			}
		).insert()
		try:
			publish()
			html = self._render("/")
			self.assertNotIn("HIDDEN-SECTION", html)
			self.assertIn(DRAFT_HERO, html)
		finally:
			frappe.delete_doc("Component Instance", section.name)

	def test_cache_is_cleared_after_publish(self):
		publish()
		self.assertIn(DRAFT_HERO, self._render("/"))
		hero = frappe.get_doc(
			"Component Instance",
			frappe.db.get_value("Component Instance", {"page": "home", "component_type": "hero"}, "name"),
		)
		original = {}
		for row in hero.contents:
			if row.field_key == "title":
				original[row.language] = row.text_value
				row.text_value = f"HERO-{row.language}"
		hero.save()
		try:
			publish()
			html = self._render("/")
			self.assertIn("HERO-ar", html)
			self.assertNotIn(DRAFT_HERO, html)
		finally:
			hero = frappe.get_doc("Component Instance", hero.name)
			for row in hero.contents:
				if row.field_key == "title" and row.language in original:
					row.text_value = original[row.language]
			hero.save()

	def _render(self, path, lang="ar"):
		frappe.set_user("Guest")
		set_request(method="GET", path=path, query_string=f"lang={lang}")
		try:
			return get_response_content(path)
		finally:
			frappe.set_user("Administrator")

	def _clear_publication(self):
		publication = frappe.get_doc("Website Publication", "Website Publication")
		publication.version = 0
		publication.snapshot = ""
		publication.snapshot_hash = ""
		publication.save(ignore_permissions=True)
		clear_renderer_cache()

	def _drop_language(self, language):
		removed = []
		for name in frappe.get_all("Component Instance", pluck="name"):
			doc = frappe.get_doc("Component Instance", name)
			kept = []
			for row in doc.contents:
				if row.language == language:
					removed.append((name, row.as_dict()))
				else:
					kept.append(row)
			doc.set("contents", kept)
			doc.save()
		return removed

	def _restore_rows(self, removed):
		for parent, row in removed:
			doc = frappe.get_doc("Component Instance", parent)
			payload = {
				key: value
				for key, value in row.items()
				if key
				not in {
					"name",
					"parent",
					"parentfield",
					"parenttype",
					"idx",
					"doctype",
					"owner",
					"creation",
					"modified",
					"modified_by",
					"docstatus",
				}
			}
			doc.append("contents", payload)
			doc.save()
