# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import frappe

from market_place.storefront import get_cart, get_wishlist, list_products

no_cache = 1
sitemap = 0


def get_context(context):
	lang = _language()
	context.lang = lang
	context.direction = "ltr" if lang == "en" else "rtl"
	context.title = "Pet Shop" if lang == "en" else "متجر الحيوانات"
	context.base_template = "market_place/templates/spike_base.html"
	context.products = list_products()
	context.cart = _safe(get_cart)
	context.wishlist = _safe(get_wishlist)
	context.no_cache = 1


def _language():
	lang = None
	request = getattr(frappe.local, "request", None)
	if request is not None:
		lang = request.args.get("lang")
	if not lang and getattr(frappe, "form_dict", None):
		lang = frappe.form_dict.get("lang")
	return "en" if lang == "en" else "ar"


def _safe(reader):
	try:
		return reader()
	except frappe.ValidationError:
		return []
