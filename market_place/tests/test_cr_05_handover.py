# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""CR-05: the remaining mandatory checks from CR-01 §12.

Browser checks (RTL, reduced motion, keyboard, layout shift) live in
`tests/browser/check_storefront.py`. This module covers the server side.
"""

import gzip
import os

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, set_request

from market_place.builder import render_draft, save_global
from market_place.component_specs import SPECS, validate_publish_section
from market_place.renderer import clear_renderer_cache, render_path, render_system
from market_place.storefront import add_to_cart, search_products, selling_price_list
from market_place.tests import test_step_05_checkout as step5


class TestCR05Limits(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.price_list = selling_price_list()

	# 2. Every count limit is enforced on save.

	def test_every_group_limit_is_rejected_on_save(self):
		checked = []
		for component_type, fields in SPECS.items():
			for spec in fields:
				if spec.get("value_type") != "group":
					continue
				maximum = spec.get("max_rows") or 0
				minimum = spec.get("min_rows") or 0
				if maximum:
					with self.assertRaises(frappe.ValidationError, msg=f"{component_type}.{spec['key']} max"):
						self._save(component_type, spec, maximum + 1)
					checked.append(f"{component_type}.{spec['key']}>{maximum}")
				if minimum > 1:
					with self.assertRaises(frappe.ValidationError, msg=f"{component_type}.{spec['key']} min"):
						self._save(component_type, spec, minimum - 1)
					checked.append(f"{component_type}.{spec['key']}<{minimum}")
		with self.assertRaises(frappe.ValidationError):
			self._save("header", SPECS["header"][-1], 0)
		self.assertGreaterEqual(len(checked), 16, checked)

	def test_a_row_count_inside_the_limits_saves(self):
		for component_type in ("hero", "product_tabs", "brand_strip", "features_row", "promo_banner_grid", "category_strip"):
			spec = next(field for field in SPECS[component_type] if field.get("value_type") == "group")
			self._save(component_type, spec, max(spec.get("min_rows") or 1, 1)).delete()

	# 3. Publish gate.

	def test_publish_needs_english_when_english_is_on(self):
		header = frappe.get_doc("Component Instance", {"component_type": "header", "is_global": 1})
		original = frappe.db.get_single_value("Site Theme", "english_enabled")
		try:
			frappe.db.set_single_value("Site Theme", "english_enabled", 1)
			for row in header.contents:
				if row.field_key == "search_placeholder" and row.language == "en":
					row.text_value = ""
			with self.assertRaises(frappe.ValidationError) as caught:
				validate_publish_section(header)
			self.assertIn("English", str(caught.exception))
		finally:
			frappe.db.set_single_value("Site Theme", "english_enabled", original)

	def test_publish_fails_when_a_deleted_group_empties_a_required_list(self):
		groups = [self._group() for _ in range(3)]
		doc = self._section(
			"category_strip",
			[{"field_key": "categories.item_group", "row_key": f"c{i}", "language": "ar", "select_value": g} for i, g in enumerate(groups)],
		)
		validate_publish_section(doc)
		frappe.delete_doc("Item Group", groups[0], force=1)
		with self.assertRaises(frappe.ValidationError) as caught:
			validate_publish_section(frappe.get_doc("Component Instance", doc.name))
		self.assertIn("3", str(caught.exception))

	def test_publish_gate_fails_without_departments_or_hero_alt_text(self):
		header = frappe.get_doc("Component Instance", {"component_type": "header", "is_global": 1})
		header.set("contents", [row for row in header.contents if not row.field_key.startswith("departments.")])
		with self.assertRaises(frappe.ValidationError):
			validate_publish_section(header)
		hero = self._section(
			"hero",
			[
				{"field_key": "slides.image_desktop", "row_key": "s1", "language": "ar", "image_value": "/files/s.png", "image_alt_text": "شريحة"},
			],
		)
		hero.contents[0].image_alt_text = ""
		with self.assertRaises(frappe.ValidationError):
			validate_publish_section(hero)

	# 4. The public mega menu reads only the published snapshot.

	def test_mega_menu_never_shows_draft_departments(self):
		if not frappe.db.get_single_value("Website Publication", "version"):
			self.skipTest("The site has no publication yet")
		parent = self._group(is_group=1, name="DRAFTDEPT " + frappe.generate_hash(length=5))
		child = self._group(parent=parent)
		self._item(child)
		header = frappe.get_doc("Component Instance", {"component_type": "header", "is_global": 1})
		contents = [row.as_dict() for row in header.contents if not row.field_key.startswith("departments.")]
		contents.append({"field_key": "departments.item_group", "row_key": "draft", "language": "ar", "select_value": parent})
		save_global("header", contents)
		clear_renderer_cache()
		try:
			self.assertIn(parent, render_draft("home", "ar"))
			self.assertNotIn(parent, render_path("index", "ar"))
			self.assertNotIn(child, render_path("index", "ar"))
		finally:
			clear_renderer_cache()

	# 7. A browser price is never shown or used.

	def test_browser_price_is_not_rendered(self):
		token = "PRC" + frappe.generate_hash(length=6)
		code = self._item(self._group(), name=f"{token} bowl", rate=40)
		listing = search_products(search=token, price=1, rate=1)["items"]
		self.assertEqual([flt(row["rate"]) for row in listing], [40.0])

		frappe.session.sid = frappe.generate_hash()
		try:
			add_to_cart(code, qty=2, price=1, rate=1)
			html, status = render_system("cart", "ar")
			self.assertEqual(status, 200)
			self.assertIn("40.00", html)
			self.assertIn('data-cart-total="80.00"', html)
			self.assertNotIn("1.00 ج.م", html)
		finally:
			frappe.cache().delete_value(f"market_place:cart:{frappe.session.sid}")

	# 12. JavaScript budget (layout shift is in the browser check).

	def test_storefront_script_fits_the_budget(self):
		path = os.path.join(frappe.get_app_path("market_place"), "public", "js", "storefront.js")
		with open(path, "rb") as handle:
			self.assertLessEqual(len(gzip.compress(handle.read())), 30 * 1024)

	# helpers

	def _save(self, component_type, spec, rows):
		contents = []
		for index in range(rows):
			for child in spec.get("fields") or []:
				contents.append(self._value(spec["key"], child, f"r{index}"))
		if spec["key"] == "products":
			contents.append({"field_key": "source", "row_key": "", "language": "ar", "select_value": "manual"})
		if component_type in ("header", "footer"):
			doc = frappe.get_doc("Component Instance", {"component_type": component_type, "is_global": 1})
			keep = [row.as_dict() for row in doc.contents if not row.field_key.startswith(spec["key"] + ".")]
			doc.set("contents", [])
			for row in keep + contents:
				doc.append("contents", {key: row.get(key) for key in ("field_key", "row_key", "language", "text_value", "rich_value", "image_value", "image_alt_text", "link_value", "select_value", "sort_order")})
			doc.save()
			return doc
		return self._section(component_type, contents)

	def _value(self, group, child, row_key):
		row = {"field_key": f"{group}.{child['key']}", "row_key": row_key, "language": "ar"}
		kind = child["value_type"]
		if kind == "text":
			row["text_value"] = "نص"
		elif kind == "link":
			row["link_value"] = "https://example.com/x" if child.get("https_only") else "/shop"
		elif kind == "image":
			row.update(image_value="/files/test.png", image_alt_text="صورة")
		elif kind == "select":
			row["select_value"] = child["select_options"][0]
		elif kind == "icon":
			row["select_value"] = "paw"
		elif kind == "item_group":
			row["select_value"] = self._shared("group", self._group)
		elif kind == "brand":
			row["select_value"] = self._shared("brand", self._brand)
		elif kind == "product":
			row["select_value"] = self._shared("product", lambda: self._item(self._group()))
		return row

	def _shared(self, kind, factory):
		cache = self.__dict__.setdefault("_refs", {})
		if kind not in cache:
			cache[kind] = factory()
		return cache[kind]

	def _section(self, component_type, contents):
		return frappe.get_doc(
			{
				"doctype": "Component Instance",
				"component_type": component_type,
				"page": "home",
				"is_global": 0,
				"hidden": 0,
				"sort_order": 95,
				"padding_size": "Medium",
				"contents": contents,
			}
		).insert()

	def _group(self, is_group=0, parent=None, name=None):
		name = name or "CR5 " + frappe.generate_hash(length=6)
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent or "All Item Groups", "is_group": is_group}
		).insert()
		return name

	def _brand(self):
		name = "CR5 Brand " + frappe.generate_hash(length=6)
		frappe.get_doc({"doctype": "Brand", "brand": name}).insert()
		return name

	def _item(self, group, name=None, rate=None):
		code = "CR5-" + frappe.generate_hash(length=8)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": name or code,
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"show_on_website": 1,
			}
		).insert()
		if rate is not None:
			frappe.get_doc(
				{"doctype": "Item Price", "item_code": code, "price_list": self.price_list, "price_list_rate": rate}
			).insert()
		return code


class TestCR05DeliveryCookie(step5.TestStep05Checkout):
	"""8. The delivery-location cookie never changes the checkout fee.

	It reuses the Step 5 checkout fixture (company, warehouse, fee rows, cleanup).
	The inherited Step 5 tests are switched off below so they run only in their own module.
	"""

	def setUp(self):
		super().setUp()
		settings = frappe.get_doc("Shop Settings")
		for row in settings.shipping_fees:
			if row.governorate == "giza":
				row.enabled, row.fee = 1, 99
		settings.save()

	def tearDown(self):
		frappe.local.request = None
		super().tearDown()

	def test_checkout_fee_follows_the_submitted_governorate(self):
		item = self._stocked_item(rate=25)
		set_request(method="GET", path="/checkout", headers={"Cookie": "mp_governorate=giza"})
		result = self._order(item, governorate="cairo")
		order = frappe.get_doc("Sales Order", result["sales_order"])
		shipping = [row for row in order.taxes if row.description == "Shipping"]
		self.assertEqual([flt(row.tax_amount) for row in shipping], [40.0])
		self.assertEqual(order.governorate, "cairo")
		self.assertEqual(flt(order.items[0].rate), 25)


for _name in dir(step5.TestStep05Checkout):
	if _name.startswith("test_"):
		setattr(TestCR05DeliveryCookie, _name, None)
