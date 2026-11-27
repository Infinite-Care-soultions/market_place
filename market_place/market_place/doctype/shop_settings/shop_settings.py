# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ShopSettings(Document):
	def validate(self):
		self._validate_company()
		self._validate_price_list()
		self._validate_shipping_fees()

	def _validate_company(self):
		if not self.company:
			return
		currency = frappe.db.get_value("Company", self.company, "default_currency")
		if currency != "EGP":
			frappe.throw(_("The company currency must be EGP"), frappe.ValidationError)

	def _validate_price_list(self):
		if not self.selling_price_list:
			return
		currency, selling = frappe.db.get_value(
			"Price List", self.selling_price_list, ["currency", "selling"]
		)
		if currency != "EGP" or not selling:
			frappe.throw(_("Choose an EGP selling price list"), frappe.ValidationError)

	def _validate_shipping_fees(self):
		seen = set()
		for row in self.shipping_fees:
			if row.governorate in seen:
				frappe.throw(_("Each governorate has one shipping fee"), frappe.ValidationError)
			seen.add(row.governorate)
			if flt(row.fee) < 0:
				frappe.throw(_("Shipping fee cannot be negative"), frappe.ValidationError)
