# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

from frappe.model.document import Document

from market_place.phone import normalize_phone


class ShopCustomerPhone(Document):
	def validate(self):
		self.normalized_phone = normalize_phone(self.normalized_phone)
