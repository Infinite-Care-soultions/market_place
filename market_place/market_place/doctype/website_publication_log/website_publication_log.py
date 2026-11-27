# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class WebsitePublicationLog(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("The publication log is append-only"), frappe.ValidationError)

	def on_trash(self):
		frappe.throw(_("The publication log is append-only"), frappe.ValidationError)
