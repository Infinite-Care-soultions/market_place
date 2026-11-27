# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Guest catalog, cart, and wishlist for the pet shop.

The cart and wishlist live in site-prefixed Redis keys. A line stores
item_code and qty only. Prices are resolved later from the Price List.
"""

import re
from functools import wraps
from urllib.parse import quote, unquote

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, flt, getdate, today

from market_place.validation import clean_rich_text

CART_TTL_SECONDS = 14 * 24 * 60 * 60
PAGE_SIZE = 24
NEW_ITEM_DAYS = 14
SESSION_KEY_PATTERN = re.compile(r"^[A-Za-z0-9]{20,64}$")
GUEST_COOKIE = "mp_guest"
GUEST_RATE = 120  # guest cart, wishlist, and catalog calls per IP per minute
SUGGEST_RATE = 60
SUGGEST_LIMIT = 8
SUGGEST_MIN = 2
SUGGEST_MAX = 60
# Harakat, Quranic marks, superscript alef, and tatweel.
TASHKEEL = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
SEARCH_TRANSLATION = str.maketrans(
	{
		"أ": "ا",  # alef with hamza above -> alef
		"إ": "ا",  # alef with hamza below -> alef
		"آ": "ا",  # alef with madda -> alef
		"ٱ": "ا",  # alef wasla -> alef
		"ى": "ي",  # alef maqsura -> ya
		"ة": "ه",  # ta marbuta -> ha
		**{chr(0x0660 + digit): str(digit) for digit in range(10)},
		**{chr(0x06F0 + digit): str(digit) for digit in range(10)},
	}
)
PET_TYPES = ("Dog", "Cat", "Bird", "Fish", "Small Animal", "Other")
LIFE_STAGES = ("All", "Puppy/Kitten", "Adult", "Senior")
SIZES = ("All", "Small", "Medium", "Large")
SORTS = ("newest", "price_asc", "price_desc", "name")


def guest_limit(limit, seconds=60):
	"""Frappe's rate limiter, per request IP.

	Every HTTP request has `request_ip`. Code that runs without one (tests,
	console, background jobs) has no client to limit, and Frappe's limiter
	would refuse it, so the call runs without a limit.
	"""

	def decorator(fn):
		limited = rate_limit(limit=limit, seconds=seconds)(fn)

		@wraps(fn)
		def wrapper(*args, **kwargs):
			if getattr(frappe.local, "request_ip", None):
				return limited(*args, **kwargs)
			return fn(*args, **kwargs)

		return wrapper

	return decorator


def list_products(limit=24):
	"""Sellable Items, newest first. The spike page reads this list."""
	limit = max(1, min(int(limit or PAGE_SIZE), PAGE_SIZE))
	rows = []
	for item in find_products(sort="newest", page=1)["items"][:limit]:
		rows.append(
			{
				"name": item["item_code"],
				"item_name": item["item_name"],
				"item_group": item["item_group"],
				"description": item["description"],
				"image": item["image"],
			}
		)
	return rows


@frappe.whitelist(allow_guest=True)
@guest_limit(GUEST_RATE)
def search_products(**kwargs):
	"""Guest catalog API. Page renders call `find_products` and are not rate limited."""
	return find_products(**kwargs)


def find_products(
	search=None,
	item_group=None,
	pet_type=None,
	life_stage=None,
	size=None,
	brand=None,
	price_min=None,
	price_max=None,
	sort="newest",
	page=1,
	**client_payload,
):
	"""List sellable Items. A browser price is not a filter and is ignored."""
	client_payload.pop("rate", None)
	client_payload.pop("price", None)
	filters = _listed_filters()
	if item_group:
		filters["item_group"] = item_group
	if pet_type:
		filters["pet_type"] = pet_type
	if life_stage:
		filters["life_stage"] = life_stage
	if size:
		filters["size"] = size
	if brand:
		filters["brand"] = brand
	or_filters = None
	term = _search_term(search)
	if term:
		or_filters = [["item_name", "like", f"%{term}%"], ["description", "like", f"%{term}%"]]
	sort_key = sort if sort in SORTS else "newest"
	minimum = _bound(price_min)
	maximum = _bound(price_max)
	# Price bounds and price sorts need every rate. Name, newest, and text
	# search can be limited in the database.
	if not term and minimum is None and maximum is None and sort_key in ("newest", "name"):
		return _apply_card_state(_page_from_database(filters, sort_key, page))
	rows = frappe.get_all(
		"Item",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"item_name",
			"item_group",
			"description",
			"image",
			"modified",
			"stock_uom",
			"pet_type",
			"life_stage",
			"size",
		],
		limit_page_length=0,
	)
	rates = _rates_for(rows)
	items = []
	for row in rows:
		rate = rates.get(row.name)
		if minimum is not None and (rate is None or rate < minimum):
			continue
		if maximum is not None and (rate is None or rate > maximum):
			continue
		items.append(_product_row(row, rate))
	_sort_products(items, sort_key)
	page_number = max(cint(page) or 1, 1)
	start = (page_number - 1) * PAGE_SIZE
	return _apply_card_state(
		{
			"items": items[start : start + PAGE_SIZE],
			"page": page_number,
			"page_size": PAGE_SIZE,
			"total": len(items),
		}
	)


def _page_from_database(filters, sort_key, page):
	"""Page a catalog listing in MariaDB, then price only that page."""
	page_number = max(cint(page) or 1, 1)
	start = (page_number - 1) * PAGE_SIZE
	order = "modified desc, name desc" if sort_key == "newest" else "item_name asc, name asc"
	rows = frappe.get_all(
		"Item",
		filters=filters,
		fields=_product_fields(),
		order_by=order,
		limit_start=start,
		limit_page_length=PAGE_SIZE,
	)
	rates = _rates_for(rows)
	return {
		"items": [_product_row(row, rates.get(row.name)) for row in rows],
		"page": page_number,
		"page_size": PAGE_SIZE,
		"total": frappe.db.count("Item", filters),
	}


def get_product(item_route):
	code = unquote((item_route or "").strip())
	if not code:
		return None
	row = frappe.db.get_value("Item", code, _product_fields(), as_dict=True)
	if not row or not _is_listed(row):
		return None
	product = _product_row(row, _rates_for([row]).get(row.name))
	_apply_card_state({"items": [product]})
	return product


@frappe.whitelist(allow_guest=True)
@guest_limit(GUEST_RATE)
def get_cart_details(session_key=None, **client_payload):
	"""Read the cart and price it from the Price List. Client prices are ignored."""
	return cart_details(session_key)


def cart_details(session_key=None):
	cart = get_cart(session_key)
	rows = []
	for line in cart:
		item = frappe.db.get_value("Item", line["item_code"], ["name", "item_name", "stock_uom", "image"], as_dict=True)
		if not item:
			continue
		rate = _rates_for([item], {item.name: line["qty"]}).get(item.name)
		amount = flt(rate) * flt(line["qty"]) if rate is not None else None
		rows.append(
			{
				"item_code": line["item_code"],
				"item_name": item.item_name,
				"qty": line["qty"],
				"rate": rate,
				"amount": amount,
				"image": item.image,
			}
		)
	total = sum(row["amount"] for row in rows if row["amount"] is not None)
	return {"lines": rows, "total": total}


def get_cart(session_key=None):
	return _read("cart", session_key)


def get_wishlist(session_key=None):
	return _read("wish", session_key)


@frappe.whitelist(allow_guest=True)
@guest_limit(GUEST_RATE)
def add_to_cart(item_code, qty=1, session_key=None, **client_payload):
	"""Add or increase a line. Client price fields are ignored."""
	client_payload.pop("rate", None)
	client_payload.pop("price", None)
	item_code = _valid_item(item_code)
	qty = _valid_qty(item_code, qty)
	key = _session_key(session_key)
	cart = _read_key(key, "cart")
	for line in cart:
		if line["item_code"] == item_code:
			line["qty"] = _valid_qty(item_code, flt(line["qty"]) + qty)
			_write_key(key, "cart", cart)
			return cart
	cart.append({"item_code": item_code, "qty": qty})
	_write_key(key, "cart", cart)
	return cart


@frappe.whitelist(allow_guest=True)
@guest_limit(GUEST_RATE)
def update_cart_qty(item_code, qty, session_key=None, **client_payload):
	client_payload.pop("rate", None)
	client_payload.pop("price", None)
	item_code = _valid_item(item_code)
	key = _session_key(session_key)
	cart = _read_key(key, "cart")
	if flt(qty) <= 0:
		cart = [line for line in cart if line["item_code"] != item_code]
	else:
		qty = _valid_qty(item_code, qty)
		found = False
		for line in cart:
			if line["item_code"] == item_code:
				line["qty"] = qty
				found = True
		if not found:
			frappe.throw(_("This product is not in the cart"), frappe.ValidationError)
	_write_key(key, "cart", cart)
	return cart


@frappe.whitelist(allow_guest=True)
@guest_limit(GUEST_RATE)
def remove_from_cart(item_code, session_key=None):
	key = _session_key(session_key)
	item_code = (item_code or "").strip()
	cart = [line for line in _read_key(key, "cart") if line["item_code"] != item_code]
	_write_key(key, "cart", cart)
	return cart


@frappe.whitelist(allow_guest=True)
@guest_limit(GUEST_RATE)
def add_to_wishlist(item_code, session_key=None):
	item_code = _valid_item(item_code)
	key = _session_key(session_key)
	wishlist = _read_key(key, "wish")
	if item_code not in wishlist:
		wishlist.append(item_code)
		_write_key(key, "wish", wishlist)
	return wishlist


@frappe.whitelist(allow_guest=True, methods=["POST"])
@guest_limit(GUEST_RATE)
def remove_from_wishlist(item_code: str):
	key = _session_key()
	item_code = (item_code or "").strip()
	wishlist = [code for code in _read_key(key, "wish") if code != item_code]
	_write_key(key, "wish", wishlist)
	return wishlist


@frappe.whitelist(allow_guest=True, methods=["GET"])
@guest_limit(GUEST_RATE)
def get_cart_summary():
	"""Header cart badge. Read-only, priced on the server, never creates a guest id."""
	key = guest_key(create=False)
	if not key:
		return {"count": 0, "subtotal": 0}
	details = cart_details(session_key=key)
	count = sum(flt(line["qty"]) for line in details["lines"])
	return {"count": cint(count) if count == int(count) else count, "subtotal": flt(details["total"], 2)}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@guest_limit(GUEST_RATE)
def get_wishlist_summary():
	"""Header wishlist badge. The item codes let the cards show a pressed heart."""
	key = guest_key(create=False)
	codes = _read_key(key, "wish") if key else []
	return {"count": len(codes), "items": codes}


def normalize_search(text):
	"""Fold Arabic spelling variants so a query matches however it was typed."""
	value = TASHKEEL.sub("", str(text or ""))
	value = value.translate(SEARCH_TRANSLATION)
	return " ".join(value.split()).lower()


@frappe.whitelist(allow_guest=True, methods=["GET"])
@guest_limit(SUGGEST_RATE)
def search_suggest(query: str | None = None):
	"""Header autosuggest: listed products first, then Item Groups, at most 8."""
	raw = " ".join(str(query or "").split())
	if len(raw) < SUGGEST_MIN or len(raw) > SUGGEST_MAX:
		return []
	needle = normalize_search(frappe.utils.strip_html(raw))
	if len(needle) < SUGGEST_MIN:
		return []
	index = _suggest_index()
	results = []
	for row in _ranked(index["products"], needle):
		results.append(
			{
				"type": "product",
				"label": row["label"],
				"href": "/product/" + quote(row["name"], safe=""),
				"image": row.get("image") or "",
			}
		)
		if len(results) >= SUGGEST_LIMIT:
			return results
	for row in _ranked(index["groups"], needle):
		results.append({"type": "category", "label": row["label"], "href": "/shop?item_group=" + quote(row["name"])})
		if len(results) >= SUGGEST_LIMIT:
			break
	return results


def _ranked(rows, needle):
	"""Matches that start with the query come before matches inside the name."""
	starts = [row for row in rows if row["key"].startswith(needle)]
	inside = [row for row in rows if needle in row["key"] and not row["key"].startswith(needle)]
	return starts + inside


def _suggest_index():
	"""Normalized names of listed Items and their groups.

	The cache key includes the listed-item count and the newest `modified`, so an
	edit, unpublish, or delete on any listed Item builds a fresh index.
	"""
	filters = _listed_filters()
	stamp = frappe.get_all(
		"Item",
		filters=filters,
		fields=["count(name) as total", "max(modified) as latest"],
	)[0]
	key = f"market_place:suggest:{stamp.total}:{stamp.latest}"
	cached = frappe.cache().get_value(key, expires=True)
	if cached:
		return cached
	rows = frappe.get_all(
		"Item",
		filters=filters,
		fields=["name", "item_name", "item_group", "image", "description"],
		order_by="item_name asc",
		limit_page_length=0,
	)
	# The key also holds the start of the description, so an Arabic-named Item
	# is still found by its English name (the import keeps that in the description).
	products = [
		{
			"name": row.name,
			"label": row.item_name or row.name,
			"image": row.image,
			"key": normalize_search(f"{row.item_name or row.name} {frappe.utils.strip_html(row.description or '')[:160]}"),
		}
		for row in rows
	]
	groups = [{"name": group, "label": group, "key": normalize_search(group)} for group in sorted({row.item_group for row in rows if row.item_group})]
	index = {"products": products, "groups": groups}
	frappe.cache().set_value(key, index, expires_in_sec=5 * 60)
	return index


def clear_cart(session_key=None):
	key = _session_key(session_key)
	_write_key(key, "cart", [])
	return []


def _valid_item(item_code):
	item_code = (item_code or "").strip()
	item = frappe.db.get_value(
		"Item",
		item_code,
		["name", "disabled", "is_sales_item", "stock_uom"],
		as_dict=True,
	)
	if not item or item.disabled or not item.is_sales_item:
		frappe.throw(_("This product is not available"), frappe.ValidationError)
	return item.name


def _valid_qty(item_code, qty):
	qty = flt(qty)
	if qty <= 0 or qty > 999:
		frappe.throw(_("Enter a quantity between 1 and 999"), frappe.ValidationError)
	stock_uom = frappe.db.get_value("Item", item_code, "stock_uom")
	if frappe.db.get_value("UOM", stock_uom, "must_be_whole_number") and qty != int(qty):
		frappe.throw(_("Enter a whole number"), frappe.ValidationError)
	return qty


def guest_key(create=True):
	"""Stable cart identity for this browser.

	Frappe gives every guest the shared sid "Guest", so a guest gets its own
	random httponly cookie instead. A logged-in user keeps the Frappe sid.
	Returns None when there is no identity and `create` is off.
	"""
	sid = str(getattr(frappe.session, "sid", None) or "")
	if sid != "Guest" and SESSION_KEY_PATTERN.match(sid):
		return sid
	cached = getattr(frappe.local, "mp_guest_key", None)
	if cached:
		return cached
	request = getattr(frappe.local, "request", None)
	if request is None:
		return None
	value = str(request.cookies.get(GUEST_COOKIE) or "")
	if not SESSION_KEY_PATTERN.match(value):
		if not create:
			return None
		value = frappe.generate_hash(length=32)
		manager = getattr(frappe.local, "cookie_manager", None)
		if manager is None:
			return None
		manager.set_cookie(GUEST_COOKIE, value, max_age=CART_TTL_SECONDS, httponly=True, samesite="Lax")
	frappe.local.mp_guest_key = value
	return value


def _session_key(session_key=None, create=True):
	key = str(session_key or guest_key(create=create) or "")
	if key == "Guest" or not SESSION_KEY_PATTERN.match(key):
		frappe.throw(_("Your session has expired"), frappe.ValidationError)
	return key


def _read(kind, session_key):
	"""Reading never creates a guest id. A browser without one has an empty cart."""
	key = session_key or guest_key(create=False)
	if not key:
		return []
	return _read_key(_session_key(key), kind)


def _cache_key(kind, session_key):
	return f"market_place:{kind}:{session_key}"


def _read_key(session_key, kind):
	value = frappe.cache().get_value(_cache_key(kind, session_key), expires=True)
	return list(value or [])


def _write_key(session_key, kind, value):
	frappe.cache().set_value(
		_cache_key(kind, session_key),
		value,
		expires_in_sec=CART_TTL_SECONDS,
	)


def catalog_from_request():
	request = getattr(frappe.local, "request", None)
	args = request.args if request is not None else {}
	filters = {
		"q": args.get("q") or "",
		"item_group": args.get("item_group") or "",
		"pet_type": args.get("pet_type") or "",
		"life_stage": args.get("life_stage") or "",
		"size": args.get("size") or "",
		"price_min": args.get("price_min") or "",
		"price_max": args.get("price_max") or "",
		"brand": args.get("brand") or "",
		"sort": args.get("sort") if args.get("sort") in SORTS else "newest",
	}
	result = find_products(
		search=filters["q"],
		item_group=filters["item_group"],
		pet_type=filters["pet_type"],
		life_stage=filters["life_stage"],
		size=filters["size"],
		price_min=filters["price_min"],
		price_max=filters["price_max"],
		brand=filters["brand"],
		sort=filters["sort"],
		page=args.get("page") or 1,
	)
	result["filters"] = filters
	result["query"] = _query(filters)
	# One removable chip per active filter. Sort is a view choice, not a filter.
	result["active"] = [
		{"key": key, "value": value, "href": "?" + _query({k: v for k, v in filters.items() if k != key})}
		for key, value in filters.items()
		if value and key != "sort"
	]
	result["clear_href"] = "?" + _query({"sort": filters["sort"]}) if filters["sort"] != "newest" else "?"
	result["pages"] = max(1, -(-cint(result.get("total")) // PAGE_SIZE))
	result["item_groups"] = _item_groups()
	result["brands"] = _brands()
	result["pet_types"] = list(PET_TYPES)
	result["life_stages"] = list(LIFE_STAGES)
	result["sizes"] = list(SIZES)
	return result


def selling_price_list():
	name = frappe.db.get_single_value("Shop Settings", "selling_price_list")
	if name:
		return name
	if frappe.db.exists("Price List", "Standard Selling"):
		return "Standard Selling"
	return None


def _listed_filters():
	filters = {"disabled": 0, "is_sales_item": 1}
	if frappe.get_meta("Item").has_field("show_on_website"):
		filters["show_on_website"] = 1
	return filters


def _is_listed(item):
	if not item or item.disabled or not item.is_sales_item:
		return False
	if frappe.get_meta("Item").has_field("show_on_website") and not item.show_on_website:
		return False
	return True


def _product_fields():
	return [
		"name",
		"item_name",
		"item_group",
		"description",
		"image",
		"modified",
		"stock_uom",
		"disabled",
		"is_sales_item",
		"show_on_website",
		"pet_type",
		"life_stage",
		"size",
	]


def _product_row(row, rate):
	return {
		"item_code": row.name,
		"item_name": row.item_name,
		"item_group": row.item_group,
		"description": clean_rich_text(row.description) or "",
		"image": row.image,
		"modified": row.get("modified"),
		"route": "/product/" + quote(row.name, safe=""),
		"rate": rate,
		"pet_type": row.get("pet_type"),
		"life_stage": row.get("life_stage"),
		"size": row.get("size"),
	}


def _search_term(value):
	text = (value or "").strip()
	if not text:
		return ""
	return text.replace("\\", "").replace("%", "").replace("_", "")


def _bound(value):
	if value is None or value == "":
		return None
	return flt(value)


def _sort_products(items, sort):
	if sort == "name":
		items.sort(key=lambda row: (row.get("item_name") or "").lower())
	elif sort == "price_asc":
		items.sort(key=lambda row: (row["rate"] is None, row["rate"] or 0, (row.get("item_name") or "").lower()))
	elif sort == "price_desc":
		items.sort(key=lambda row: (row["rate"] is None, -(row["rate"] or 0), (row.get("item_name") or "").lower()))
	else:
		items.sort(key=lambda row: (row.get("modified"), row.get("item_code") or ""), reverse=True)


def _rates_for(items, qty_by_code=None):
	price_list = selling_price_list()
	if not price_list or not items:
		return {}
	codes = [item.name if isinstance(item, dict) else item for item in items]
	rows = frappe.get_all(
		"Item Price",
		filters={"price_list": price_list, "item_code": ["in", codes], "selling": 1},
		fields=["item_code", "price_list_rate", "uom", "valid_from", "valid_upto", "customer", "supplier"],
		limit_page_length=0,
	)
	grouped = {}
	current = getdate(today())
	for row in rows:
		if row.customer or row.supplier:
			continue
		start = getdate(row.valid_from) if row.valid_from else getdate("2000-01-01")
		end = getdate(row.valid_upto) if row.valid_upto else getdate("2500-12-31")
		if start > current or end < current:
			continue
		grouped.setdefault(row.item_code, []).append(row)
	rates = {}
	quantities = qty_by_code or {}
	for item in items:
		code = item.name if isinstance(item, dict) else item
		rates[code] = _choose_rate(grouped.get(code) or [], item.get("stock_uom") if isinstance(item, dict) else None, quantities.get(code, 1))
	return rates


def _choose_rate(rows, stock_uom, qty):
	del qty
	ranked = []
	for row in rows:
		if row.uom and stock_uom and row.uom != stock_uom:
			continue
		ranked.append((getdate(row.valid_from) if row.valid_from else getdate("2000-01-01"), flt(row.price_list_rate)))
	if not ranked:
		return None
	ranked.sort(key=lambda item: item[0], reverse=True)
	return ranked[0][1]


def _apply_card_state(payload):
	"""Mark stock and the 14-day new badge from the Item, never from the browser."""
	items = payload.get("items") or []
	if not items:
		return payload
	from frappe.utils import add_days

	codes = [item["item_code"] for item in items]
	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", codes]},
		fields=["name", "is_stock_item", "creation"],
		limit_page_length=0,
	)
	by_code = {row.name: row for row in rows}
	stock_codes = [row.name for row in rows if row.is_stock_item]
	available = _available_by_code(stock_codes)
	cutoff = getdate(add_days(today(), -NEW_ITEM_DAYS))
	for item in items:
		row = by_code.get(item["item_code"])
		if row and row.is_stock_item:
			item["in_stock"] = available.get(item["item_code"], 0) > 0
		else:
			item["in_stock"] = True
		created = getdate(row.creation) if row and row.creation else None
		item["is_new"] = bool(created and created >= cutoff)
	return payload


def _available_by_code(codes):
	totals = {code: 0 for code in codes}
	if not codes:
		return totals
	for row in frappe.get_all(
		"Bin",
		filters={"item_code": ["in", codes]},
		fields=["item_code", "actual_qty", "reserved_qty"],
		limit_page_length=0,
	):
		totals[row.item_code] = totals.get(row.item_code, 0) + flt(row.actual_qty) - flt(row.reserved_qty)
	return totals


def _item_groups():
	rows = frappe.get_all("Item", filters=_listed_filters(), fields=["item_group"], distinct=True, limit_page_length=0)
	return sorted({row.item_group for row in rows if row.item_group})


def _brands():
	rows = frappe.get_all(
		"Item",
		filters={**_listed_filters(), "brand": ["!=", ""]},
		fields=["brand"],
		distinct=True,
		limit_page_length=0,
	)
	return sorted({row.brand for row in rows if row.brand})


def _query(filters):
	parts = []
	for key, value in filters.items():
		if value not in (None, ""):
			parts.append(f"{key}={quote(str(value))}")
	return "&".join(parts)
