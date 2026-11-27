# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import csv

import frappe
from frappe.modules.utils import sync_customizations
from frappe.tests.utils import FrappeTestCase
from frappe.utils import today
from frappe.website.serve import get_response, get_response_content

from market_place.builder import save_draft
from market_place.demo import COLUMNS, TEMPLATE
from market_place.install import after_uninstall
from market_place.publish import publish
from market_place.renderer import clear_renderer_cache
from market_place.sitemap import sitemap_xml

COMPANY = "123 Pets"
WAREHOUSE = "Stores - 1P"


class TestStep06Handover(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		clear_renderer_cache()
		self.items = []
		self.groups = []
		self.customers = []
		self.orders = []

	def tearDown(self):
		clear_renderer_cache()
		super().tearDown()

	def test_sitemap_lists_published_pages_and_products(self):
		publish()
		item = self._item()
		xml = sitemap_xml()
		for route in ("/shop", "/about", "/terms", f"/product/{item}"):
			self.assertIn(route, xml)
		self.assertTrue(xml.strip().endswith("</urlset>"))

	def test_sitemap_skips_preview_and_confirmation(self):
		publish()
		xml = sitemap_xml()
		self.assertNotIn("builder-preview", xml)
		self.assertNotIn("order-confirmation", xml)
		response = self._response("/sitemap.xml")
		self.assertEqual(response.status_code, 200)
		body = response.get_data(as_text=True)
		self.assertNotIn("builder-preview", body)
		self.assertNotIn("order-confirmation", body)
		self.assertIn("/shop", body)

	def test_hreflang_follows_the_english_switch(self):
		publish()
		html = self._html("/about")
		self.assertIn('hreflang="ar"', html)
		self.assertIn('hreflang="en"', html)
		arabic = self._href(html, "ar")
		english = self._href(html, "en")
		self.assertEqual(arabic, english)
		self.assertIn("/about", arabic)

		theme = frappe.get_doc("Site Theme")
		theme.english_enabled = 0
		theme.save()
		try:
			publish()
			html = self._html("/about")
			self.assertIn('hreflang="ar"', html)
			self.assertNotIn('hreflang="en"', html)
		finally:
			theme = frappe.get_doc("Site Theme")
			theme.english_enabled = 1
			theme.save()

	def test_builder_rich_text_cannot_publish_a_script(self):
		name = frappe.db.get_value(
			"Component Instance", {"page": "terms", "component_type": "rich_text"}, "name"
		)
		section = frappe.get_doc("Component Instance", name)
		original = [
			{field: row.get(field) for field in ("field_key", "language", "row_key", "rich_value", "text_value")}
			for row in section.contents
		]
		try:
			save_draft(
				"terms",
				[
					{
						"name": name,
						"contents": [
							{
								"field_key": "body",
								"language": "ar",
								"rich_value": "<script>alert(1)</script><p>Safe note</p>",
							},
							{
								"field_key": "body",
								"language": "en",
								"rich_value": "<p>Safe note</p>",
							},
						],
					}
				],
			)
			publish()
			html = self._html("/terms").lower()
			self.assertIn("safe note", html)
			self.assertIn("&lt;script&gt;", html)
			self.assertNotIn("<script>alert", html)
			scripts = [part for part in html.split("<script")[1:]]
			self.assertEqual(len(scripts), 1)
			self.assertIn("/assets/market_place/js/storefront.js", scripts[0].split(">", 1)[0])
		finally:
			save_draft("terms", [{"name": name, "contents": original}])

	def test_uninstall_removes_custom_fields_and_keeps_orders(self):
		# Dropping a custom field commits the connection. Roll back this class's
		# unpublished test data first so that commit cannot publish it.
		frappe.db.rollback()
		customer = self._customer()
		item = self._item()
		order = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": COMPANY,
				"transaction_date": today(),
				"delivery_date": today(),
				"items": [{"item_code": item, "qty": 1, "rate": 10, "warehouse": WAREHOUSE}],
			}
		).insert(ignore_permissions=True)
		self.orders.append(order.name)
		try:
			after_uninstall()
			frappe.clear_cache()
			self.assertTrue(frappe.db.exists("Customer", customer))
			self.assertTrue(frappe.db.exists("Sales Order", order.name))
			self.assertFalse(frappe.get_meta("Item").has_field("show_on_website"))
			self.assertFalse(frappe.get_meta("Item").has_field("pet_type"))
			self.assertFalse(frappe.get_meta("Sales Order").has_field("customer_phone"))
			self.assertFalse(frappe.get_meta("Sales Order").has_field("order_source"))
		finally:
			sync_customizations("market_place")
			frappe.clear_cache()
			self.assertTrue(frappe.get_meta("Item").has_field("show_on_website"))
			self.assertTrue(frappe.get_meta("Sales Order").has_field("order_source"))
			if frappe.db.exists("Sales Order", order.name):
				frappe.delete_doc("Sales Order", order.name, force=1)
			self._delete_customer(customer)
			self._delete_item(item)
			frappe.db.commit()

	def test_demo_csv_has_the_import_columns(self):
		with TEMPLATE.open(newline="", encoding="utf-8") as handle:
			header = csv.DictReader(handle).fieldnames
		self.assertEqual(list(header), list(COLUMNS))

	def _item(self):
		group = "Pets " + frappe.generate_hash(length=6)
		parent = "All Item Groups" if frappe.db.exists("Item Group", "All Item Groups") else None
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": group, "parent_item_group": parent, "is_group": 0}
		).insert()
		self.groups.append(group)
		code = "MAP-" + frappe.generate_hash(length=8)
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
		self.items.append(code)
		return code

	def _customer(self):
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "MP Uninstall " + frappe.generate_hash(length=6),
				"customer_type": "Individual",
				"customer_group": "Individual",
				"territory": "Egypt",
			}
		).insert(ignore_permissions=True)
		self.customers.append(customer.name)
		return customer.name

	def _delete_customer(self, name):
		if name and frappe.db.exists("Customer", name):
			frappe.delete_doc("Customer", name, force=1)

	def _delete_item(self, code):
		group = frappe.db.get_value("Item", code, "item_group") if code else None
		if code and frappe.db.exists("Item", code):
			frappe.delete_doc("Item", code, force=1)
		if group and group.startswith("Pets ") and frappe.db.exists("Item Group", group):
			frappe.delete_doc("Item Group", group, force=1)

	def _html(self, path):
		frappe.set_user("Guest")
		from frappe.utils import set_request

		set_request(method="GET", path=path)
		try:
			return get_response_content(path)
		finally:
			frappe.set_user("Administrator")

	def _response(self, path):
		frappe.set_user("Guest")
		from frappe.utils import set_request

		set_request(method="GET", path=path)
		try:
			return get_response(path)
		finally:
			frappe.set_user("Administrator")

	def _href(self, html, language):
		marker = f'hreflang="{language}" href="'
		start = html.index(marker) + len(marker)
		return html[start : html.index('"', start)]
