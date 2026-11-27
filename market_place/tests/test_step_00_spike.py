# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import subprocess
import sys

from PIL import Image, features

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import set_request
from frappe.website.serve import get_response_content
from frappe.website.utils import clear_website_cache

from market_place.storefront import (
	add_to_cart,
	add_to_wishlist,
	get_cart,
	get_wishlist,
	remove_from_cart,
	update_cart_qty,
)


class TestStep00Spike(FrappeTestCase):
	def setUp(self):
		super().setUp()
		clear_website_cache()
		self.session_keys = []
		frappe.set_user("Administrator")
		# The test runner has no website cookie. A guest session id is a hash, never "Guest".
		frappe.session.sid = frappe.generate_hash()
		self.session_keys.append(frappe.session.sid)

	def tearDown(self):
		self._delete_session(getattr(frappe.session, "sid", None))
		for key in self.session_keys:
			self._delete_session(key)
		super().tearDown()

	def test_environment(self):
		self.assertEqual(frappe.__version__, "15.96.0")
		import erpnext

		self.assertEqual(erpnext.__version__, "15.94.3")
		apps = frappe.get_installed_apps()
		self.assertIn("market_place", apps)
		self.assertNotIn("webshop", apps)
		self.assertEqual(sys.version_info[:2], (3, 12))
		node = subprocess.check_output(["node", "--version"], text=True).strip()
		self.assertEqual(node, "v22.22.2")
		db_version = frappe.db.sql("select version()")[0][0]
		self.assertIn("11.8.9", db_version)
		self.assertTrue(features.check("webp"))
		self.assertGreaterEqual(tuple(int(part) for part in Image.__version__.split(".")[:2]), (12, 2))
		company = frappe.db.get_value("Company", "123 Pets", ["default_currency", "country"], as_dict=True)
		self.assertEqual(company.default_currency, "EGP")
		self.assertEqual(company.country, "Egypt")
		price_list = frappe.db.get_value(
			"Price List",
			"Standard Selling",
			["currency", "selling", "enabled"],
			as_dict=True,
		)
		self.assertEqual(price_list.currency, "EGP")
		self.assertEqual(price_list.selling, 1)
		self.assertEqual(price_list.enabled, 1)

	def test_arabic_and_english_pages(self):
		arabic = self._render("ar")
		self.assertIn('lang="ar"', arabic)
		self.assertIn('dir="rtl"', arabic)
		self.assertIn("متجر الحيوانات", arabic)

		english = self._render("en")
		self.assertIn('lang="en"', english)
		self.assertIn('dir="ltr"', english)
		self.assertIn("Pet Shop", english)

	def test_product_list_skips_disabled_items(self):
		visible = self._make_item(disabled=0)
		hidden = self._make_item(disabled=1)
		html = self._render("ar")
		self.assertIn(f'data-item-code="{visible}"', html)
		self.assertNotIn(f'data-item-code="{hidden}"', html)

	def test_cart_persists_and_isolates_sessions(self):
		item = self._make_item()
		other = self._session()
		mine = frappe.session.sid

		add_to_cart(item, qty=1, rate=15, price=20)
		first = self._render("ar")
		self.assertIn(f'data-cart-item="{item}"', first)

		second = self._render("en")
		self.assertIn(f'data-cart-item="{item}"', second)

		frappe.local.cache.clear()
		after_refresh = get_cart()
		self.assertEqual(after_refresh, [{"item_code": item, "qty": 1.0}])
		self.assertEqual(set(after_refresh[0]), {"item_code", "qty"})

		self.assertEqual(get_cart(session_key=other), [])
		self.assertEqual(mine, frappe.session.sid)

		update_cart_qty(item, 3)
		self.assertEqual(get_cart()[0]["qty"], 3.0)
		remove_from_cart(item)
		self.assertEqual(get_cart(), [])

	def test_wishlist_is_unique_and_isolated(self):
		item = self._make_item()
		other = self._session()
		add_to_wishlist(item)
		add_to_wishlist(item)
		self.assertEqual(get_wishlist(), [item])
		self.assertEqual(get_wishlist(session_key=other), [])

	def test_invalid_quantity_is_rejected(self):
		item = self._make_item()
		with self.assertRaises(frappe.ValidationError):
			add_to_cart(item, qty=0)
		with self.assertRaises(frappe.ValidationError):
			add_to_cart(item, qty=1000)

	def _render(self, lang):
		set_request(method="GET", path="/spike", query_string=f"lang={lang}")
		return get_response_content("/spike")

	def _session(self):
		key = frappe.generate_hash()
		self.session_keys.append(key)
		return key

	def _make_item(self, disabled=0):
		group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
		uom = frappe.db.get_value("UOM", "Nos", "name") or frappe.db.get_value("UOM", {}, "name")
		code = "SPIKE-" + frappe.generate_hash(length=8)
		item = {
			"doctype": "Item",
			"item_code": code,
			"item_name": code,
			"item_group": group,
			"stock_uom": uom,
			"is_stock_item": 0,
			"is_sales_item": 1,
			"disabled": disabled,
		}
		if frappe.get_meta("Item").has_field("show_on_website"):
			item["show_on_website"] = 0 if disabled else 1
		frappe.get_doc(item).insert()
		return code

	def _delete_session(self, key):
		if not key or key == "Guest":
			return
		cache = frappe.cache()
		cache.delete_value(f"market_place:cart:{key}")
		cache.delete_value(f"market_place:wish:{key}")
