# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from market_place.validation import (
	BORDER_RADIUS,
	BUTTON_STYLES,
	validate_choice,
	validate_color,
	validate_font,
)


class SiteTheme(Document):
	def validate(self):
		if self.default_language != "ar":
			frappe.throw(_("Arabic is the default language"), frappe.ValidationError)
		for field in (
			"primary_color",
			"secondary_color",
			"accent_color",
			"background_color",
			"text_color",
			"button_text_color",
		):
			self.set(field, validate_color(self.get(field)))
		validate_font(self.heading_font)
		validate_font(self.body_font)
		size = int(self.base_font_size or 0)
		if size < 14 or size > 20:
			frappe.throw(_("Base font size must be from 14 to 20"), frappe.ValidationError)
		validate_choice(self.border_radius, BORDER_RADIUS, "border radius")
		validate_choice(self.button_style, BUTTON_STYLES, "button style")
