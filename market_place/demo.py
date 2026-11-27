# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Import the demo Item CSV. This does not run during install or migrate."""

import csv
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import flt

from market_place.storefront import selling_price_list

COLUMNS = (
	"item_code",
	"item_name",
	"item_group",
	"standard_rate",
	"pet_type",
	"life_stage",
	"size",
	"opening_qty",
)
TEMPLATE = Path(__file__).resolve().parent / "data" / "items.csv"


def import_demo_items(path=None):
	"""Create listed Items, prices, and opening stock from the demo CSV."""
	path = Path(path or TEMPLATE)
	warehouse = frappe.db.get_single_value("Shop Settings", "default_warehouse")
	company = frappe.db.get_single_value("Shop Settings", "company")
	price_list = selling_price_list()
	if not price_list:
		frappe.throw(_("Set the selling price list before importing demo items"), frappe.ValidationError)
	created = []
	with path.open(newline="", encoding="utf-8") as handle:
		reader = csv.DictReader(handle)
		missing = [column for column in COLUMNS if column not in (reader.fieldnames or [])]
		if missing:
			frappe.throw(_("The demo file is missing {0}").format(", ".join(missing)), frappe.ValidationError)
		for row in reader:
			created.append(_import_row(row, price_list, company, warehouse))
	return created


def _import_row(row, price_list, company, warehouse):
	code = (row.get("item_code") or "").strip()
	if not code:
		frappe.throw(_("Each demo row needs an item code"), frappe.ValidationError)
	group = (row.get("item_group") or "").strip() or "Products"
	_ensure_group(group)
	if not frappe.db.exists("Item", code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": (row.get("item_name") or code).strip(),
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"is_sales_item": 1,
				"show_on_website": 1,
				"standard_rate": flt(row.get("standard_rate")),
				"pet_type": (row.get("pet_type") or "").strip(),
				"life_stage": (row.get("life_stage") or "").strip(),
				"size": (row.get("size") or "").strip(),
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Item Price", {"item_code": code, "price_list": price_list}):
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": code,
				"price_list": price_list,
				"price_list_rate": flt(row.get("standard_rate")),
			}
		).insert(ignore_permissions=True)
	qty = flt(row.get("opening_qty"))
	if qty > 0:
		if not warehouse or not company:
			frappe.throw(_("Set the shop warehouse and company before importing stock"), frappe.ValidationError)
		entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"purpose": "Material Receipt",
				"company": company,
				"items": [
					{
						"item_code": code,
						"qty": qty,
						"t_warehouse": warehouse,
						"basic_rate": flt(row.get("standard_rate")) or 1,
						"allow_zero_valuation_rate": 1,
					}
				],
			}
		).insert(ignore_permissions=True)
		entry.submit()
	return code


def _ensure_group(name):
	if frappe.db.exists("Item Group", name):
		return
	parent = "All Item Groups" if frappe.db.exists("Item Group", "All Item Groups") else None
	frappe.get_doc(
		{
			"doctype": "Item Group",
			"item_group_name": name,
			"parent_item_group": parent,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)
