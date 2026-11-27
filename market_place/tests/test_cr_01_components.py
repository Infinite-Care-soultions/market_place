# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import os

import frappe
from frappe.tests.utils import FrappeTestCase

from market_place.component_specs import validate_publish_section
from market_place.patches.v1_0.upgrade_storefront_components import execute
from market_place.publish import build_snapshot
from market_place.validation import ICONS
from market_place.tests.seed_state import restore_shipped_seed


class TestCR01Components(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		restore_shipped_seed()

	def test_shipped_icons_match_the_allowed_set(self):
		self.assertEqual(len(ICONS), 16)
		folder = os.path.join(frappe.get_app_path("market_place"), "public", "icons")
		for name in ICONS:
			self.assertTrue(os.path.isfile(os.path.join(folder, f"{name}.svg")), name)

	def test_legacy_component_types_remain(self):
		for name in ("category_grid", "product_grid", "image_text", "rich_text", "banner"):
			self.assertTrue(frappe.db.exists("Component Type", name), name)
		for name in ("category_strip", "product_carousel", "promo_banner_grid", "product_tabs", "brand_strip"):
			self.assertTrue(frappe.db.exists("Component Type", name), name)

	def test_migration_keeps_content_and_can_run_twice(self):
		header = self._global("header")
		hero = frappe.db.get_value("Component Instance", {"page": "home", "component_type": "hero"}, "name")
		title = self._text(header, "title", "ar")
		hero_title = self._text(hero, "title", "ar")
		shop = frappe.db.get_value("Component Instance", {"page": "shop", "component_type": "product_grid"}, "name")
		extra_hero = self._section("home", "hero", "عنوان مؤقت", "Temp hero")
		category = self._section("home", "category_grid", "تصنيفات", "Categories")
		about_grid = self._section("about", "product_grid", "منتجات", "Products", ignore_validate=True)

		execute()
		execute()

		self.assertEqual(self._text(header, "title", "ar"), title)
		self.assertEqual(self._text(header, "announcement_text", "ar"), title)
		self.assertEqual(self._text(header, "search_placeholder", "ar"), "ابحث عن منتج")
		self.assertEqual(self._text(header, "search_placeholder", "en"), "Search products")
		self.assertEqual(self._keys(header, "departments.item_group"), ["dept-1"])
		self.assertEqual(self._text(hero, "title", "ar"), hero_title)
		self.assertEqual(self._text(hero, "slides.headline", "ar"), hero_title)
		self.assertEqual(set(self._keys(hero, "slides.headline")), {"slide-1"})
		self.assertEqual(self._text(extra_hero, "slides.headline", "ar"), "عنوان مؤقت")
		self.assertEqual(set(self._keys(extra_hero, "slides.headline")), {"slide-1"})
		self.assertEqual(frappe.db.get_value("Component Instance", category, "component_type"), "category_strip")
		self.assertEqual(frappe.db.get_value("Component Instance", category, "hidden"), 1)
		self.assertEqual(self._text(category, "title", "ar"), "تصنيفات")
		self.assertEqual(frappe.db.get_value("Component Instance", about_grid, "component_type"), "product_carousel")
		self.assertEqual(self._select(about_grid, "source"), "newest")
		self.assertEqual(len(self._keys(about_grid, "source")), 1)
		self.assertEqual(frappe.db.get_value("Component Instance", shop, "component_type"), "product_grid")

	def test_too_many_departments_are_rejected(self):
		doc = frappe.get_doc("Component Instance", self._global("header"))
		group = self._select(doc.name, "departments.item_group")
		for index in range(2, 10):
			doc.append(
				"contents",
				{
					"field_key": "departments.item_group",
					"row_key": f"dept-{index}",
					"language": "ar",
					"select_value": group,
				},
			)
		with self.assertRaises(frappe.ValidationError) as caught:
			doc.save()
		self.assertIn("8", str(caught.exception))

	def test_text_limits_icons_products_and_markup(self):
		header = frappe.get_doc("Component Instance", self._global("header"))
		self._set_text(header, "announcement_text", "ar", "ا" * 121)
		with self.assertRaises(frappe.ValidationError):
			header.save()

		header = frappe.get_doc("Component Instance", self._global("header"))
		self._set_text(header, "announcement_text", "ar", "<b>عرض</b>")
		with self.assertRaises(frappe.ValidationError):
			header.save()

		features = self._section("home", "features_row", "مميزات", "Features")
		features_doc = frappe.get_doc("Component Instance", features)
		features_doc.append("contents", {"field_key": "badges.icon", "row_key": "a", "language": "ar", "select_value": "sparkle"})
		features_doc.append("contents", {"field_key": "badges.title", "row_key": "a", "language": "ar", "text_value": "واحد"})
		features_doc.append("contents", {"field_key": "badges.icon", "row_key": "b", "language": "ar", "select_value": "paw"})
		features_doc.append("contents", {"field_key": "badges.title", "row_key": "b", "language": "ar", "text_value": "اثنان"})
		with self.assertRaises(frappe.ValidationError) as caught:
			features_doc.save()
		self.assertIn("icon", str(caught.exception).lower())

		group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "CR-" + frappe.generate_hash(length=6),
				"item_name": "Hidden product",
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"show_on_website": 0,
			}
		).insert()
		carousel = self._section("home", "product_carousel", "يدوي", "Manual")
		carousel_doc = frappe.get_doc("Component Instance", carousel)
		carousel_doc.append("contents", {"field_key": "source", "row_key": "", "language": "ar", "select_value": "manual"})
		carousel_doc.append(
			"contents",
			{
				"field_key": "products.product",
				"row_key": "p1",
				"language": "ar",
				"select_value": item.name,
			},
		)
		with self.assertRaises(frappe.ValidationError):
			carousel_doc.save()

	def test_category_counts_and_hero_alt_text(self):
		group = frappe.db.get_value("Item Group", {}, "name")
		short = self._section("home", "category_strip", "قصيرة", "Short")
		short_doc = frappe.get_doc("Component Instance", short)
		short_doc.append(
			"contents",
			{"field_key": "categories.item_group", "row_key": "c1", "language": "ar", "select_value": group},
		)
		with self.assertRaises(frappe.ValidationError) as caught:
			short_doc.save()
		self.assertIn("3", str(caught.exception))

		empty = frappe.get_doc(
			{
				"doctype": "Component Instance",
				"component_type": "category_strip",
				"page": "home",
				"is_global": 0,
				"hidden": 0,
				"sort_order": 8,
				"padding_size": "Medium",
			}
		).insert()
		with self.assertRaises(frappe.ValidationError):
			validate_publish_section(empty)

		hidden = frappe.get_doc(
			{
				"doctype": "Component Instance",
				"component_type": "category_strip",
				"page": "home",
				"is_global": 0,
				"hidden": 1,
				"sort_order": 8,
				"padding_size": "Medium",
			}
		).insert()
		validate_publish_section(hidden)

		hero_name = frappe.db.get_value("Component Instance", {"page": "home", "component_type": "hero"}, "name")
		hero = frappe.get_doc("Component Instance", hero_name)
		hero.append(
			"contents",
			{
				"field_key": "slides.image_desktop",
				"row_key": "slide-alt",
				"language": "ar",
				"image_value": "/files/cr-slide.png",
			},
		)
		with self.assertRaises(frappe.ValidationError) as caught:
			hero.save()
		self.assertIn("alt", str(caught.exception).lower())

	def test_header_publish_gate(self):
		doc = frappe.get_doc("Component Instance", self._global("header"))
		doc.contents = [row for row in doc.contents if not (row.field_key or "").startswith("departments.")]
		with self.assertRaises(frappe.ValidationError) as caught:
			validate_publish_section(doc)
		self.assertIn("department", str(caught.exception).lower())

		group_name = "CR Group " + frappe.generate_hash(length=4)
		group = frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": group_name, "parent_item_group": "All Item Groups"}
		).insert()
		header = frappe.get_doc("Component Instance", self._global("header"))
		original = self._select(header.name, "departments.item_group")
		try:
			for row in header.contents:
				if row.field_key == "departments.item_group":
					row.select_value = group.name
			header.save()
			frappe.delete_doc("Item Group", group.name, ignore_permissions=True)
			with self.assertRaises(frappe.ValidationError) as caught:
				build_snapshot()
			self.assertIn("department", str(caught.exception).lower())
		finally:
			header = frappe.get_doc("Component Instance", self._global("header"))
			for row in header.contents:
				if row.field_key == "departments.item_group":
					row.select_value = original
			header.save()

	def _global(self, component_type):
		return frappe.db.get_value("Component Instance", {"component_type": component_type, "is_global": 1}, "name")

	def _section(self, page, component_type, arabic, english, ignore_validate=False):
		doc = frappe.get_doc(
			{
				"doctype": "Component Instance",
				"component_type": component_type,
				"page": page,
				"is_global": 0,
				"hidden": 0,
				"sort_order": 7,
				"padding_size": "Medium",
				"contents": [
					{"field_key": "title", "row_key": "", "language": "ar", "text_value": arabic},
					{"field_key": "title", "row_key": "", "language": "en", "text_value": english},
				],
			}
		)
		if ignore_validate:
			doc.flags.ignore_validate = True
		doc.insert(ignore_permissions=True)
		return doc.name

	def _text(self, parent, field_key, language):
		return frappe.db.get_value(
			"Component Content",
			{"parent": parent, "field_key": field_key, "language": language},
			"text_value",
		)

	def _select(self, parent, field_key):
		return frappe.db.get_value(
			"Component Content",
			{"parent": parent, "field_key": field_key, "language": "ar"},
			"select_value",
		)

	def _keys(self, parent, field_key):
		return frappe.get_all(
			"Component Content",
			filters={"parent": parent, "field_key": field_key},
			pluck="row_key",
			order_by="row_key asc",
		)

	def _set_text(self, doc, field_key, language, value):
		for row in doc.contents:
			if row.field_key == field_key and row.language == language:
				row.text_value = value
				return
		doc.append("contents", {"field_key": field_key, "row_key": "", "language": language, "text_value": value})
