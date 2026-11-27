# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from market_place.install import seed
from market_place.phone import normalize_phone

DOCTYPES = (
	"Site Theme",
	"Site Page",
	"Component Type",
	"Component Instance",
	"Component Content",
	"Shop Settings",
	"Shop Shipping Fee",
	"Governorate",
	"Website Publication",
	"Website Publication Log",
	"Shop Customer Phone",
	"Checkout Request",
)

GOVERNORATE_KEYS = (
	"cairo",
	"giza",
	"alexandria",
	"dakahlia",
	"red-sea",
	"beheira",
	"fayoum",
	"gharbia",
	"ismailia",
	"monufia",
	"minya",
	"qalyubia",
	"new-valley",
	"suez",
	"aswan",
	"assiut",
	"beni-suef",
	"port-said",
	"damietta",
	"sharqia",
	"south-sinai",
	"kafr-el-sheikh",
	"matrouh",
	"luxor",
	"qena",
	"north-sinai",
	"sohag",
)

MANAGER = "shop-builder-step1@example.com"


class TestStep01Foundations(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def test_doctypes_exist(self):
		for name in DOCTYPES:
			self.assertTrue(frappe.db.exists("DocType", name), name)
		item = frappe.get_meta("Item")
		for fieldname in ("show_on_website", "pet_type", "life_stage", "size"):
			self.assertTrue(item.has_field(fieldname), fieldname)
		order = frappe.get_meta("Sales Order")
		for fieldname in (
			"customer_phone",
			"governorate",
			"delivery_address_text",
			"order_notes",
			"order_source",
			"checkout_request",
		):
			self.assertTrue(order.has_field(fieldname), fieldname)

	def test_permissions(self):
		self._ensure_manager()
		frappe.set_user(MANAGER)
		for doctype in ("Site Theme", "Site Page", "Component Instance", "Shop Settings"):
			self.assertTrue(frappe.has_permission(doctype, "read"))
			self.assertTrue(frappe.has_permission(doctype, "write"))
			self.assertTrue(frappe.has_permission(doctype, "create"))
		for doctype in ("Component Type", "Governorate"):
			self.assertTrue(frappe.has_permission(doctype, "read"))
			self.assertFalse(frappe.has_permission(doctype, "write"))
		self.assertTrue(frappe.has_permission("Website Publication", "read"))
		self.assertTrue(frappe.has_permission("Website Publication", "write"))
		self.assertTrue(frappe.has_permission("Sales Order", "read"))
		self.assertTrue(frappe.has_permission("Sales Order", "submit"))
		self.assertTrue(frappe.has_permission("Sales Order", "cancel"))

		frappe.set_user("Guest")
		for doctype in ("Site Theme", "Site Page", "Shop Settings", "Component Type", "Sales Order"):
			self.assertFalse(frappe.has_permission(doctype, "read"), doctype)

	def test_phone_normalization(self):
		for raw in ("01012345678", "+201012345678", "00201012345678", "201012345678", "010 1234 5678"):
			self.assertEqual(normalize_phone(raw), "01012345678")
		for raw in ("12345", "01312345678", "abc"):
			with self.assertRaises(frappe.ValidationError):
				normalize_phone(raw)

	def test_theme_color_and_font_validation(self):
		theme = frappe.get_doc("Site Theme")
		theme.primary_color = "red"
		with self.assertRaises(frappe.ValidationError):
			theme.save()
		theme = frappe.get_doc("Site Theme")
		theme.heading_font = "Comic Sans"
		with self.assertRaises(frappe.ValidationError):
			theme.save()

	def test_link_and_rich_text_validation(self):
		about = frappe.db.get_value("Component Instance", {"page": "about", "component_type": "rich_text"}, "name")
		doc = frappe.get_doc("Component Instance", about)
		doc.append("contents", {"field_key": "body", "row_key": "bad-link", "language": "ar", "link_value": "http://example.com"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

		doc = frappe.get_doc("Component Instance", about)
		doc.append(
			"contents",
			{
				"field_key": "body",
				"row_key": "rich",
				"language": "ar",
				"rich_value": "<script>alert(1)</script><p>ok</p>",
			},
		)
		doc.save()
		stored = [row.rich_value for row in doc.contents if row.row_key == "rich"][0]
		self.assertNotIn("<script>", stored.lower())
		self.assertIn("ok", stored)

		doc = frappe.get_doc("Component Instance", about)
		doc.append("contents", {"field_key": "body", "row_key": "ok-link", "language": "ar", "link_value": "/shop"})
		doc.save()

	def test_governorate_seed(self):
		self.assertEqual(frappe.db.count("Governorate"), 27)
		for key in GOVERNORATE_KEYS:
			self.assertTrue(frappe.db.exists("Governorate", key), key)

	def test_mandatory_pages_cannot_be_deleted(self):
		for key in ("home", "shop", "about", "terms"):
			self.assertTrue(frappe.db.exists("Site Page", key))
			with self.assertRaises(frappe.ValidationError):
				frappe.get_doc("Site Page", key).on_trash()
			self.assertTrue(frappe.db.exists("Site Page", key))
		home = frappe.get_doc("Site Page", "home")
		home.enabled = 0
		with self.assertRaises(frappe.ValidationError):
			home.save()

	def test_single_header_and_footer(self):
		self.assertEqual(frappe.db.count("Component Instance", {"component_type": "header", "is_global": 1}), 1)
		self.assertEqual(frappe.db.count("Component Instance", {"component_type": "footer", "is_global": 1}), 1)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{"doctype": "Component Instance", "component_type": "header", "is_global": 1}
			).insert()
		header = frappe.db.get_value("Component Instance", {"component_type": "header"}, "name")
		doc = frappe.get_doc("Component Instance", header)
		doc.hidden = 1
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("Component Instance", header)

	def test_content_uniqueness_includes_row_key(self):
		hero = frappe.db.get_value("Component Instance", {"page": "home", "component_type": "hero"}, "name")
		doc = frappe.get_doc("Component Instance", hero)
		doc.append("contents", {"field_key": "subtitle", "row_key": "same", "language": "ar", "text_value": "one"})
		doc.append("contents", {"field_key": "subtitle", "row_key": "same", "language": "ar", "text_value": "two"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

		doc = frappe.get_doc("Component Instance", hero)
		doc.append("contents", {"field_key": "subtitle", "row_key": "one", "language": "ar", "text_value": "one"})
		doc.append("contents", {"field_key": "subtitle", "row_key": "two", "language": "ar", "text_value": "two"})
		doc.save()
		self.assertEqual(len([row for row in doc.contents if row.field_key == "subtitle"]), 2)

	def test_migrate_seed_does_not_overwrite_theme(self):
		theme = frappe.get_doc("Site Theme")
		theme.shop_name_ar = "اسم معدّل"
		theme.save()
		settings = frappe.get_doc("Shop Settings")
		target = settings.shipping_fees[0].governorate
		settings.shipping_fees[0].fee = 50
		settings.save()
		seed()
		self.assertEqual(frappe.db.get_single_value("Site Theme", "shop_name_ar"), "اسم معدّل")
		self.assertEqual(frappe.db.count("Site Page"), 4)
		self.assertEqual(frappe.db.count("Governorate"), 27)
		self.assertEqual(frappe.db.count("Component Instance", {"component_type": "header"}), 1)
		reloaded = frappe.get_doc("Shop Settings")
		self.assertEqual(len(reloaded.shipping_fees), 27)
		fee = next(row.fee for row in reloaded.shipping_fees if row.governorate == target)
		self.assertEqual(float(fee), 50.0)

	def _ensure_manager(self):
		if frappe.db.exists("User", MANAGER):
			return
		frappe.get_doc(
			{
				"doctype": "User",
				"email": MANAGER,
				"first_name": "Shop",
				"send_welcome_email": 0,
				"roles": [{"role": "Shop Builder Manager"}],
			}
		).insert(ignore_permissions=True)
