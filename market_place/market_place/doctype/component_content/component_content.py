# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from market_place.validation import clean_rich_text, validate_link


class ComponentContent(Document):
	def validate(self):
		self.row_key = self.row_key or ""
		if self.language not in ("ar", "en"):
			frappe.throw(_("Language must be Arabic or English"), frappe.ValidationError)
		validate_link(self.link_value)
		self.rich_value = clean_rich_text(self.rich_value)
		self._validate_alt_text()

	def _validate_alt_text(self):
		if not self.image_value or (self.image_alt_text or "").strip():
			return
		if self.language == "ar":
			frappe.throw(_("Arabic alt text is required"), frappe.ValidationError)
		if self.language == "en" and frappe.db.get_single_value("Site Theme", "english_enabled"):
			frappe.throw(_("English alt text is required"), frappe.ValidationError)
