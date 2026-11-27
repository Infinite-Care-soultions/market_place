# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import gzip
import os

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import set_request
from frappe.website.serve import get_response_content

from market_place.catalog_blocks import department_menu, section_visible
from market_place.install import seed
from market_place.publish import publish
from market_place.renderer import clear_renderer_cache
from market_place.storefront import NEW_ITEM_DAYS, search_products
from market_place.tests.seed_state import restore_shipped_seed


class TestCR02Storefront(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		restore_shipped_seed()
		clear_renderer_cache()

	def test_home_renders_the_marketplace_chrome(self):
		publish()
		html = self._html("/")
		self.assertIn('dir="rtl"', html)
		self.assertIn('data-component="header"', html)
		self.assertIn('data-component="footer"', html)
		self.assertIn("أهلاً بكم في متجر الحيوانات", html)
		self.assertIn("متجر الحيوانات", html)
		self.assertIn("جميع الحقوق محفوظة", html)
		self.assertIn('href="?lang=en"', html)
		self.assertIn('href="#mp-content"', html)
		self.assertIn('role="search"', html)
		self.assertIn("ابحث عن منتج", html)
		self.assertIn("Consumable", html)
		self.assertIn("/assets/market_place/js/storefront.js", html)
		self.assertIn("prefers-reduced-motion", self._asset("css/storefront.css"))
		self.assertIn("position: sticky", self._asset("css/storefront.css"))
		self.assertIn("aspect-ratio: 1 / 1", self._asset("css/storefront.css"))
		self.assertIn("padding-inline", self._asset("css/storefront.css"))
		self.assertIn("min-height: 44px", self._asset("css/storefront.css"))
		script = self._asset("js/storefront.js").encode()
		self.assertLess(len(gzip.compress(script)), 30 * 1024)
		self.assertIn("150", self._asset("js/storefront.js"))
		self.assertIn("Escape", self._asset("js/storefront.js"))
		self.assertIn("prefers-reduced-motion", self._asset("js/storefront.js"))

	def test_fresh_home_seed_does_not_touch_an_existing_site(self):
		before = frappe.db.count("Component Instance", {"page": "home"})
		brands = frappe.db.count("Brand")
		seed()
		self.assertEqual(frappe.db.count("Component Instance", {"page": "home"}), before)
		self.assertEqual(frappe.db.count("Brand"), brands, "seed() must not add the demo brands to an existing site")
		self.assertEqual(NEW_ITEM_DAYS, 14)

	def test_empty_catalog_sections_stay_hidden(self):
		self.assertFalse(section_visible({"component_type": "product_carousel", "block": {"products": []}}))
		self.assertFalse(section_visible({"component_type": "product_tabs", "block": {"tabs": []}}))
		self.assertTrue(section_visible({"component_type": "hero", "block": {"slides": []}}))

	def test_brand_filter_uses_the_item_brand(self):
		group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
		brand = "CR Brand " + frappe.generate_hash(length=4)
		other = "CR Other " + frappe.generate_hash(length=4)
		frappe.get_doc({"doctype": "Brand", "brand": brand}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Brand", "brand": other}).insert(ignore_permissions=True)
		wanted = self._item(group, brand)
		other_item = self._item(group, other)
		found = [row["item_code"] for row in search_products(brand=brand)["items"]]
		self.assertIn(wanted, found)
		self.assertNotIn(other_item, found)

	def test_mega_menu_skips_disabled_items(self):
		token = frappe.generate_hash(length=4)
		department = self._group(f"CR Dept {token}")
		child = self._group(f"CR Child {token}", department)
		live = "CR Live " + token
		dead = "CR Dead " + token
		frappe.get_doc({"doctype": "Brand", "brand": live}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Brand", "brand": dead}).insert(ignore_permissions=True)
		self._item(child, live)
		self._item(child, dead, disabled=1, show_on_website=0)
		menu = department_menu(
			[{"row_key": "dept-x", "item_group": {"ar": department, "en": department}}],
			"ar",
			version=None,
		)
		self.assertEqual(menu[0]["name"], department)
		self.assertEqual(menu[0]["columns"][0]["name"], child)
		names = [brand["name"] for brand in menu[0]["brands"]]
		self.assertIn(live, names)
		self.assertNotIn(dead, names)

	def _html(self, path):
		frappe.set_user("Guest")
		set_request(method="GET", path=path)
		return get_response_content()

	def _asset(self, relative):
		path = os.path.join(frappe.get_app_path("market_place"), "public", relative)
		with open(path) as handle:
			return handle.read()

	def _group(self, name, parent="All Item Groups"):
		return frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent, "is_group": 1 if parent == "All Item Groups" else 0}
		).insert(ignore_permissions=True).name

	def _item(self, group, brand, disabled=0, show_on_website=1):
		code = "CR2-" + frappe.generate_hash(length=6)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": group,
				"brand": brand,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"disabled": disabled,
				"show_on_website": show_on_website,
			}
		).insert(ignore_permissions=True)
		return code
