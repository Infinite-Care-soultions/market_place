# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Public sitemap for published pages and listed products."""

from urllib.parse import quote
from xml.sax.saxutils import escape

import frappe
from frappe.utils import get_url

from market_place.renderer import load_snapshot
from market_place.storefront import _listed_filters

EXCLUDED = ("/builder-preview", "/order-confirmation", "/cart", "/wishlist", "/checkout")


def public_paths():
	"""Published page routes plus one route per listed product."""
	paths = []
	snapshot = load_snapshot()
	for page in (snapshot or {}).get("pages") or []:
		paths.append(_route(page.get("route")))
	for code in frappe.get_all("Item", filters=_listed_filters(), pluck="name", order_by="name asc"):
		paths.append("/product/" + quote(code, safe=""))
	return [path for path in paths if path not in EXCLUDED]


def sitemap_xml():
	lines = [
		'<?xml version="1.0" encoding="UTF-8"?>',
		'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
	]
	for path in public_paths():
		lines.append(f"<url><loc>{escape(get_url(path))}</loc></url>")
	lines.append("</urlset>")
	return "\n".join(lines)


def _route(route):
	route = (route or "/").strip() or "/"
	if not route.startswith("/"):
		route = "/" + route
	return route
