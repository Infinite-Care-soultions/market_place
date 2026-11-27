# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""CR-03: the builder contract for group repeaters, pickers, and warnings."""

import frappe
from frappe.tests.utils import FrappeTestCase

from market_place.builder import get_builder_state, render_draft, save_draft, save_global, section_warnings
from market_place.publish import _component_payload
from market_place.validation import ICONS


class TestCR03Builder(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def test_state_carries_icons_groups_and_warnings(self):
		state = get_builder_state()
		self.assertEqual(state["icons"], list(ICONS))
		hero = next(row for row in state["component_types"] if row["type_key"] == "hero")
		slides = next(field for field in hero["field_definitions"] if field["key"] == "slides")
		self.assertEqual(slides["value_type"], "group")
		self.assertEqual((slides["min_rows"], slides["max_rows"]), (1, 8))
		for row in state["sections"]["home"] + [state["header"], state["footer"]]:
			self.assertIsInstance(row["warnings"], list)

	def test_group_rows_follow_sort_order(self):
		"""The builder sends sort_order from the card position. Table order must not win."""
		name = self._section("product_tabs")
		groups = [self._group(), self._group(), self._group()]
		rows = [{"field_key": "title", "row_key": "", "language": "ar", "text_value": "عروض"}]
		# Table order a, b, c. Card order c, a, b.
		for row_key, group, position in (("a", groups[0], 1), ("b", groups[1], 2), ("c", groups[2], 0)):
			rows += [
				{"field_key": "tabs.tab_label", "row_key": row_key, "language": "ar", "sort_order": position, "text_value": row_key},
				{"field_key": "tabs.item_group", "row_key": row_key, "language": "ar", "sort_order": position, "select_value": group},
			]
		save_draft("home", [{"name": name, "contents": rows}])
		tabs = _component_payload(frappe.get_doc("Component Instance", name), strict=False)["fields"]["tabs"]
		self.assertEqual([tab["row_key"] for tab in tabs], ["c", "a", "b"])

	def test_reference_values_are_validated_in_select_value(self):
		name = self._section("brand_strip")
		rows = [
			{"field_key": f"brands.brand", "row_key": f"r{index}", "language": "ar", "select_value": "No Such Brand"}
			for index in range(3)
		]
		with self.assertRaises(frappe.ValidationError):
			save_draft("home", [{"name": name, "contents": rows}])

	def test_icon_must_come_from_the_shipped_set(self):
		name = self._section("features_row")
		rows = [{"field_key": "title", "row_key": "", "language": "ar", "text_value": "مميزات"}]
		for index, icon in enumerate(("paw", "not-an-icon")):
			rows += [
				{"field_key": "badges.icon", "row_key": f"b{index}", "language": "ar", "select_value": icon},
				{"field_key": "badges.title", "row_key": f"b{index}", "language": "ar", "text_value": "نص"},
			]
		with self.assertRaises(frappe.ValidationError):
			save_draft("home", [{"name": name, "contents": rows}])

	def test_warnings_for_counts_alt_text_and_missing_refs(self):
		brands = [self._brand() for _ in range(3)]
		name = self._section("brand_strip")
		rows = [
			{"field_key": "brands.brand", "row_key": f"r{index}", "language": "ar", "select_value": brand}
			for index, brand in enumerate(brands)
		]
		save_draft("home", [{"name": name, "contents": rows}])
		frappe.delete_doc("Brand", brands[0], force=1)
		warnings = section_warnings(frappe.get_doc("Component Instance", name))
		self.assertTrue(any(brands[0] in message for message in warnings), warnings)

		header = frappe.get_doc("Component Instance", {"component_type": "header", "is_global": 1})
		contents = [row.as_dict() for row in header.contents if not row.field_key.startswith("departments.")]
		contents += [
			{"field_key": "departments.item_group", "row_key": "d1", "language": "ar", "select_value": self._group()},
			{"field_key": "departments.featured_image", "row_key": "d1", "language": "ar", "image_value": "/files/dept.png"},
		]
		save_global("header", contents)
		warnings = section_warnings(frappe.get_doc("Component Instance", header.name))
		self.assertTrue(any("Arabic alt text" in message for message in warnings), warnings)

		# A new draft section may be saved with no rows. The builder warns about it.
		empty = self._section("product_tabs")
		warnings = section_warnings(frappe.get_doc("Component Instance", empty))
		self.assertTrue(any("at least 2" in message for message in warnings), warnings)

		# Two valid tabs whose groups have no listed products: the section will not render.
		tabs = self._section("product_tabs")
		contents = [{"field_key": "title", "row_key": "", "language": "ar", "text_value": "عروض"}]
		for row_key in ("t1", "t2"):
			contents += [
				{"field_key": "tabs.tab_label", "row_key": row_key, "language": "ar", "text_value": row_key},
				{"field_key": "tabs.item_group", "row_key": row_key, "language": "ar", "select_value": self._group()},
			]
		save_draft("home", [{"name": tabs, "contents": contents}])
		warnings = section_warnings(frappe.get_doc("Component Instance", tabs))
		self.assertTrue(any("hidden on the public site" in message for message in warnings), warnings)

	def test_draft_preview_shows_the_mega_menu_from_the_catalog(self):
		parent = self._group(is_group=1)
		child = self._group(parent=parent)
		self._item(child)
		header = frappe.get_doc("Component Instance", {"component_type": "header", "is_global": 1})
		contents = [row.as_dict() for row in header.contents if not row.field_key.startswith("departments.")]
		contents.append({"field_key": "departments.item_group", "row_key": "d1", "language": "ar", "select_value": parent})
		save_global("header", contents)
		html = render_draft("home", "ar")
		self.assertIn(parent, html)
		self.assertIn(child, html)

	# helpers

	def _section(self, component_type):
		return frappe.get_doc(
			{
				"doctype": "Component Instance",
				"component_type": component_type,
				"page": "home",
				"is_global": 0,
				"hidden": 0,
				"sort_order": 90,
				"padding_size": "Medium",
			}
		).insert().name

	def _group(self, is_group=0, parent=None):
		name = "CR3 " + frappe.generate_hash(length=6)
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": name,
				"parent_item_group": parent or "All Item Groups",
				"is_group": is_group,
			}
		).insert()
		return name

	def _brand(self):
		name = "CR3 Brand " + frappe.generate_hash(length=6)
		frappe.get_doc({"doctype": "Brand", "brand": name}).insert()
		return name

	def _item(self, group):
		code = "CR3-" + frappe.generate_hash(length=8)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"show_on_website": 1,
			}
		).insert()
		return code
