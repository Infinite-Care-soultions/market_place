# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from market_place.component_specs import validate_section
from market_place.validation import (
	GLOBAL_COMPONENTS,
	PADDING_SIZES,
	validate_choice,
	validate_color,
	validate_font,
	validate_link,
)


class ComponentInstance(Document):
	def validate(self):
		validate_choice(self.padding_size, PADDING_SIZES, "padding", allow_empty=True)
		for field in ("background_color", "text_color"):
			self.set(field, validate_color(self.get(field), allow_empty=True))
		for field in ("heading_font", "body_font"):
			validate_font(self.get(field), allow_empty=True)
		self._validate_placement()
		self._validate_contents()
		validate_section(self)

	def on_trash(self):
		if self.is_global and self.component_type in GLOBAL_COMPONENTS:
			frappe.throw(_("The header and footer cannot be deleted"), frappe.ValidationError)

	def _validate_placement(self):
		if self.component_type in GLOBAL_COMPONENTS:
			if not self.is_global or self.page:
				frappe.throw(_("Header and footer are global and have no page"), frappe.ValidationError)
			if self.hidden:
				frappe.throw(_("Header and footer stay visible"), frappe.ValidationError)
			filters = {"component_type": self.component_type, "is_global": 1}
			if self.name:
				filters["name"] = ["!=", self.name]
			if frappe.db.count("Component Instance", filters):
				frappe.throw(_("Only one header and one footer are allowed"), frappe.ValidationError)
			return
		if self.is_global or not self.page:
			frappe.throw(_("This section belongs to one page"), frappe.ValidationError)
		allowed = frappe.db.get_value("Component Type", self.component_type, "allowed_pages")
		if allowed:
			pages = {page.strip() for page in allowed.split(",") if page.strip()}
			if self.page not in pages:
				frappe.throw(_("This section is not allowed on this page"), frappe.ValidationError)

	def _validate_contents(self):
		seen = set()
		for row in self.contents:
			validate_link(row.link_value)
			row.row_key = row.row_key or ""
			key = (row.field_key, row.language, row.row_key)
			if key in seen:
				frappe.throw(_("This field already has a value for that language"), frappe.ValidationError)
			seen.add(key)
