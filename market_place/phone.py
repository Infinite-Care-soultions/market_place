# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import re

import frappe
from frappe import _

MOBILE = re.compile(r"^01[0125][0-9]{8}$")


def normalize_phone(raw):
	"""Normalize an Egyptian mobile number to 01XXXXXXXXX."""
	text = re.sub(r"[\s-]", "", str(raw or ""))
	if re.fullmatch(r"\+20\d{10}", text):
		text = "0" + text[3:]
	elif re.fullmatch(r"0020\d{10}", text):
		text = "0" + text[4:]
	elif re.fullmatch(r"20\d{10}", text):
		text = "0" + text[2:]
	if not MOBILE.fullmatch(text):
		frappe.throw(_("Enter a valid Egyptian mobile number"), frappe.ValidationError)
	return text


def validate_contact_phone(raw):
	"""Accept an Egyptian mobile number or a landline. Empty is allowed."""
	text = re.sub(r"[\s-]", "", str(raw or ""))
	if not text:
		return
	try:
		normalize_phone(text)
		return
	except frappe.ValidationError:
		pass
	if re.fullmatch(r"0[2-9][0-9]{7,8}", text):
		return
	frappe.throw(_("Enter an Egyptian mobile or landline number"), frappe.ValidationError)


def whatsapp_href(raw):
	"""Return a wa.me link for an Egyptian mobile number, or an empty string."""
	text = re.sub(r"[\s-]", "", str(raw or ""))
	if not text:
		return ""
	try:
		number = normalize_phone(text)
	except frappe.ValidationError:
		return ""
	return "https://wa.me/2" + number
