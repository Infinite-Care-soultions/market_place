# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from market_place.validation import LOCKED_PAGES, MANDATORY_PAGES


class SitePage(Document):
	def validate(self):
		if self.page_key in LOCKED_PAGES and not self.enabled:
			frappe.throw(_("Home and Shop stay enabled"), frappe.ValidationError)
		if self.is_new() or self.page_key not in MANDATORY_PAGES:
			return
		previous = self.get_doc_before_save()
		if previous and (previous.route != self.route or previous.page_key != self.page_key):
			frappe.throw(_("This page route is fixed"), frappe.ValidationError)

	def on_trash(self):
		if self.page_key in MANDATORY_PAGES:
			frappe.throw(_("This page cannot be deleted"), frappe.ValidationError)
