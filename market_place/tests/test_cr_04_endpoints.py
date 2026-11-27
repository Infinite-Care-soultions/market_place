# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""CR-04: header endpoints, Arabic search, guest identity, and guest rate limits."""

import frappe
from frappe.auth import CookieManager
from frappe.tests.utils import FrappeTestCase
from frappe.utils import set_request

from market_place.checkout import shipping_preview
from market_place.renderer import delivery_governorate
from market_place.storefront import (
	GUEST_COOKIE,
	GUEST_RATE,
	SUGGEST_RATE,
	add_to_cart,
	add_to_wishlist,
	get_cart,
	get_cart_summary,
	get_wishlist_summary,
	guest_key,
	normalize_search,
	remove_from_wishlist,
	search_suggest,
	selling_price_list,
)


class TestCR04Endpoints(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.session_keys = []
		self.rate_keys = []
		self.price_list = selling_price_list()
		self._use_session(self._new_key())

	def tearDown(self):
		cache = frappe.cache()
		for key in self.session_keys:
			cache.delete_value(f"market_place:cart:{key}")
			cache.delete_value(f"market_place:wish:{key}")
		for key in self.rate_keys:
			cache.delete(key)
		frappe.local.request = None
		frappe.local.request_ip = None
		frappe.local.mp_guest_key = None
		frappe.form_dict.pop("cmd", None)
		super().tearDown()

	# Arabic normalization

	def test_arabic_normalization(self):
		cases = {
			"طَعَامُ القِطَطِ": "طعام القطط",  # tashkeel removed
			"أرنب": "ارنب",
			"إطار": "اطار",
			"آمن": "امن",
			"مستشفى": "مستشفي",  # alef maqsura -> ya
			"قطة": "قطه",  # ta marbuta -> ha
			"طعام ١٢٣": "طعام 123",  # Arabic-Indic digits
			"غذاء ۴۵": "غذاء 45",  # Eastern Arabic-Indic digits
			"  Dog   FOOD ": "dog food",  # trim, collapse, lowercase Latin
			"طـــعام": "طعام",  # tatweel
		}
		for raw, expected in cases.items():
			self.assertEqual(normalize_search(raw), expected, raw)

	# search_suggest

	def test_suggest_matches_arabic_variants_and_only_listed_items(self):
		# A unique token keeps the result independent of the site's real catalog.
		token = "qz" + frappe.generate_hash(length=6).lower()
		group = self._group()
		listed = self._item(group, item_name=f"طعام قطة {token} أليفة")
		self._item(group, item_name=f"طعام قطة {token} مخفي", show_on_website=0)
		self._item(group, item_name=f"طعام قطة {token} معطل", disabled=1)
		for query in (f"طَعام قطه {token}", f"طعام قطة {token}", f"{token} اليفه"):
			products = [row for row in search_suggest(query) if row["type"] == "product"]
			self.assertEqual([row["href"].rsplit("/", 1)[1] for row in products], [listed], query)

	def test_suggest_length_limits(self):
		group = self._group()
		self._item(group, item_name="ب" + frappe.generate_hash(length=6))
		self.assertEqual(search_suggest("ب"), [])
		self.assertEqual(search_suggest(" "), [])
		self.assertEqual(search_suggest(None), [])
		self.assertEqual(search_suggest("ب" * 61), [])

	def test_suggest_lists_products_before_groups_and_caps_at_eight(self):
		token = "zx" + frappe.generate_hash(length=6)
		group = self._group(name=f"{token} group")
		for index in range(10):
			self._item(group, item_name=f"{token} item {index}")
		results = search_suggest(token)
		self.assertEqual(len(results), 8)
		self.assertTrue(all(row["type"] == "product" for row in results))

		small = "qy" + frappe.generate_hash(length=6)
		small_group = self._group(name=f"{small} shelf")
		self._item(small_group, item_name=f"{small} bowl")
		kinds = [row["type"] for row in search_suggest(small)]
		self.assertEqual(kinds, ["product", "category"])

	def test_suggest_index_drops_an_unpublished_item(self):
		token = "wv" + frappe.generate_hash(length=6)
		code = self._item(self._group(), item_name=f"{token} leash")
		self.assertEqual(len(search_suggest(token)), 1)
		frappe.db.set_value("Item", code, "show_on_website", 0)
		self.assertEqual(search_suggest(token), [])

	def test_suggest_rate_limit(self):
		self._fake_request("market_place.storefront.search_suggest", ip="10.20.30.40")
		for _ in range(SUGGEST_RATE):
			search_suggest("zz")
		with self.assertRaises(frappe.RateLimitExceededError):
			search_suggest("zz")

	def test_guest_cart_methods_are_rate_limited(self):
		item = self._item(self._group(), rate=10)
		self._fake_request("market_place.storefront.add_to_cart", ip="10.20.30.41")
		for _ in range(GUEST_RATE):
			add_to_cart(item, qty=1)
		with self.assertRaises(frappe.RateLimitExceededError):
			add_to_cart(item, qty=1)

	# header summaries

	def test_cart_summary_uses_server_prices_and_is_isolated(self):
		group = self._group()
		bowl = self._item(group, rate=40)
		food = self._item(group, rate=12.5)
		add_to_cart(bowl, qty=2, price=1, rate=1)
		add_to_cart(food, qty=1)
		self.assertEqual(get_cart_summary(), {"count": 3, "subtotal": 92.5})

		self._use_session(self._new_key())
		self.assertEqual(get_cart_summary(), {"count": 0, "subtotal": 0})

	def test_wishlist_summary_toggle_and_isolation(self):
		group = self._group()
		first = self._item(group)
		second = self._item(group)
		add_to_wishlist(first)
		add_to_wishlist(second)
		add_to_wishlist(first)
		self.assertEqual(get_wishlist_summary(), {"count": 2, "items": [first, second]})
		self.assertEqual(remove_from_wishlist(first), [second])
		self.assertEqual(get_wishlist_summary()["count"], 1)

		self._use_session(self._new_key())
		self.assertEqual(get_wishlist_summary(), {"count": 0, "items": []})

	# guest identity

	def test_guest_gets_its_own_cookie_cart(self):
		"""Frappe gives every guest sid "Guest". The cart must not pool them."""
		item = self._item(self._group(), rate=10)

		self._guest_request()
		add_to_cart(item, qty=1)
		first = frappe.local.cookie_manager.cookies[GUEST_COOKIE]
		self.assertTrue(first["httponly"])
		self.session_keys.append(first["value"])

		self._guest_request(cookie=first["value"])
		self.assertEqual(get_cart(), [{"item_code": item, "qty": 1.0}])
		self.assertEqual(get_cart_summary()["count"], 1)

		self._guest_request()
		self.assertEqual(get_cart_summary(), {"count": 0, "subtotal": 0})
		self.assertNotIn(GUEST_COOKIE, frappe.local.cookie_manager.cookies, "a read must not create an id")

	def test_forged_guest_cookie_is_replaced(self):
		self._guest_request(cookie="not a valid key!")
		key = guest_key()
		self.assertNotEqual(key, "not a valid key!")
		self.assertEqual(frappe.local.cookie_manager.cookies[GUEST_COOKIE]["value"], key)
		self.session_keys.append(key)

	# delivery location

	def test_delivery_cookie_only_accepts_a_known_governorate(self):
		set_request(method="GET", path="/cart", headers={"Cookie": "mp_governorate=cairo"})
		self.assertEqual(delivery_governorate(), "cairo")
		set_request(method="GET", path="/cart", headers={"Cookie": "mp_governorate=atlantis"})
		self.assertIsNone(delivery_governorate())

	def test_shipping_preview_follows_the_fee_row(self):
		settings = frappe.get_single("Shop Settings")
		original = [(row.governorate, row.fee, row.enabled) for row in settings.shipping_fees]
		threshold = settings.free_shipping_threshold
		try:
			for row in settings.shipping_fees:
				if row.governorate == "giza":
					row.enabled, row.fee = 1, 35
				if row.governorate == "aswan":
					row.enabled = 0
			settings.free_shipping_threshold = 500
			settings.flags.ignore_validate = True
			settings.save(ignore_permissions=True)
			self.assertEqual(shipping_preview("giza", 100)["fee"], 35)
			self.assertTrue(shipping_preview("giza", 500)["free"])
			self.assertIsNone(shipping_preview("aswan", 100))
			self.assertIsNone(shipping_preview(None, 100))
		finally:
			settings.reload()
			by_key = {key: (fee, enabled) for key, fee, enabled in original}
			for row in settings.shipping_fees:
				row.fee, row.enabled = by_key.get(row.governorate, (row.fee, row.enabled))
			settings.free_shipping_threshold = threshold
			settings.flags.ignore_validate = True
			settings.save(ignore_permissions=True)

	# helpers

	def _new_key(self):
		key = frappe.generate_hash()
		self.session_keys.append(key)
		return key

	def _use_session(self, key):
		frappe.session.sid = key
		frappe.local.mp_guest_key = None

	def _guest_request(self, cookie=None):
		headers = {"Cookie": f"{GUEST_COOKIE}={cookie}"} if cookie else {}
		set_request(method="POST", path="/cart", headers=headers)
		frappe.local.cookie_manager = CookieManager()
		frappe.local.mp_guest_key = None
		frappe.session.sid = "Guest"

	def _fake_request(self, cmd, ip):
		set_request(method="POST", path="/api/method/" + cmd)
		frappe.local.request_ip = ip
		frappe.form_dict.cmd = cmd
		self.rate_keys.append(frappe.cache.make_key(f"rl:{cmd}:{ip}"))

	def _group(self, name=None):
		name = name or "Pets " + frappe.generate_hash(length=6)
		parent = "All Item Groups" if frappe.db.exists("Item Group", "All Item Groups") else None
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent, "is_group": 0}
		).insert()
		return name

	def _item(self, group, **kwargs):
		rate = kwargs.pop("rate", None)
		code = "SUG-" + frappe.generate_hash(length=8)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": kwargs.pop("item_name", code),
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"disabled": kwargs.pop("disabled", 0),
				"show_on_website": kwargs.pop("show_on_website", 1),
			}
		).insert()
		if rate is not None:
			frappe.get_doc(
				{"doctype": "Item Price", "item_code": code, "price_list": self.price_list, "price_list_rate": rate}
			).insert()
		return code
