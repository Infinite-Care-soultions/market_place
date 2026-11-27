# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import hashlib
import json
import re
import uuid

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import add_days, cint, flt, now_datetime, today

from market_place.phone import normalize_phone
from market_place.storefront import clear_cart, get_cart, guest_key, selling_price_list

GUEST_ERROR = "تعذر إتمام الطلب. راجع البيانات وحاول مرة أخرى."
UUID4 = re.compile(
	r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
	re.IGNORECASE,
)
SUCCESS_WINDOW = 60 * 60


def validate_checkout_captcha(payload):
	"""Extension point. V1 accepts every checkout."""
	return None


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=20, seconds=10 * 60, methods=["POST"])
def place_order(
	idempotency_key,
	customer_name,
	mobile,
	governorate_key,
	address,
	order_notes=None,
	company_website=None,
	**client_payload,
):
	"""Create one Draft Sales Order from the server cart."""
	for field in ("rate", "price", "warehouse", "items", "item_code"):
		client_payload.pop(field, None)
	payload = {
		"idempotency_key": idempotency_key,
		"customer_name": customer_name,
		"mobile": mobile,
		"governorate_key": governorate_key,
		"address": address,
		"order_notes": order_notes,
		"company_website": company_website,
	}
	validate_checkout_captcha(payload)
	if (company_website or "").strip():
		return {"ok": True, "sales_order": None, "replay": False}
	result = None
	for attempt in range(2):
		try:
			frappe.db.savepoint("mp_checkout")
			result = _place_order(payload)
			break
		except (frappe.QueryDeadlockError, frappe.DuplicateEntryError):
			# The other checkout committed the customer after this snapshot started.
			frappe.db.rollback()
			if attempt == 1:
				error = frappe.ValidationError(GUEST_ERROR)
				error.checkout_failure = frappe.get_traceback()
				raise error
		except Exception:
			trace = frappe.get_traceback()
			try:
				frappe.db.rollback(save_point="mp_checkout")
			except Exception:
				frappe.db.rollback()
			error = frappe.ValidationError(GUEST_ERROR)
			error.checkout_failure = trace
			raise error
	if result.get("replay"):
		_remember_order(result["sales_order"])
		return result
	frappe.db.commit()
	_after_commit(result)
	return result


@frappe.whitelist()
def confirm_order(name):
	"""Submit a draft website order after a fresh stock check."""
	_check_owner()
	order = frappe.get_doc("Sales Order", name)
	if order.docstatus != 0 or order.order_source != "Website":
		frappe.throw(_("Only a draft website order can be confirmed"), frappe.ValidationError)
	settings = _settings()
	for item in order.items:
		available = available_qty(item.item_code, item.warehouse, exclude_order=order.name)
		if available < flt(item.qty):
			frappe.throw(
				_("Only {0} of {1} remains in {2}").format(available, item.item_code, item.warehouse),
				frappe.ValidationError,
			)
	order.flags.ignore_permissions = True
	order.submit()
	return order.name


@frappe.whitelist()
def cancel_order(name):
	"""Cancel through ERPNext's Sales Order workflow."""
	_check_owner()
	order = frappe.get_doc("Sales Order", name)
	if order.order_source != "Website":
		frappe.throw(_("This is not a website order"), frappe.ValidationError)
	order.flags.ignore_permissions = True
	order.cancel()
	return order.name


@frappe.whitelist()
def list_orders(from_date=None, to_date=None, status=None):
	_check_owner()
	filters = {"order_source": "Website"}
	if status:
		filters["status"] = status
	if from_date and to_date:
		filters["transaction_date"] = ["between", [from_date, to_date]]
	elif from_date:
		filters["transaction_date"] = [">=", from_date]
	elif to_date:
		filters["transaction_date"] = ["<=", to_date]
	orders = frappe.get_all(
		"Sales Order",
		filters=filters,
		fields=[
			"name",
			"customer_name",
			"customer_phone",
			"governorate",
			"transaction_date",
			"grand_total",
			"status",
			"docstatus",
		],
		order_by="transaction_date desc, creation desc",
		limit_page_length=100,
	)
	number = frappe.db.get_single_value("Shop Settings", "owner_whatsapp_number") or ""
	digits = re.sub(r"\D", "", number)
	return {"orders": orders, "whatsapp": f"https://wa.me/{digits}" if digits else ""}


def confirmation_order():
	"""Return the order stored for this session. The client cannot name an order."""
	sid = guest_key(create=False)
	if not sid:
		return None
	name = frappe.cache().get_value(f"market_place:confirm:{sid}", expires=True)
	if not name or not frappe.db.exists("Sales Order", name):
		return None
	return frappe.db.get_value(
		"Sales Order",
		name,
		["name", "customer_name", "grand_total", "status"],
		as_dict=True,
	)


def checkout_governorates(language="ar"):
	label = "name_en" if language == "en" else "name_ar"
	rows = []
	for fee in frappe.get_single("Shop Settings").shipping_fees:
		if not fee.enabled:
			continue
		rows.append(
			{
				"key": fee.governorate,
				"label": frappe.db.get_value("Governorate", fee.governorate, label) or fee.governorate,
				"fee": flt(fee.fee),
			}
		)
	return rows


def available_qty(item_code, warehouse, exclude_order=None):
	bin_name = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "name")
	if bin_name:
		row = frappe.db.sql(
			"""
			select actual_qty, reserved_qty
			from `tabBin`
			where name = %s
			for update
			""",
			bin_name,
			as_dict=True,
		)
		actual = flt(row[0].actual_qty) if row else 0
		reserved = flt(row[0].reserved_qty) if row else 0
	else:
		actual = 0
		reserved = 0
	params = [item_code, warehouse]
	exclude_sql = ""
	if exclude_order:
		exclude_sql = " and so.name != %s"
		params.append(exclude_order)
	ordered = frappe.db.sql(
		f"""
		select coalesce(sum(item.qty), 0)
		from `tabSales Order Item` item
		inner join `tabSales Order` so on so.name = item.parent
		where so.docstatus = 0
			and so.order_source = 'Website'
			and item.item_code = %s
			and item.warehouse = %s
			{exclude_sql}
		""",
		params,
	)[0][0]
	return actual - reserved - flt(ordered)


def _place_order(payload):
	key = (payload.get("idempotency_key") or "").strip()
	if not UUID4.match(key):
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	settings = _settings()
	_require_checkout_settings(settings)
	phone = normalize_phone(payload.get("mobile"))
	name = (payload.get("customer_name") or "").strip()
	address = (payload.get("address") or "").strip()
	notes = (payload.get("order_notes") or "").strip()
	governorate_key = (payload.get("governorate_key") or "").strip()
	if not 2 <= len(name) <= 140 or not 10 <= len(address) <= 240 or len(notes) > 1000:
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	if not frappe.db.exists("Governorate", governorate_key):
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	cart = get_cart()
	digest = _payload_hash(phone, governorate_key, address, notes, cart)
	existing = frappe.db.get_value(
		"Checkout Request", key, ["payload_hash", "sales_order"], as_dict=True
	)
	if existing:
		if not existing.sales_order or not _same_request(existing, digest, phone, governorate_key, address, notes, cart):
			frappe.throw(GUEST_ERROR, frappe.ValidationError)
		return {"ok": True, "sales_order": existing.sales_order, "replay": True, "customer": None}
	if not cart:
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	_check_success_limits(phone)
	shipping_fee = _shipping_fee(settings, governorate_key)
	lines = _priced_lines(cart, settings)
	net_total = sum(flt(line["rate"]) * flt(line["qty"]) for line in lines)
	shipping = 0 if flt(settings.free_shipping_threshold) > 0 and net_total >= flt(settings.free_shipping_threshold) else shipping_fee
	customer, others = _customer(phone, name, settings)
	address_name = _address(customer, address, governorate_key, phone)
	request = frappe.get_doc(
		{
			"doctype": "Checkout Request",
			"idempotency_key": key,
			"normalized_phone": phone,
			"payload_hash": digest,
			"created_on": now_datetime(),
		}
	).insert(ignore_permissions=True)
	order = _sales_order(
		settings,
		customer,
		address_name,
		phone,
		governorate_key,
		address,
		notes,
		lines,
		shipping,
		request.name,
		others,
	)
	request.db_set("sales_order", order.name)
	return {
		"ok": True,
		"sales_order": order.name,
		"customer": customer,
		"replay": False,
		"phone": phone,
	}


def _sales_order(settings, customer, address_name, phone, governorate_key, address, notes, lines, shipping, request_name, others):
	delivery = add_days(today(), cint(settings.delivery_lead_days))
	order = frappe.new_doc("Sales Order")
	order.update(
		{
			"naming_series": "SAL-ORD-.YYYY.-",
			"customer": customer,
			"company": settings.company,
			"currency": "EGP",
			"selling_price_list": settings.selling_price_list,
			"transaction_date": today(),
			"delivery_date": delivery,
			"order_type": "Shopping Cart",
			"ignore_pricing_rule": 1,
			"reserve_stock": 0,
			"customer_address": address_name,
			"shipping_address_name": address_name,
			"customer_phone": phone,
			"governorate": governorate_key,
			"delivery_address_text": address,
			"order_notes": notes,
			"order_source": "Website",
			"checkout_request": request_name,
		}
	)
	for line in lines:
		order.append(
			"items",
			{
				"item_code": line["item_code"],
				"qty": line["qty"],
				"uom": line["uom"],
				"rate": line["rate"],
				"price_list_rate": line["rate"],
				"warehouse": settings.default_warehouse,
				"delivery_date": delivery,
			},
		)
	if settings.sales_taxes_and_charges_template:
		from erpnext.controllers.accounts_controller import get_taxes_and_charges

		order.taxes_and_charges = settings.sales_taxes_and_charges_template
		order.extend("taxes", get_taxes_and_charges("Sales Taxes and Charges Template", order.taxes_and_charges))
	account = _shipping_account(settings.company)
	cost_center = frappe.db.get_value("Company", settings.company, "cost_center")
	order.append(
		"taxes",
		{
			"charge_type": "Actual",
			"account_head": account,
			"description": "Shipping",
			"tax_amount": shipping,
			"cost_center": cost_center,
		},
	)
	order.flags.ignore_permissions = True
	order.run_method("set_missing_values")
	order.ignore_pricing_rule = 1
	rates = {line["item_code"]: line["rate"] for line in lines}
	for item in order.items:
		if item.item_code not in rates:
			continue
		item.rate = rates[item.item_code]
		item.price_list_rate = rates[item.item_code]
		item.warehouse = settings.default_warehouse
		item.delivery_date = delivery
	order.calculate_taxes_and_totals()
	order.insert(ignore_permissions=True)
	if lines and others:
		order.add_comment("Comment", _("Other matching customers: {0}").format(", ".join(others)))
	return order


def _priced_lines(cart, settings):
	from market_place.storefront import _rates_for

	lines = []
	for entry in cart:
		item = frappe.db.get_value(
			"Item",
			entry["item_code"],
			["name", "item_name", "stock_uom", "disabled", "is_sales_item", "show_on_website"],
			as_dict=True,
		)
		if not item or item.disabled or not item.is_sales_item or not item.show_on_website:
			frappe.throw(GUEST_ERROR, frappe.ValidationError)
		available = available_qty(item.name, settings.default_warehouse)
		if available < flt(entry["qty"]):
			frappe.throw(GUEST_ERROR, frappe.ValidationError)
		rate = _rates_for([item], {item.name: entry["qty"]}).get(item.name)
		if rate is None:
			frappe.throw(GUEST_ERROR, frappe.ValidationError)
		lines.append(
			{"item_code": item.name, "qty": flt(entry["qty"]), "rate": flt(rate), "uom": item.stock_uom}
		)
	return lines


def _customer(phone, customer_name, settings):
	current = frappe.db.get_value("Shop Customer Phone", phone, "customer")
	if current and not frappe.db.get_value("Customer", current, "disabled"):
		return current, []
	matches = _customers_for_phone(phone)
	if matches:
		chosen = matches[0]
		_insert_phone(phone, chosen)
		others = [
			frappe.db.get_value("Customer", name, "customer_name") or name
			for name in matches[1:]
		]
		return chosen, [name for name in others if name]
	frappe.db.savepoint("mp_customer")
	try:
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": customer_name,
				"customer_type": "Individual",
				"customer_group": settings.default_customer_group,
				"territory": settings.default_territory,
			}
		).insert(ignore_permissions=True)
		contact = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": customer_name,
				"links": [{"link_doctype": "Customer", "link_name": customer.name}],
				"phone_nos": [{"phone": phone, "is_primary_phone": 1, "is_primary_mobile_no": 1}],
			}
		).insert(ignore_permissions=True)
		customer.customer_primary_contact = contact.name
		customer.save(ignore_permissions=True)
		_insert_phone(phone, customer.name)
		return customer.name, []
	except frappe.DuplicateEntryError:
		frappe.db.rollback(save_point="mp_customer")
		winner = frappe.db.get_value("Shop Customer Phone", phone, "customer")
		if not winner:
			raise
		return winner, []


def _insert_phone(phone, customer):
	if frappe.db.exists("Shop Customer Phone", phone):
		return
	frappe.get_doc(
		{"doctype": "Shop Customer Phone", "normalized_phone": phone, "customer": customer}
	).insert(ignore_permissions=True)


def _customers_for_phone(phone):
	variants = _phone_variants(phone)
	names = set()
	for row in frappe.get_all(
		"Contact Phone",
		filters={"phone": ["in", variants]},
		fields=["parent"],
		limit_page_length=0,
	):
		for link in frappe.get_all(
			"Dynamic Link",
			filters={"parent": row.parent, "parenttype": "Contact", "link_doctype": "Customer"},
			pluck="link_name",
		):
			names.add(link)
	for field in ("mobile_no", "phone"):
		if not frappe.get_meta("Contact").has_field(field):
			continue
		for contact in frappe.get_all("Contact", filters={field: ["in", variants]}, pluck="name"):
			for link in frappe.get_all(
				"Dynamic Link",
				filters={"parent": contact, "parenttype": "Contact", "link_doctype": "Customer"},
				pluck="link_name",
			):
				names.add(link)
	if not names:
		return []
	return frappe.get_all(
		"Customer",
		filters={"name": ["in", list(names)], "disabled": 0},
		pluck="name",
		order_by="creation asc",
	)


def _phone_variants(phone):
	national = phone[1:]
	return [phone, f"+20{national}", f"0020{national}", f"20{national}"]


def _address(customer, address, governorate_key, phone):
	city = frappe.db.get_value("Governorate", governorate_key, "name_ar") or governorate_key
	current = frappe.db.sql(
		"""
		select address.name
		from `tabAddress` address
		inner join `tabDynamic Link` link on link.parent = address.name
		where link.link_doctype = 'Customer'
			and link.link_name = %s
			and address.address_type = 'Shipping'
			and address.country = 'Egypt'
			and address.address_line1 = %s
			and address.city = %s
		order by address.creation asc
		limit 1
		""",
		(customer, address, city),
	)
	if current:
		return current[0][0]
	customer_name = frappe.db.get_value("Customer", customer, "customer_name") or customer
	doc = frappe.get_doc(
		{
			"doctype": "Address",
			"address_title": customer_name,
			"address_type": "Shipping",
			"address_line1": address,
			"city": city,
			"state": city,
			"country": "Egypt",
			"phone": phone,
			"is_shipping_address": 1,
			"links": [{"link_doctype": "Customer", "link_name": customer}],
		}
	).insert(ignore_permissions=True)
	return doc.name


def shipping_preview(governorate_key, item_total, language="ar"):
	"""Display-only fee for the cart page, from the delivery-location cookie.

	Checkout never reads this. It recalculates from the submitted governorate_key.
	"""
	if not governorate_key:
		return None
	settings = _settings()
	row = next((fee for fee in settings.shipping_fees if fee.governorate == governorate_key and fee.enabled), None)
	if row is None:
		return None
	threshold = flt(settings.free_shipping_threshold)
	free = threshold > 0 and flt(item_total) >= threshold
	label = frappe.db.get_value("Governorate", governorate_key, "name_en" if language == "en" else "name_ar")
	return {"governorate": governorate_key, "label": label or governorate_key, "fee": 0 if free else flt(row.fee), "free": free}


def _shipping_fee(settings, governorate_key):
	for row in settings.shipping_fees:
		if row.governorate == governorate_key and row.enabled:
			return flt(row.fee)
	frappe.throw(GUEST_ERROR, frappe.ValidationError)


def _shipping_account(company):
	account = frappe.db.get_value(
		"Account",
		{"company": company, "account_number": "5205", "is_group": 0},
		"name",
	)
	if account:
		return account
	account = frappe.db.get_value(
		"Account",
		{"company": company, "account_type": "Chargeable", "is_group": 0},
		"name",
	)
	if not account:
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	return account


def _settings():
	return frappe.get_single("Shop Settings")


def _require_checkout_settings(settings):
	if not settings.guest_checkout_enabled:
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	if not all(
		[
			settings.company,
			settings.selling_price_list or selling_price_list(),
			settings.default_customer_group,
			settings.default_territory,
			settings.default_warehouse,
		]
	):
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	if not settings.selling_price_list:
		settings.selling_price_list = selling_price_list()


def _same_request(existing, digest, phone, governorate, address, notes, cart):
	"""A retry matches the stored request. After success the cart is empty, so compare the order lines."""
	if existing.payload_hash == digest:
		return True
	if cart:
		return False
	lines = frappe.get_all(
		"Sales Order Item",
		filters={"parent": existing.sales_order},
		fields=["item_code", "qty"],
	)
	return _payload_hash(phone, governorate, address, notes, lines) == existing.payload_hash


def _payload_hash(phone, governorate, address, notes, cart):
	body = {
		"phone": phone,
		"governorate": governorate,
		"address": address,
		"notes": notes,
		"lines": sorted(
			({"item_code": line["item_code"], "qty": flt(line["qty"])} for line in cart),
			key=lambda line: line["item_code"],
		),
	}
	return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _check_success_limits(phone):
	bucket = now_datetime().strftime("%Y%m%d%H")
	ip = getattr(frappe.local, "request_ip", None) or "0.0.0.0"
	if _counter(f"market_place:orders:phone:{phone}:{bucket}") >= 5:
		frappe.throw(GUEST_ERROR, frappe.ValidationError)
	if _counter(f"market_place:orders:ip:{ip}:{bucket}") >= 10:
		frappe.throw(GUEST_ERROR, frappe.ValidationError)


def _counter(key):
	return cint(frappe.cache().get_value(key, expires=True))


def _after_commit(result):
	try:
		clear_cart()
	except Exception:
		frappe.log_error(title="Shop cart clear failed", message=frappe.get_traceback())
	_increment_counters(result.get("phone"))
	_notify_owner(result["sales_order"])
	_remember_order(result["sales_order"])


def _increment_counters(phone):
	if not phone:
		return
	bucket = now_datetime().strftime("%Y%m%d%H")
	ip = getattr(frappe.local, "request_ip", None) or "0.0.0.0"
	for key in (f"market_place:orders:phone:{phone}:{bucket}", f"market_place:orders:ip:{ip}:{bucket}"):
		frappe.cache().set_value(key, _counter(key) + 1, expires_in_sec=SUCCESS_WINDOW)


def _remember_order(sales_order):
	sid = guest_key(create=False)
	if not sid:
		return
	frappe.cache().set_value(f"market_place:confirm:{sid}", sales_order, expires_in_sec=SUCCESS_WINDOW)


def _notify_owner(sales_order):
	email = frappe.db.get_single_value("Shop Settings", "owner_notification_email")
	if not email:
		return
	order = frappe.get_doc("Sales Order", sales_order)
	lines = "".join(
		f"<li>{item.item_name} × {item.qty} — {flt(item.amount):.2f}</li>" for item in order.items
	)
	governorate = frappe.db.get_value("Governorate", order.governorate, "name_ar") or order.governorate
	message = (
		f"<p>طلب جديد {order.name}</p>"
		f"<p>{order.customer_name}</p>"
		f"<p>{order.customer_phone}</p>"
		f"<p>{governorate}</p>"
		f"<p>{order.delivery_address_text or ''}</p>"
		f"<ul>{lines}</ul>"
		f"<p>الإجمالي {flt(order.grand_total):.2f} ج.م</p>"
	)
	try:
		frappe.sendmail(recipients=[email], subject=f"طلب جديد {order.name}", message=message, delayed=False)
	except Exception:
		frappe.log_error(title="Shop order email failed", message=frappe.get_traceback())


def _check_owner():
	user = frappe.session.user
	if user == "Administrator":
		return
	roles = set(frappe.get_roles())
	if "System Manager" in roles or "Shop Builder Manager" in roles:
		return
	frappe.throw(_("You cannot manage shop orders"), frappe.PermissionError)


def new_idempotency_key():
	return str(uuid.uuid4())
