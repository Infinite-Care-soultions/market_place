# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import re

import frappe
from frappe import _
from frappe.utils.html_utils import sanitize_html

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
FONTS = ("Cairo", "Tajawal", "IBM Plex Sans Arabic", "Noto Naskh Arabic")
BORDER_RADIUS = ("Small", "Medium", "Large")
BUTTON_STYLES = ("Filled", "Outline", "Soft")
PADDING_SIZES = ("Small", "Medium", "Large")
MANDATORY_PAGES = ("home", "shop", "about", "terms")
LOCKED_PAGES = ("home", "shop")
GLOBAL_COMPONENTS = ("header", "footer")
ICONS = (
	"delivery",
	"returns",
	"cash",
	"support",
	"shield",
	"paw",
	"food",
	"toy",
	"health",
	"grooming",
	"heart",
	"cart",
	"search",
	"user",
	"chevron",
	"close",
)


def validate_color(value, allow_empty=False):
	if not value:
		if allow_empty:
			return value
		frappe.throw(_("Enter a color as # followed by six hex digits"), frappe.ValidationError)
	if not HEX_COLOR.match(value):
		frappe.throw(_("Enter a color as # followed by six hex digits"), frappe.ValidationError)
	return value.upper()


def validate_font(value, allow_empty=False):
	if not value:
		if allow_empty:
			return
		frappe.throw(_("Choose a font from the list"), frappe.ValidationError)
	if value not in FONTS:
		frappe.throw(_("Choose a font from the list"), frappe.ValidationError)


def validate_choice(value, allowed, label, allow_empty=False):
	if not value:
		if allow_empty:
			return
		frappe.throw(_("Choose a valid {0}").format(label), frappe.ValidationError)
	if value not in allowed:
		frappe.throw(_("Choose a valid {0}").format(label), frappe.ValidationError)


def validate_link(value):
	if not value:
		return
	link = value.strip()
	lowered = link.lower()
	if lowered.startswith("javascript:") or lowered.startswith("data:") or link.startswith("//"):
		frappe.throw(_("Enter a site path or an https link"), frappe.ValidationError)
	if link.startswith("/") or link.startswith("https://"):
		return
	frappe.throw(_("Enter a site path or an https link"), frappe.ValidationError)


def clean_rich_text(value):
	if not value:
		return value
	return sanitize_html(value, always_sanitize=True)


# Colour contrast (WCAG 2.x relative luminance).

MIN_CONTRAST = 4.5


def luminance(hex_color):
	def channel(value):
		value = value / 255
		return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

	red, green, blue = (int(hex_color[index : index + 2], 16) for index in (1, 3, 5))
	return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def contrast(first, second):
	light, dark = sorted((luminance(first), luminance(second)), reverse=True)
	return (light + 0.05) / (dark + 0.05)


def readable_on(background, preferred, fallbacks=("#FFFFFF", "#1F2933")):
	"""The preferred text colour if it reads on this background, else the best fallback."""
	if contrast(background, preferred) >= MIN_CONTRAST:
		return preferred
	return max(fallbacks, key=lambda colour: contrast(background, colour))


def ink_for(colour, background):
	"""Darken (or lighten) `colour` just enough to read as text on `background`."""
	red, green, blue = (int(colour[index : index + 2], 16) for index in (1, 3, 5))
	towards_dark = luminance(background) > 0.4
	for step in range(0, 21):
		factor = 1 - step * 0.05
		if towards_dark:
			candidate = "#{:02X}{:02X}{:02X}".format(int(red * factor), int(green * factor), int(blue * factor))
		else:
			candidate = "#{:02X}{:02X}{:02X}".format(*(int(c + (255 - c) * (1 - factor)) for c in (red, green, blue)))
		if contrast(candidate, background) >= MIN_CONTRAST:
			return candidate
	return "#1F2933" if towards_dark else "#FFFFFF"


def theme_contrast_warnings(theme):
	"""Owner-facing notes for colour pairs below 4.5:1. The renderer corrects them on the page."""
	notes = []
	try:
		if contrast(theme["primary_color"], theme["button_text_color"]) < MIN_CONTRAST:
			notes.append(_("Button text is hard to read on the primary colour. The shop uses a readable colour instead."))
		if contrast(theme["background_color"], theme["text_color"]) < MIN_CONTRAST:
			notes.append(_("Text is hard to read on the background colour."))
		if contrast(theme["background_color"], theme["primary_color"]) < MIN_CONTRAST:
			notes.append(_("The primary colour is light for links and titles. The shop uses a darker shade for text."))
	except (KeyError, TypeError, ValueError):
		return notes
	return notes
