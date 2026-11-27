# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import threading
import uuid

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, now_datetime

from market_place.checkout import GUEST_ERROR, cancel_order, confirm_order, confirmation_order, place_order
from market_place.renderer import render_system
from market_place.storefront import add_to_cart, get_cart, selling_price_list

COMPANY = "123 Pets"
WAREHOUSE = "Stores - 1P"
OTHER_WAREHOUSE = "All Warehouses - 1P"


class TestStep05Checkout(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.sid = frappe.generate_hash()
		frappe.session.sid = self.sid
		self.session_keys = [self.sid]
		self.orders = []
		self.customers = []
		self.items = []
		self.groups = []
		self.stock_entries = []
		self.pricing_rules = []
		self.phones = []
		self.price_list = selling_price_list()
		self._prepare_settings()

	def tearDown(self):
		try:
			self._cleanup()
		finally:
			self._restore_settings()
			self._clear_sessions()
			frappe.db.commit()
			super().tearDown()

	def test_customer_is_reused_from_shop_phone(self):
		phone = self._phone()
		customer = self._customer(phone)
		item = self._stocked_item(rate=25)
		result = self._order(item, phone=phone, customer_name="Someone Else")
		order = frappe.get_doc("Sales Order", result["sales_order"])
		self.assertEqual(order.customer, customer)
		self.assertEqual(frappe.db.count("Shop Customer Phone", {"normalized_phone": phone}), 1)

	def test_concurrent_checkouts_create_one_customer(self):
		phone = self._phone()
		item = self._stocked_item(rate=25, qty=5)
		self._publish_setup()
		results = self._race(item, phone, stock_qty=5)
		success = [row for row in results if isinstance(row, dict) and row.get("sales_order")]
		for row in success:
			self.orders.append(row["sales_order"])
			self.customers.append(frappe.db.get_value("Sales Order", row["sales_order"], "customer"))
		self.assertEqual(len(success), 2, self._race_debug(results))
		customers = {
			frappe.db.get_value("Sales Order", row["sales_order"], "customer") for row in success
		}
		self.assertEqual(len(customers), 1)
		self.assertEqual(frappe.db.count("Shop Customer Phone", {"normalized_phone": phone}), 1)

	def test_browser_price_is_ignored(self):
		item = self._stocked_item(rate=25)
		result = self._order(item, rate=1, price=9)
		order = frappe.get_doc("Sales Order", result["sales_order"])
		self.assertEqual(flt(order.items[0].rate), 25)
		self.assertEqual(order.items[0].item_code, item)

	def test_pricing_rules_do_not_change_the_rate(self):
		item = self._stocked_item(rate=25)
		rule = frappe.get_doc(
			{
				"doctype": "Pricing Rule",
				"title": "MP " + frappe.generate_hash(length=6),
				"apply_on": "Item Code",
				"price_or_product_discount": "Price",
				"selling": 1,
				"currency": "EGP",
				"rate_or_discount": "Rate",
				"rate": 1,
				"company": COMPANY,
				"items": [{"item_code": item}],
			}
		).insert()
		self.pricing_rules.append(rule.name)
		result = self._order(item)
		order = frappe.get_doc("Sales Order", result["sales_order"])
		self.assertEqual(flt(order.items[0].rate), 25)
		self.assertEqual(order.ignore_pricing_rule, 1)

	def test_checkout_rejects_short_stock(self):
		item = self._stocked_item(rate=25, qty=0)
		self._add(item, qty=2)
		with self.assertRaises(frappe.ValidationError) as caught:
			self._place(item)
		self.assertEqual(str(caught.exception), GUEST_ERROR)
		self.assertNotIn("2", str(caught.exception))
		self.assertEqual(get_cart()[0]["item_code"], item)
		self.assertEqual(self._website_orders(), 0)

	def test_two_checkouts_cannot_take_the_last_unit(self):
		phone_a = self._phone()
		phone_b = self._phone()
		item = self._stocked_item(rate=25, qty=1)
		self._publish_setup()
		results = self._race_two(item, phone_a, phone_b)
		success = [row for row in results if isinstance(row, dict) and row.get("sales_order")]
		failed = [row for row in results if isinstance(row, frappe.ValidationError)]
		for row in success:
			self.orders.append(row["sales_order"])
			self.customers.append(frappe.db.get_value("Sales Order", row["sales_order"], "customer"))
		self.assertEqual(len(success), 1, self._race_debug(results))
		self.assertEqual(len(failed), 1, self._race_debug(results))
		self.assertEqual(str(failed[0]), GUEST_ERROR)
		self.assertEqual(self._website_orders(), 1)

	def test_idempotency_replay_returns_the_same_order(self):
		item = self._stocked_item(rate=25)
		phone = self._phone()
		key = str(uuid.uuid4())
		first = self._order(item, phone=phone, idempotency_key=key)
		second = self._order(item, phone=phone, idempotency_key=key, add=False)
		self.assertEqual(first["sales_order"], second["sales_order"])
		self.assertTrue(second["replay"])
		self.assertEqual(frappe.db.count("Checkout Request", {"idempotency_key": key}), 1)
		self.assertEqual(self._website_orders(), 1)

	def test_same_key_with_a_different_payload_is_rejected(self):
		item = self._stocked_item(rate=25)
		key = str(uuid.uuid4())
		first = self._order(item, idempotency_key=key)
		with self.assertRaises(frappe.ValidationError) as caught:
			self._place(item, idempotency_key=key, address="A different street address 22")
		self.assertEqual(str(caught.exception), GUEST_ERROR)
		self.assertEqual(frappe.db.get_value("Checkout Request", key, "sales_order"), first["sales_order"])
		self.assertEqual(self._website_orders(), 1)

	def test_shipping_fee_follows_the_governorate(self):
		item = self._stocked_item(rate=30)
		result = self._order(item, governorate="cairo")
		order = frappe.get_doc("Sales Order", result["sales_order"])
		shipping = [row for row in order.taxes if row.description == "Shipping"]
		self.assertEqual(len(shipping), 1)
		self.assertEqual(flt(shipping[0].tax_amount), 40)
		self.assertEqual(shipping[0], order.taxes[-1])
		self.assertEqual(flt(order.grand_total), 70)

	def test_free_shipping_at_the_threshold(self):
		self._set_threshold(100)
		item = self._stocked_item(rate=50, qty=2)
		result = self._order(item, qty=2)
		order = frappe.get_doc("Sales Order", result["sales_order"])
		shipping = [row for row in order.taxes if row.description == "Shipping"]
		self.assertEqual(flt(shipping[-1].tax_amount), 0)
		self.assertEqual(flt(order.grand_total), 100)

	def test_governorate_without_an_enabled_fee_is_rejected(self):
		item = self._stocked_item(rate=25)
		self._add(item)
		with self.assertRaises(frappe.ValidationError) as caught:
			self._place(item, governorate="giza")
		self.assertEqual(str(caught.exception), GUEST_ERROR)
		self.assertEqual(len(get_cart()), 1)
		self.assertEqual(self._website_orders(), 0)

	def test_failed_checkout_keeps_the_cart(self):
		item = self._stocked_item(rate=25, qty=0)
		self._add(item)
		with self.assertRaises(frappe.ValidationError):
			self._place(item)
		self.assertEqual(get_cart(), [{"item_code": item, "qty": 1.0}])

	def test_successful_checkout_clears_the_cart(self):
		item = self._stocked_item(rate=25)
		self._order(item)
		self.assertEqual(get_cart(), [])

	def test_checkout_creates_a_draft_sales_order_and_no_quotation(self):
		item = self._stocked_item(rate=25)
		before = frappe.db.count("Quotation")
		result = self._order(item)
		order = frappe.get_doc("Sales Order", result["sales_order"])
		self.assertEqual(order.docstatus, 0)
		self.assertEqual(order.order_source, "Website")
		self.assertEqual(order.order_type, "Shopping Cart")
		self.assertEqual(frappe.db.count("Quotation"), before)
		self.assertFalse(frappe.db.exists("Quotation", {"party_name": order.customer}))

	def test_guest_checkout_ignores_a_tampered_warehouse_and_price(self):
		item = self._stocked_item(rate=25)
		result = self._order(
			item,
			warehouse=OTHER_WAREHOUSE,
			rate=1,
			items=[{"item_code": "TAMPERED", "qty": 3, "rate": 1}],
		)
		order = frappe.get_doc("Sales Order", result["sales_order"])
		self.assertEqual(len(order.items), 1)
		self.assertEqual(order.items[0].item_code, item)
		self.assertEqual(order.items[0].warehouse, WAREHOUSE)
		self.assertEqual(flt(order.items[0].rate), 25)

	def test_confirmation_is_visible_only_in_the_checkout_session(self):
		item = self._stocked_item(rate=25)
		result = self._order(item)
		self.assertEqual(confirmation_order()["name"], result["sales_order"])
		html, status = render_system("order-confirmation", "ar")
		self.assertEqual(status, 200)
		self.assertIn(f'data-order="{result["sales_order"]}"', html)
		other = self._session()
		frappe.session.sid = other
		self.assertIsNone(confirmation_order())
		html, status = render_system("order-confirmation", "ar")
		self.assertEqual(status, 200)
		self.assertNotIn(result["sales_order"], html)
		self.assertNotIn("data-order=", html)

	def test_confirm_refuses_when_the_warehouse_is_short(self):
		item = self._stocked_item(rate=25, qty=1)
		result = self._order(item)
		self._issue(item, 1)
		with self.assertRaises(frappe.ValidationError):
			confirm_order(result["sales_order"])
		self.assertEqual(frappe.db.get_value("Sales Order", result["sales_order"], "docstatus"), 0)

	def test_cancel_uses_the_standard_sales_order_path(self):
		item = self._stocked_item(rate=25, qty=2)
		result = self._order(item)
		confirm_order(result["sales_order"])
		self.assertEqual(frappe.db.get_value("Sales Order", result["sales_order"], "docstatus"), 1)
		cancel_order(result["sales_order"])
		self.assertEqual(frappe.db.get_value("Sales Order", result["sales_order"], "docstatus"), 2)

	def _order(self, item, qty=1, add=True, **kwargs):
		if add:
			self._add(item, qty=qty)
		try:
			result = self._place(item, qty=qty, **kwargs)
		except frappe.ValidationError as exc:
			raise AssertionError(getattr(exc, "checkout_failure", str(exc))) from exc
		if not isinstance(result, dict) or not result.get("sales_order"):
			raise AssertionError(result)
		if result["sales_order"] not in self.orders:
			self.orders.append(result["sales_order"])
		customer = result.get("customer") or frappe.db.get_value("Sales Order", result["sales_order"], "customer")
		if customer and customer not in self.customers:
			self.customers.append(customer)
		return result

	def _place(self, item, qty=1, **kwargs):
		phone = kwargs.pop("phone", None) or self._phone()
		key = kwargs.pop("idempotency_key", None) or str(uuid.uuid4())
		try:
			return place_order(
				idempotency_key=key,
				customer_name=kwargs.pop("customer_name", "Pet Parent"),
				mobile=phone,
				governorate_key=kwargs.pop("governorate", "cairo"),
				address=kwargs.pop("address", "12 Nile Street, Building 4"),
				order_notes=kwargs.pop("order_notes", ""),
				**kwargs,
			)
		except frappe.ValidationError as exc:
			failure = getattr(exc, "checkout_failure", "")
			if str(exc) == GUEST_ERROR:
				raise
			raise AssertionError(failure or exc) from exc

	def _add(self, item, qty=1):
		add_to_cart(item, qty=qty)

	def _phone(self):
		digits = "".join(char for char in frappe.generate_hash() if char.isdigit())
		phone = "010" + (digits + "00000000")[:8]
		self.phones.append(phone)
		return phone

	def _customer(self, phone):
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "Existing " + phone[-4:],
				"customer_type": "Individual",
				"customer_group": "Individual",
				"territory": "Egypt",
			}
		).insert()
		self.customers.append(customer.name)
		frappe.get_doc(
			{"doctype": "Shop Customer Phone", "normalized_phone": phone, "customer": customer.name}
		).insert()
		return customer.name

	def _stocked_item(self, rate, qty=1):
		group = "Pets " + frappe.generate_hash(length=6)
		parent = "All Item Groups" if frappe.db.exists("Item Group", "All Item Groups") else None
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": group, "parent_item_group": parent, "is_group": 0}
		).insert()
		self.groups.append(group)
		code = "CHK-" + frappe.generate_hash(length=8)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"is_sales_item": 1,
				"show_on_website": 1,
			}
		).insert()
		self.items.append(code)
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": code, "price_list": self.price_list, "price_list_rate": rate}
		).insert()
		if qty:
			self._receive(code, qty)
		return code

	def _receive(self, item, qty):
		entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"purpose": "Material Receipt",
				"company": COMPANY,
				"items": [
					{
						"item_code": item,
						"qty": qty,
						"t_warehouse": WAREHOUSE,
						"basic_rate": 10,
						"allow_zero_valuation_rate": 1,
					}
				],
			}
		).insert()
		entry.submit()
		self.stock_entries.append(entry.name)

	def _issue(self, item, qty):
		entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Issue",
				"purpose": "Material Issue",
				"company": COMPANY,
				"items": [
					{
						"item_code": item,
						"qty": qty,
						"s_warehouse": WAREHOUSE,
						"basic_rate": 10,
						"allow_zero_valuation_rate": 1,
					}
				],
			}
		).insert()
		entry.submit()
		self.stock_entries.append(entry.name)
		frappe.db.commit()

	def _publish_setup(self):
		frappe.db.commit()

	def _race(self, item, phone, stock_qty):
		return self._run_threads(
			[
				{"item": item, "phone": phone, "qty": 1},
				{"item": item, "phone": phone, "qty": 1},
			]
		)

	def _race_two(self, item, phone_a, phone_b):
		return self._run_threads(
			[
				{"item": item, "phone": phone_a, "qty": 1},
				{"item": item, "phone": phone_b, "qty": 1},
			]
		)

	def _run_threads(self, jobs):
		site = frappe.local.site
		results = [None] * len(jobs)
		barrier = threading.Barrier(len(jobs))

		def worker(index, job):
			frappe.init(site=site)
			frappe.connect()
			frappe.set_user("Administrator")
			sid = frappe.generate_hash()
			frappe.session.sid = sid
			self.session_keys.append(sid)
			try:
				add_to_cart(job["item"], qty=job["qty"])
				barrier.wait(timeout=30)
				results[index] = place_order(
					idempotency_key=str(uuid.uuid4()),
					customer_name="Pet Parent",
					mobile=job["phone"],
					governorate_key="cairo",
					address="12 Nile Street, Building 4",
					order_notes="",
				)
			except Exception as exc:
				results[index] = exc
			finally:
				frappe.destroy()

		threads = [threading.Thread(target=worker, args=(index, job)) for index, job in enumerate(jobs)]
		for thread in threads:
			thread.start()
		for thread in threads:
			thread.join(timeout=60)
		return results

	def _race_debug(self, results):
		return [getattr(row, "checkout_failure", repr(row)) for row in results]

	def _website_orders(self):
		names = set(self.orders)
		if not names:
			return 0
		return frappe.db.count("Sales Order", {"name": ["in", list(names)], "order_source": "Website"})

	def _session(self):
		key = frappe.generate_hash()
		self.session_keys.append(key)
		return key

	def _set_threshold(self, value):
		settings = frappe.get_doc("Shop Settings")
		settings.free_shipping_threshold = value
		settings.save()

	def _prepare_settings(self):
		settings = frappe.get_doc("Shop Settings")
		self._saved_settings = {
			"company": settings.company,
			"guest_checkout_enabled": settings.guest_checkout_enabled,
			"selling_price_list": settings.selling_price_list,
			"default_customer_group": settings.default_customer_group,
			"default_territory": settings.default_territory,
			"default_warehouse": settings.default_warehouse,
			"free_shipping_threshold": settings.free_shipping_threshold,
			"owner_notification_email": settings.owner_notification_email,
		}
		self._saved_fees = [(row.governorate, row.enabled, row.fee) for row in settings.shipping_fees]
		settings.company = COMPANY
		settings.guest_checkout_enabled = 1
		settings.selling_price_list = self.price_list
		settings.default_customer_group = "Individual"
		settings.default_territory = "Egypt"
		settings.default_warehouse = WAREHOUSE
		settings.free_shipping_threshold = 0
		settings.owner_notification_email = ""
		for row in settings.shipping_fees:
			row.enabled = 1 if row.governorate == "cairo" else 0
			if row.governorate == "cairo":
				row.fee = 40
		settings.save()

	def _restore_settings(self):
		settings = frappe.get_doc("Shop Settings")
		for field, value in self._saved_settings.items():
			settings.set(field, value)
		saved = {governorate: (enabled, fee) for governorate, enabled, fee in self._saved_fees}
		for row in settings.shipping_fees:
			if row.governorate in saved:
				row.enabled, row.fee = saved[row.governorate]
		settings.save()

	def _cleanup(self):
		for name in list(dict.fromkeys(self.orders)):
			if not frappe.db.exists("Sales Order", name):
				continue
			order = frappe.get_doc("Sales Order", name)
			order.flags.ignore_permissions = True
			if order.checkout_request and frappe.db.exists("Checkout Request", order.checkout_request):
				frappe.delete_doc("Checkout Request", order.checkout_request, force=1)
			if order.docstatus == 1:
				order.reload()
				order.flags.ignore_permissions = True
				order.cancel()
			frappe.delete_doc("Sales Order", name, force=1)
		for name in self.pricing_rules:
			if frappe.db.exists("Pricing Rule", name):
				frappe.delete_doc("Pricing Rule", name, force=1)
		for name in reversed(self.stock_entries):
			if not frappe.db.exists("Stock Entry", name):
				continue
			entry = frappe.get_doc("Stock Entry", name)
			if entry.docstatus == 1:
				entry.cancel()
			frappe.delete_doc("Stock Entry", name, force=1)
		for name in self.customers:
			self._delete_customer(name)
		for code in self.items:
			if frappe.db.exists("Item Price", {"item_code": code}):
				for price in frappe.get_all("Item Price", filters={"item_code": code}, pluck="name"):
					frappe.delete_doc("Item Price", price, force=1)
			if frappe.db.exists("Item", code):
				frappe.delete_doc("Item", code, force=1)
		for group in self.groups:
			if frappe.db.exists("Item Group", group):
				frappe.delete_doc("Item Group", group, force=1)

	def _delete_customer(self, name):
		if not name or not frappe.db.exists("Customer", name):
			return
		for address in frappe.get_all(
			"Dynamic Link",
			filters={"link_doctype": "Customer", "link_name": name, "parenttype": "Address"},
			pluck="parent",
		):
			if frappe.db.exists("Address", address):
				frappe.delete_doc("Address", address, force=1)
		for contact in frappe.get_all(
			"Dynamic Link",
			filters={"link_doctype": "Customer", "link_name": name, "parenttype": "Contact"},
			pluck="parent",
		):
			if frappe.db.exists("Contact", contact):
				frappe.delete_doc("Contact", contact, force=1)
		for phone in frappe.get_all("Shop Customer Phone", filters={"customer": name}, pluck="name"):
			frappe.delete_doc("Shop Customer Phone", phone, force=1)
		frappe.db.set_value("Customer", name, "customer_primary_contact", None)
		frappe.delete_doc("Customer", name, force=1)

	def _clear_sessions(self):
		cache = frappe.cache()
		bucket = now_datetime().strftime("%Y%m%d%H")
		for key in self.session_keys:
			cache.delete_value(f"market_place:cart:{key}")
			cache.delete_value(f"market_place:wish:{key}")
			cache.delete_value(f"market_place:confirm:{key}")
			cache.delete_value(f"market_place:orders:ip:0.0.0.0:{bucket}")
		for phone in self.phones:
			cache.delete_value(f"market_place:orders:phone:{phone}:{bucket}")
