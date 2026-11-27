# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, set_request
from frappe.website.serve import get_response, get_response_content

from market_place.storefront import (
	add_to_cart,
	add_to_wishlist,
	get_cart,
	get_cart_details,
	get_wishlist,
	remove_from_cart,
	search_products,
	selling_price_list,
	update_cart_qty,
)


class TestStep04Catalog(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.session_keys = []
		frappe.session.sid = frappe.generate_hash()
		self.session_keys.append(frappe.session.sid)
		self.price_list = selling_price_list()

	def tearDown(self):
		for key in self.session_keys:
			self._delete_session(key)
		super().tearDown()

	def test_only_sellable_website_items_are_listed(self):
		group = self._group()
		token = frappe.generate_hash(length=6)
		visible = self._item(group, item_name=f"{token} visible")
		self._item(group, item_name=f"{token} disabled", disabled=1, show_on_website=0)
		self._item(group, item_name=f"{token} service", is_sales_item=0)
		self._item(group, item_name=f"{token} hidden", show_on_website=0)
		codes = [row["item_code"] for row in search_products(search=token)["items"]]
		self.assertEqual(codes, [visible])

	def test_search_and_filters(self):
		group = self._group()
		other = self._group()
		salmon = self._item(
			group,
			item_name="Salmon Kibble",
			description="dry food",
			pet_type="Dog",
			life_stage="Adult",
			size="Large",
			rate=10,
		)
		toy = self._item(
			group,
			item_name="Cat Toy",
			description="tuna feather",
			pet_type="Cat",
			life_stage="All",
			size="Small",
			rate=20,
		)
		self._item(group, item_name="Other Thing", description="plain", pet_type="Bird", rate=9)
		self._item(group, item_name="Premium Bed", pet_type="Dog", rate=21)
		self._item(other, item_name="Salmon Bowl", pet_type="Dog", rate=10)
		secret = "SECRET" + frappe.generate_hash(length=6)
		self._item(group, item_code=secret, item_name="Plain Bowl", description="no match")

		self.assertEqual(self._codes(search="Salmon", item_group=group), [salmon])
		self.assertEqual(self._codes(search="tuna", item_group=group), [toy])
		self.assertEqual(self._codes(search=secret, item_group=group), [])
		self.assertEqual(self._codes(item_group=group, pet_type="Dog", life_stage="Adult", size="Large"), [salmon])
		self.assertEqual(set(self._codes(item_group=group, price_min=10, price_max=20)), {salmon, toy})

	def test_sorting_and_page_size(self):
		group = self._group()
		low = self._item(group, item_name="Price Low", rate=10)
		mid = self._item(group, item_name="Price Mid", rate=20)
		high = self._item(group, item_name="Price High", rate=30)
		older = self._item(group, item_name="Older Item")
		newer = self._item(group, item_name="Newer Item")
		frappe.db.set_value("Item", older, "modified", "2020-01-01 00:00:00")
		frappe.db.set_value("Item", newer, "modified", "2026-01-01 00:00:00")

		self.assertEqual(self._codes(item_group=group, sort="price_asc")[:3], [low, mid, high])
		self.assertEqual(self._codes(item_group=group, sort="price_desc")[:3], [high, mid, low])
		self.assertEqual(self._codes(item_group=group, sort="name")[:2], [newer, older])
		newest = self._codes(item_group=group, sort="newest")
		self.assertLess(newest.index(newer), newest.index(older))

		for index in range(25):
			self._item(group, item_name=f"Paged {index:02d}")
		page_one = search_products(item_group=group, sort="name", page=1)
		page_two = search_products(item_group=group, sort="name", page=2)
		self.assertEqual(page_one["page_size"], 24)
		self.assertEqual(len(page_one["items"]), 24)
		self.assertEqual(page_one["total"], 25 + 5)
		self.assertEqual(len(page_two["items"]), 25 + 5 - 24)
		self.assertEqual(page_one["items"][0]["item_name"], "Newer Item")

	def test_guest_carts_are_isolated(self):
		item = self._item(self._group())
		other = self._session()
		add_to_cart(item, qty=1)
		self.assertEqual(get_cart()[0]["item_code"], item)
		self.assertEqual(get_cart(session_key=other), [])

	def test_cart_survives_refresh(self):
		item = self._item(self._group(), item_name="Refresh Item")
		add_to_cart(item, qty=2)
		frappe.local.cache.clear()
		html = self._page("/cart")
		self.assertIn(f'data-cart-item="{item}"', html)
		self.assertEqual(get_cart(), [{"item_code": item, "qty": 2.0}])
		again = self._page("/cart")
		self.assertIn(f'data-cart-item="{item}"', again)

	def test_quantity_update_and_removal(self):
		item = self._item(self._group())
		add_to_cart(item, qty=1)
		update_cart_qty(item, 4)
		self.assertEqual(get_cart()[0]["qty"], 4.0)
		remove_from_cart(item)
		self.assertEqual(get_cart(), [])

	def test_browser_price_is_ignored(self):
		item = self._item(self._group(), rate=40)
		add_to_cart(item, qty=2, price=1, rate=5)
		details = get_cart_details(price=999, rate=1)
		self.assertEqual(set(get_cart()[0]), {"item_code", "qty"})
		self.assertEqual(details["lines"][0]["rate"], 40.0)
		self.assertEqual(flt(details["total"]), 80.0)
		self.assertIn("80.00", self._page("/cart"))
		self.assertIn(item, self._page(f"/product/{item}"))

	def test_wishlist_is_unique_and_isolated(self):
		item = self._item(self._group(), item_name="Wish Item")
		other = self._session()
		add_to_wishlist(item)
		add_to_wishlist(item)
		self.assertEqual(get_wishlist(), [item])
		self.assertEqual(get_wishlist(session_key=other), [])
		html = self._page("/wishlist")
		self.assertEqual(html.count(f'data-wish-item="{item}"'), 1)

	def _codes(self, **kwargs):
		return [row["item_code"] for row in search_products(**kwargs)["items"]]

	def _page(self, path):
		set_request(method="GET", path=path, query_string="lang=en")
		if path.startswith("/product/"):
			response = get_response(path)
			self.assertEqual(response.status_code, 200)
			return response.get_data(as_text=True)
		return get_response_content(path)

	def _group(self):
		name = "Pets " + frappe.generate_hash(length=6)
		parent = "All Item Groups" if frappe.db.exists("Item Group", "All Item Groups") else None
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": name,
				"parent_item_group": parent,
				"is_group": 0,
			}
		).insert()
		return name

	def _item(self, group, **kwargs):
		rate = kwargs.pop("rate", None)
		code = kwargs.pop("item_code", None) or "CAT-" + frappe.generate_hash(length=8)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": kwargs.pop("item_name", code),
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": kwargs.pop("is_sales_item", 1),
				"disabled": kwargs.pop("disabled", 0),
				"description": kwargs.pop("description", ""),
				"show_on_website": kwargs.pop("show_on_website", 1),
				"pet_type": kwargs.pop("pet_type", ""),
				"life_stage": kwargs.pop("life_stage", ""),
				"size": kwargs.pop("size", ""),
			}
		).insert()
		if rate is not None:
			frappe.get_doc(
				{
					"doctype": "Item Price",
					"item_code": code,
					"price_list": self.price_list,
					"price_list_rate": rate,
				}
			).insert()
		return code

	def _session(self):
		key = frappe.generate_hash()
		self.session_keys.append(key)
		return key

	def _delete_session(self, key):
		if not key or key == "Guest":
			return
		cache = frappe.cache()
		cache.delete_value(f"market_place:cart:{key}")
		cache.delete_value(f"market_place:wish:{key}")
