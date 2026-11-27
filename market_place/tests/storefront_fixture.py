# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Render the marketplace home with a demo catalog, for browser checks.

Everything happens inside one transaction that is always rolled back, so the
site keeps its own pages, catalog, and publication. Run it with:

    bench --site 123pets.localhost execute \\
        market_place.tests.storefront_fixture.write_home \\
        --kwargs "{'path': '/tmp/home', 'language': 'ar'}"

It writes `<path>.html`. `tests/browser/check_storefront.py` drives that file.
"""

import frappe

LONG_NAMES = (
	"طعام جاف متكامل للكلاب البالغة من السلالات الكبيرة بنكهة الدجاج والأرز",
	"لعبة ريش تفاعلية للقطط مع جرس صغير وعصا مرنة طويلة",
	"قفص طيور واسع من الحديد المطلي مع أوعية طعام وماء",
	"فلتر مياه هادئ لأحواض الأسماك حتى مئة لتر",
	"نشارة خشب طبيعية للأرانب والهامستر خالية من الغبار",
	"شامبو لطيف للجراء بخلاصة الصبار",
	"طوق جلدي قابل للتعديل للقطط",
	"وعاء ستانلس ستيل مزدوج للكلاب",
)


def write_home(path, language="ar"):
	"""Developer tool, not whitelisted. `path` comes from the bench command line."""
	user = frappe.session.user
	try:
		html = _render_home(language)
		with open(f"{path}.html", "w", encoding="utf-8") as handle:
			handle.write(html)
		return f"{path}.html"
	finally:
		frappe.db.rollback()
		frappe.set_user(user)


def _render_home(language):
	from market_place.builder import render_draft
	from market_place.install import _seed_home_layout
	from market_place.storefront import selling_price_list

	frappe.set_user("Administrator")
	for name in frappe.get_all("Component Instance", filters={"page": "home", "is_global": 0}, pluck="name"):
		frappe.delete_doc("Component Instance", name, ignore_permissions=True, force=1)
	_seed_home_layout()
	_hero_autoplay()

	department = _group("مستلزمات الحيوانات", is_group=1)
	leaves = ["كلاب", "قطط", "طيور", "أسماك", "حيوانات صغيرة"]
	for leaf in leaves:
		frappe.db.set_value("Item Group", leaf, "parent_item_group", department, update_modified=False)
	frappe.db.set_value("Item Group", department, "is_group", 1, update_modified=False)
	brands = ["Paw Pantry", "Nile Nest", "Soft Paw"]
	price_list = selling_price_list()
	for index, name in enumerate(LONG_NAMES):
		code = f"FIX-{index:02d}"
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": name,
				"item_group": leaves[index % len(leaves)],
				"brand": brands[index % len(brands)],
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"show_on_website": 1,
				"pet_type": "Dog",
			}
		).insert(ignore_permissions=True)
		if price_list:
			frappe.get_doc(
				{"doctype": "Item Price", "item_code": code, "price_list": price_list, "price_list_rate": 50 + index * 15}
			).insert(ignore_permissions=True)
	_header_department(department)
	return render_draft("home", language)


def _group(name, is_group=0):
	if not frappe.db.exists("Item Group", name):
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": "All Item Groups", "is_group": is_group}
		).insert(ignore_permissions=True)
	return name


def _hero_autoplay():
	hero = frappe.get_doc("Component Instance", {"page": "home", "component_type": "hero"})
	for key, value in (("autoplay", "on"), ("interval_seconds", "4")):
		rows = [row for row in hero.contents if row.field_key == key]
		if rows:
			rows[0].select_value = value
		else:
			hero.append("contents", {"field_key": key, "row_key": "", "language": "ar", "select_value": value})
	hero.save(ignore_permissions=True)


def _header_department(department):
	header = frappe.get_doc("Component Instance", {"component_type": "header", "is_global": 1})
	keep = [row for row in header.contents if not (row.field_key or "").startswith("departments.")]
	header.set("contents", [])
	for row in keep:
		header.append("contents", row.as_dict(no_default_fields=True))
	header.append(
		"contents",
		{"field_key": "departments.item_group", "row_key": "fixture-dept", "language": "ar", "select_value": department},
	)
	header.save(ignore_permissions=True)
