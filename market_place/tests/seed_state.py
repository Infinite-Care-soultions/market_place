# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Put the shipped install seed back, inside the current test transaction.

Some tests assert the seed content (theme colours, the seed hero title, the
seed header). A live site has the owner's own content, so those tests call
`restore_shipped_seed()` first. FrappeTestCase rolls the changes back.
"""

import frappe

from market_place.install import PAGES, SECTIONS, SEED_THEME, _seed_global, _seed_section

SEED_DEPARTMENT = "Consumable"


def restore_shipped_seed():
	theme = frappe.get_doc("Site Theme")
	theme.update(SEED_THEME)
	theme.save(ignore_permissions=True)
	for page in PAGES:
		doc = frappe.get_doc("Site Page", page["page_key"])
		doc.update(page)
		doc.save(ignore_permissions=True)
	for name in frappe.get_all("Component Instance", filters={"is_global": 0}, pluck="name"):
		frappe.delete_doc("Component Instance", name, ignore_permissions=True, force=1)
	for kind in ("header", "footer"):
		# The controller refuses to delete a global section. Remove it directly, then reseed it.
		for name in frappe.get_all("Component Instance", filters={"component_type": kind, "is_global": 1}, pluck="name"):
			frappe.db.delete("Component Content", {"parent": name})
			frappe.db.delete("Component Instance", {"name": name})
	_seed_global("header", "title", "text", "متجر الحيوانات", "Pet Shop")
	_seed_global("footer", "note", "text", "جميع الحقوق محفوظة", "All rights reserved")
	_pin_department()
	for page_key, component_type, field_key, value_type, arabic, english in SECTIONS:
		_seed_section(page_key, component_type, field_key, value_type, arabic, english)


def _pin_department():
	"""The seed picks the first leaf Item Group. Pin it so the result does not depend on the catalog."""
	if not frappe.db.exists("Item Group", SEED_DEPARTMENT):
		return
	header = frappe.get_doc("Component Instance", {"component_type": "header", "is_global": 1})
	for row in header.contents:
		if row.field_key == "departments.item_group":
			row.select_value = SEED_DEPARTMENT
	header.save(ignore_permissions=True)
