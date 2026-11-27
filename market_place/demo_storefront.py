# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

"""Build a complete demo marketplace storefront on this site, then publish it.

The layout follows the marketplace patterns in CR-01 (header with departments
and mega menu, hero carousel, category circles, product rows, deal tabs,
brands, long footer). Names, text, colours, and images are original.

    bench --site 123pets.localhost execute market_place.demo_storefront.backup --kwargs "{'path': '/tmp/before.json'}"
    bench --site 123pets.localhost execute market_place.demo_storefront.build

`build` can run again. It keeps existing Items and replaces only the home
sections, the header, and the footer content.
"""

import io
import json

import frappe
from frappe.utils import flt
from PIL import Image, ImageDraw, ImageFont

from market_place.demo import _import_row
from market_place.images import store_builder_image
from market_place.install import _image_row, _insert_section, _link_row, _select_row, _text_row
from market_place.storefront import selling_price_list

# department: (arabic, english, colour, [(leaf_ar, leaf_en), ...])
DEPARTMENTS = (
	("مستلزمات الكلاب", "Dogs", "#F6D5B8", (("طعام الكلاب", "Dog food"), ("ألعاب الكلاب", "Dog toys"), ("أطواق ومقاود", "Collars and leashes"))),
	("مستلزمات القطط", "Cats", "#D7E8F5", (("طعام القطط", "Cat food"), ("رمل القطط", "Cat litter"), ("ألعاب القطط", "Cat toys"))),
	("الطيور", "Birds", "#E3F1D4", (("طعام الطيور", "Bird food"), ("أقفاص الطيور", "Bird cages"))),
	("الأسماك", "Fish", "#D4F0EE", (("طعام الأسماك", "Fish food"), ("أحواض وفلاتر", "Tanks and filters"))),
	("الحيوانات الصغيرة", "Small pets", "#EFE0F3", (("طعام الحيوانات الصغيرة", "Small pet food"), ("فرشات وأقفاص", "Bedding and cages"))),
)
BRANDS = ("Paw Pantry", "Nile Nest", "Soft Paw", "Delta Pets", "Sahara Tails")

# (code, name, leaf group, brand, rate, pet_type, life_stage, size)
PRODUCTS = (
	("DMO-DOG-01", "طعام جاف للكلاب البالغة بالدجاج 3 كجم", "طعام الكلاب", "Paw Pantry", 640, "Dog", "Adult", "All"),
	("DMO-DOG-02", "طعام جاف للجراء باللحم والأرز 2 كجم", "طعام الكلاب", "Paw Pantry", 520, "Dog", "Puppy/Kitten", "All"),
	("DMO-DOG-03", "طعام رطب للكلاب الكبيرة 400 جم", "طعام الكلاب", "Delta Pets", 85, "Dog", "Adult", "Large"),
	("DMO-DOG-04", "مكافآت تدريب للكلاب بنكهة الجبن", "طعام الكلاب", "Sahara Tails", 120, "Dog", "All", "All"),
	("DMO-DOG-05", "كرة مطاطية متينة للكلاب", "ألعاب الكلاب", "Soft Paw", 95, "Dog", "All", "Medium"),
	("DMO-DOG-06", "حبل شد قطني للكلاب", "ألعاب الكلاب", "Soft Paw", 75, "Dog", "All", "All"),
	("DMO-DOG-07", "طوق جلدي قابل للتعديل", "أطواق ومقاود", "Nile Nest", 180, "Dog", "All", "Medium"),
	("DMO-DOG-08", "مقود عاكس للمشي الليلي 1.5 متر", "أطواق ومقاود", "Nile Nest", 210, "Dog", "All", "All"),
	("DMO-CAT-01", "طعام جاف للقطط البالغة بالسلمون 2 كجم", "طعام القطط", "Paw Pantry", 480, "Cat", "Adult", "All"),
	("DMO-CAT-02", "طعام جاف للقطط الصغيرة 1 كجم", "طعام القطط", "Delta Pets", 290, "Cat", "Puppy/Kitten", "All"),
	("DMO-CAT-03", "أكياس طعام رطب للقطط بالتونة 12 قطعة", "طعام القطط", "Sahara Tails", 330, "Cat", "Adult", "All"),
	("DMO-CAT-04", "رمل متكتل للقطط بدون رائحة 10 لتر", "رمل القطط", "Nile Nest", 260, "Cat", "All", "All"),
	("DMO-CAT-05", "رمل سيليكا للقطط 5 لتر", "رمل القطط", "Delta Pets", 310, "Cat", "All", "All"),
	("DMO-CAT-06", "عصا ريش تفاعلية للقطط", "ألعاب القطط", "Soft Paw", 65, "Cat", "All", "All"),
	("DMO-CAT-07", "عمود خدش للقطط مع منصة", "ألعاب القطط", "Soft Paw", 450, "Cat", "All", "All"),
	("DMO-BRD-01", "خليط بذور للطيور الصغيرة 1 كجم", "طعام الطيور", "Sahara Tails", 95, "Bird", "All", "Small"),
	("DMO-BRD-02", "طعام للببغاء بالفواكه 750 جم", "طعام الطيور", "Paw Pantry", 160, "Bird", "All", "Medium"),
	("DMO-BRD-03", "قفص طيور معدني مع أوعية", "أقفاص الطيور", "Nile Nest", 890, "Bird", "All", "Medium"),
	("DMO-BRD-04", "أرجوحة خشبية للطيور", "أقفاص الطيور", "Soft Paw", 70, "Bird", "All", "Small"),
	("DMO-FSH-01", "رقائق طعام للأسماك الاستوائية 100 جم", "طعام الأسماك", "Delta Pets", 85, "Fish", "All", "All"),
	("DMO-FSH-02", "حبيبات طعام لأسماك الزينة 250 جم", "طعام الأسماك", "Paw Pantry", 110, "Fish", "All", "All"),
	("DMO-FSH-03", "حوض زجاجي 40 لتر مع غطاء", "أحواض وفلاتر", "Nile Nest", 1350, "Fish", "All", "Medium"),
	("DMO-FSH-04", "فلتر داخلي هادئ حتى 100 لتر", "أحواض وفلاتر", "Delta Pets", 420, "Fish", "All", "All"),
	("DMO-SML-01", "طعام للأرانب بالبرسيم 1 كجم", "طعام الحيوانات الصغيرة", "Sahara Tails", 140, "Small Animal", "All", "Small"),
	("DMO-SML-02", "خليط طعام للهامستر 500 جم", "طعام الحيوانات الصغيرة", "Paw Pantry", 90, "Small Animal", "All", "Small"),
	("DMO-SML-03", "نشارة خشب طبيعية 20 لتر", "فرشات وأقفاص", "Nile Nest", 150, "Small Animal", "All", "All"),
	("DMO-SML-04", "قفص للهامستر بطابقين", "فرشات وأقفاص", "Soft Paw", 720, "Small Animal", "All", "Small"),
)


def backup(path):
	"""Save the current home sections, header, and footer content as JSON."""
	data = {"home": [], "globals": {}}
	for name in frappe.get_all("Component Instance", filters={"page": "home", "is_global": 0}, order_by="sort_order asc", pluck="name"):
		doc = frappe.get_doc("Component Instance", name)
		data["home"].append({"component_type": doc.component_type, "sort_order": doc.sort_order, "hidden": doc.hidden, "contents": _rows(doc)})
	for kind in ("header", "footer"):
		doc = frappe.get_doc("Component Instance", {"component_type": kind, "is_global": 1})
		data["globals"][kind] = _rows(doc)
	with open(path, "w", encoding="utf-8") as handle:
		json.dump(data, handle, ensure_ascii=False, indent=1, default=str)
	return path


def build():
	frappe.set_user("Administrator")
	leaves = _catalog()
	_artwork(leaves)
	_shop_settings()
	_home(leaves)
	_header()
	_footer()
	frappe.db.commit()
	from market_place.publish import publish

	publication = publish()
	frappe.db.commit()
	return {"version": publication.version, "items": len(PRODUCTS), "groups": len(leaves)}


# catalog


def _catalog():
	parent = "All Item Groups"
	leaves = []
	colours = {}
	for arabic, _english, colour, children in DEPARTMENTS:
		_group(arabic, parent, is_group=1)
		for leaf, _leaf_en in children:
			_group(leaf, arabic, is_group=0)
			leaves.append(leaf)
			colours[leaf] = colour
	for brand in BRANDS:
		if not frappe.db.exists("Brand", brand):
			frappe.get_doc({"doctype": "Brand", "brand": brand}).insert(ignore_permissions=True)
	price_list = selling_price_list()
	company = frappe.db.get_single_value("Shop Settings", "company")
	warehouse = frappe.db.get_single_value("Shop Settings", "default_warehouse")
	for index, (code, name, leaf, brand, rate, pet, stage, size) in enumerate(PRODUCTS):
		fresh = not frappe.db.exists("Item", code)
		_import_row(
			{
				"item_code": code,
				"item_name": name,
				"item_group": leaf,
				"standard_rate": rate,
				"pet_type": pet,
				"life_stage": stage,
				"size": size,
				"opening_qty": 25 if fresh else 0,
			},
			price_list,
			company,
			warehouse,
		)
		updates = {"brand": brand}
		if not frappe.db.get_value("Item", code, "image"):
			updates["image"] = _product_image(code, colours[leaf], index)
		frappe.db.set_value("Item", code, updates)
	return leaves


def _group(name, parent, is_group):
	if frappe.db.exists("Item Group", name):
		return
	frappe.get_doc(
		{"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent, "is_group": is_group}
	).insert(ignore_permissions=True)


def _product_image(code, colour, index):
	"""An original placeholder: a pastel tile, a simple product shape, and a paw."""
	size = 800
	image = Image.new("RGB", (size, size), colour)
	draw = ImageDraw.Draw(image)
	shade = tuple(max(0, int(colour[i : i + 2], 16) - 60) for i in (1, 3, 5))
	shape = index % 3
	if shape == 0:  # bag
		draw.rounded_rectangle((230, 170, 570, 650), radius=48, fill="white", outline=shade, width=10)
		draw.rectangle((230, 250, 570, 290), fill=shade)
	elif shape == 1:  # ball
		draw.ellipse((210, 210, 590, 590), fill="white", outline=shade, width=10)
		draw.arc((210, 300, 590, 500), 200, 340, fill=shade, width=10)
	else:  # box
		draw.rounded_rectangle((200, 260, 600, 620), radius=24, fill="white", outline=shade, width=10)
		draw.polygon(((200, 260), (400, 170), (600, 260)), fill="white", outline=shade)
	cx, cy = 400, 430
	draw.ellipse((cx - 70, cy - 30, cx + 70, cy + 80), fill=shade)
	for dx, dy in ((-85, -75), (-30, -115), (30, -115), (85, -75)):
		draw.ellipse((cx + dx - 26, cy + dy - 30, cx + dx + 26, cy + dy + 30), fill=shade)
	buffer = io.BytesIO()
	image.save(buffer, format="PNG")
	return store_builder_image(f"{code.lower()}.png", buffer.getvalue())["image_value"]


def _shop_settings():
	settings = frappe.get_doc("Shop Settings")
	if not settings.default_customer_group and frappe.db.exists("Customer Group", "Individual"):
		settings.default_customer_group = "Individual"
	if not settings.default_territory and frappe.db.exists("Territory", "Egypt"):
		settings.default_territory = "Egypt"
	settings.save(ignore_permissions=True)


# page content


def _home(leaves):
	for name in frappe.get_all("Component Instance", filters={"page": "home", "is_global": 0}, pluck="name"):
		frappe.delete_doc("Component Instance", name, ignore_permissions=True, force=1)
	_insert_section("home", "hero", 1, _hero())
	_insert_section("home", "features_row", 2, _badges())
	_insert_section("home", "category_strip", 3, _categories(leaves))
	_insert_section("home", "product_carousel", 4, _carousel("وصل حديثاً", "New arrivals", [_select_row("source", "newest")]))
	_insert_section("home", "promo_banner_grid", 5, _banners())
	_insert_section("home", "product_tabs", 6, _tabs())
	_insert_section(
		"home",
		"product_carousel",
		7,
		_carousel("كل ما تحتاجه قطتك", "Everything for your cat", [_select_row("source", "by_pet_type"), _select_row("pet_type", "Cat")]),
	)
	_insert_section("home", "brand_strip", 8, _brands())


def _hero():
	rows = [
		_text_row("title", "ar", "عروض متجر الحيوانات"),
		_text_row("title", "en", "Pet shop offers"),
		_select_row("autoplay", "on"),
		_select_row("interval_seconds", "6"),
		_select_row("show_dots", "yes"),
		_select_row("show_arrows", "yes"),
	]
	slides = (
		("hero-1.webp", "كل ما يحتاجه حيوانك في مكان واحد", "Everything your pet needs, in one place", "تسوق الآن", "Shop now", "/shop"),
		("hero-2.webp", "وصل حديثاً لأصدقائنا القطط", "New in for our cat friends", "اكتشف", "Discover", "/shop?pet_type=Cat"),
		("hero-3.webp", "طعام صحي لكل مراحل العمر", "Healthy food for every life stage", "اختر الآن", "Choose now", "/shop?item_group=" + "طعام الكلاب"),
	)
	for index, (image, arabic, english, button_ar, button_en, link) in enumerate(slides, start=1):
		key = f"slide-{index}"
		url, mobile = ART["hero"][index - 1]
		rows += [
			_image_row("slides.image_desktop", "ar", url, arabic, key),
			_image_row("slides.image_desktop", "en", url, english, key),
			_image_row("slides.image_mobile", "ar", mobile, arabic, key),
			_image_row("slides.image_mobile", "en", mobile, english, key),
			_text_row("slides.headline", "ar", arabic[:60], key),
			_text_row("slides.headline", "en", english[:60], key),
			_text_row("slides.button_label", "ar", button_ar, key),
			_text_row("slides.button_label", "en", button_en, key),
			*_links("slides.link", link, key),
		]
	return rows


def _badges():
	rows = [_text_row("title", "ar", "لماذا تتسوق معنا"), _text_row("title", "en", "Why shop with us")]
	badges = (
		("delivery", "توصيل لكل المحافظات", "Delivery to every governorate", "اختر محافظتك عند الطلب", "Pick your governorate at checkout"),
		("cash", "الدفع عند الاستلام", "Cash on delivery", "ادفع عند وصول طلبك", "Pay when your order arrives"),
		("returns", "إرجاع سهل", "Easy returns", "راجع سياسة الإرجاع", "See the returns policy"),
		("support", "دعم عبر واتساب", "WhatsApp support", "نرد على أسئلتك", "We answer your questions"),
	)
	for index, (icon, title_ar, title_en, text_ar, text_en) in enumerate(badges, start=1):
		key = f"badge-{index}"
		rows += [
			_select_row("badges.icon", icon, key),
			_text_row("badges.title", "ar", title_ar, key),
			_text_row("badges.title", "en", title_en, key),
			_text_row("badges.text", "ar", text_ar, key),
			_text_row("badges.text", "en", text_en, key),
		]
	return rows


def _categories(leaves):
	rows = [_text_row("title", "ar", "تسوق حسب القسم"), _text_row("title", "en", "Shop by category"), _select_row("shape", "circle")]
	for index, leaf in enumerate(leaves, start=1):
		rows.append(_select_row("categories.item_group", leaf, f"cat-{index}"))
	return rows


def _carousel(arabic, english, extra):
	return [_text_row("title", "ar", arabic), _text_row("title", "en", english), _select_row("limit", "12"), *extra]


def _banners():
	rows = [_select_row("layout", "two_equal")]
	banners = (
		("banner-1.webp", "عروض العناية بالحيوانات", "Pet care offers", "/shop?pet_type=Dog"),
		("banner-2.webp", "طعام القطط بأسعار مميزة", "Cat food deals", "/shop?item_group=" + "طعام القطط"),
	)
	for index, (image, arabic, english, link) in enumerate(banners, start=1):
		key = f"banner-{index}"
		url = ART["banner"][index - 1]
		rows += [
			_image_row("banners.image", "ar", url, arabic, key),
			_image_row("banners.image", "en", url, english, key),
			*_links("banners.link", link, key),
		]
	return rows


def _tabs():
	rows = [_text_row("title", "ar", "أفضل العروض لك"), _text_row("title", "en", "Best deals for you"), _select_row("limit", "10")]
	tabs = (
		("طعام الكلاب", "طعام الكلاب", "Dog food"),
		("طعام القطط", "طعام القطط", "Cat food"),
		("ألعاب القطط", "ألعاب", "Toys"),
		("أحواض وفلاتر", "الأسماك", "Fish"),
	)
	for index, (group, arabic, english) in enumerate(tabs, start=1):
		key = f"tab-{index}"
		rows += [
			_text_row("tabs.tab_label", "ar", arabic, key),
			_text_row("tabs.tab_label", "en", english, key),
			_select_row("tabs.item_group", group, key),
		]
	return rows


def _brands():
	rows = [_text_row("title", "ar", "علامات تجارية مميزة"), _text_row("title", "en", "Featured brands")]
	for index, brand in enumerate(BRANDS, start=1):
		rows.append(_select_row("brands.brand", brand, f"brand-{index}"))
	return rows


def _header():
	theme = frappe.get_doc("Site Theme")
	rows = [
		_text_row("title", "ar", theme.shop_name_ar or "متجر الحيوانات"),
		_text_row("title", "en", theme.shop_name_en or "Pet Shop"),
		_text_row("announcement_text", "ar", "توصيل لكل محافظات مصر — اختر محافظتك لمعرفة رسوم الشحن"),
		_text_row("announcement_text", "en", "Delivery across Egypt — pick your governorate to see the shipping fee"),
		*_links("announcement_link", "/shop"),
		_text_row("search_placeholder", "ar", "ابحث عن طعام، ألعاب، مستلزمات…"),
		_text_row("search_placeholder", "en", "Search food, toys, supplies…"),
		_select_row("show_delivery_location", "yes"),
	]
	for index, (arabic, english, _colour, children) in enumerate(DEPARTMENTS, start=1):
		key = f"dept-{index}"
		banner = ART["banner"][index % 2]
		rows += [
			_select_row("departments.item_group", arabic, key),
			_image_row("departments.featured_image", "ar", banner, arabic, key),
			_image_row("departments.featured_image", "en", banner, english, key),
			*_links("departments.featured_link", "/shop?item_group=" + children[0][0], key),
		]
	_replace_global("header", rows)


def _footer():
	theme = frappe.get_doc("Site Theme")
	rows = [
		_text_row("note", "ar", "متجر متخصص في مستلزمات الحيوانات الأليفة في مصر"),
		_text_row("note", "en", "A pet supplies shop in Egypt"),
		_text_row("copyright_text", "ar", f"© 2026 {theme.shop_name_ar or 'متجر الحيوانات'}. جميع الحقوق محفوظة"),
		_text_row("copyright_text", "en", f"© 2026 {theme.shop_name_en or 'Pet Shop'}. All rights reserved"),
	]
	columns = (
		("تسوق", "Shop", (("الكلاب", "Dogs", "/shop?pet_type=Dog"), ("القطط", "Cats", "/shop?pet_type=Cat"), ("الطيور", "Birds", "/shop?pet_type=Bird"), ("الأسماك", "Fish", "/shop?pet_type=Fish"))),
		("المساعدة", "Help", (("السلة", "Cart", "/cart"), ("المفضلة", "Wishlist", "/wishlist"), ("إتمام الطلب", "Checkout", "/checkout"))),
		("عن المتجر", "About", (("من نحن", "About us", "/about"), ("الشروط والأحكام", "Terms", "/terms"))),
	)
	for number, (title_ar, title_en, links) in enumerate(columns, start=1):
		rows += [_text_row(f"col{number}_title", "ar", title_ar), _text_row(f"col{number}_title", "en", title_en)]
		for index, (label_ar, label_en, link) in enumerate(links, start=1):
			key = f"c{number}-{index}"
			rows += [
				_text_row(f"col{number}_links.label", "ar", label_ar, key),
				_text_row(f"col{number}_links.label", "en", label_en, key),
				*_links(f"col{number}_links.link", link, key),
			]
	searches = (
		("طعام الكلاب", "Dog food", "/shop?q=طعام+الكلاب"),
		("رمل القطط", "Cat litter", "/shop?q=رمل"),
		("ألعاب القطط", "Cat toys", "/shop?q=ألعاب"),
		("أحواض أسماك", "Fish tanks", "/shop?q=حوض"),
		("طعام الطيور", "Bird food", "/shop?q=بذور"),
		("أقفاص هامستر", "Hamster cages", "/shop?q=هامستر"),
	)
	for index, (label_ar, label_en, link) in enumerate(searches, start=1):
		key = f"ps-{index}"
		rows += [
			_text_row("popular_searches.label", "ar", label_ar, key),
			_text_row("popular_searches.label", "en", label_en, key),
			*_links("popular_searches.link", link, key),
		]
	rows += [
		{"field_key": "seo_text", "row_key": "", "language": "ar", "rich_value": "<p>متجر إلكتروني لمستلزمات الحيوانات الأليفة في مصر: طعام الكلاب والقطط، رمل القطط، ألعاب، أقفاص الطيور، أحواض الأسماك، ومستلزمات الحيوانات الصغيرة. اختر محافظتك واطلب بسهولة.</p>"},
		{"field_key": "seo_text", "row_key": "", "language": "en", "rich_value": "<p>An online pet supplies shop in Egypt: dog and cat food, cat litter, toys, bird cages, fish tanks, and small pet supplies. Pick your governorate and order easily.</p>"},
		{"field_key": "contact_phone", "row_key": "", "language": "ar", "text_value": "01012345678"},
		{"field_key": "contact_whatsapp", "row_key": "", "language": "ar", "text_value": "01012345678"},
		{"field_key": "contact_email", "row_key": "", "language": "ar", "text_value": "hello@example.com"},
	]
	for index, network in enumerate(("facebook", "instagram", "tiktok"), start=1):
		key = f"social-{index}"
		rows += [
			_select_row("social_links.network", network, key),
			*_links("social_links.link", f"https://www.{network}.com/", key),
		]
	_replace_global("footer", rows)


def _links(field_key, url, row_key=""):
	return [_link_row(field_key, "ar", url, row_key), _link_row(field_key, "en", url, row_key)]


# original artwork (no text in images, except the fictional brand wordmarks)

ART = {"hero": [], "banner": []}
HERO = (("#0F6E56", "#2BA37E", "bowl"), ("#2E6FA8", "#62A8D9", "yarn"), ("#D9773B", "#F4A261", "bone"))
BANNER = (("#F4A261", "#F7C59F", "fish"), ("#0F6E56", "#5CC2A0", "paws"))


def _artwork(leaves):
	ART["hero"] = []
	for index, (start, end, motif) in enumerate(HERO, start=1):
		ART["hero"].append(
			(
				_store(f"demo-hero-{index}", _scene(1600, 500, start, end, motif)),
				_store(f"demo-hero-{index}-mobile", _scene(800, 800, start, end, motif)),
			)
		)
	ART["banner"] = [_store(f"demo-banner-{i}", _scene(1200, 500, a, b, m)) for i, (a, b, m) in enumerate(BANNER, start=1)]
	motifs = ("bowl", "yarn", "bone", "fish", "paws")
	colours = {}
	for index, (_arabic, _english, colour, children) in enumerate(DEPARTMENTS):
		for leaf, _leaf_en in children:
			colours[leaf] = (colour, motifs[index % len(motifs)])
	for position, leaf in enumerate(leaves):
		colour, motif = colours[leaf]
		if not frappe.db.get_value("Item Group", leaf, "image"):
			url = _store(f"demo-cat-{position}", _icon(colour, motifs[position % len(motifs)]))
			frappe.db.set_value("Item Group", leaf, "image", url)
	palette = ("#0F6E56", "#2E6FA8", "#D9773B", "#7A4FA3", "#B23A48")
	for index, brand in enumerate(BRANDS):
		if not frappe.db.get_value("Brand", brand, "image"):
			frappe.db.set_value("Brand", brand, "image", _store(f"demo-brand-{index}", _wordmark(brand, palette[index])))


def _store(name, image):
	buffer = io.BytesIO()
	image.save(buffer, format="PNG", optimize=True)
	return store_builder_image(f"{name}.png", buffer.getvalue())["image_value"]


def _rgb(value):
	return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))


def _scene(width, height, start, end, motif):
	"""Gradient background, soft circles, and one motif on the left third."""
	a, b = _rgb(start), _rgb(end)
	image = Image.new("RGB", (width, height))
	draw = ImageDraw.Draw(image)
	for x in range(width):
		t = x / max(width - 1, 1)
		draw.line([(x, 0), (x, height)], fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
	layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
	soft = ImageDraw.Draw(layer)
	for cx, cy, r in ((0.12, 0.2, 0.18), (0.32, 0.85, 0.12), (0.9, 0.15, 0.1), (0.75, 0.95, 0.16)):
		radius = r * max(width, height) * 0.6
		soft.ellipse((cx * width - radius, cy * height - radius, cx * width + radius, cy * height + radius), fill=(255, 255, 255, 38))
	image = Image.alpha_composite(image.convert("RGBA"), layer)
	draw = ImageDraw.Draw(image)
	short = min(width, height)
	cx = width * 0.22 if width > height else width * 0.5
	# On the square mobile crop the copy sits at the bottom, so the motif stays high.
	cy = height * 0.52 if width > height else height * 0.27
	if width <= height:
		short *= 0.8
	_motif(draw, motif, cx, cy, short * 0.32)
	if width > height:
		for step in range(4):
			_paw(draw, width * (0.36 + step * 0.05), height * (0.78 - step * 0.09), short * 0.035, (255, 255, 255, 90))
	return image.convert("RGB")


def _icon(colour, motif):
	image = Image.new("RGB", (400, 400), colour)
	draw = ImageDraw.Draw(image)
	_motif(draw, motif, 200, 205, 120, ink=tuple(max(0, c - 70) for c in _rgb(colour)))
	return image


def _motif(draw, motif, cx, cy, size, ink=None):
	white = (255, 255, 255)
	ink = ink or (255, 255, 255, 210)
	if motif == "bowl":
		draw.ellipse((cx - size, cy - size * 0.25, cx + size, cy + size * 0.25), fill=white)
		draw.chord((cx - size, cy - size * 0.6, cx + size, cy + size * 0.75), 0, 180, fill=white)
		for dx in (-0.4, 0, 0.4):
			draw.ellipse((cx + dx * size - size * 0.14, cy - size * 0.32, cx + dx * size + size * 0.14, cy - size * 0.08), fill=ink)
	elif motif == "yarn":
		draw.ellipse((cx - size * 0.8, cy - size * 0.8, cx + size * 0.8, cy + size * 0.8), fill=white)
		for k in range(4):
			draw.arc((cx - size * 0.8, cy - size * (0.2 + k * 0.15), cx + size * 0.8, cy + size * (0.6 + k * 0.1)), 190, 350, fill=ink, width=max(3, int(size * 0.05)))
		draw.line((cx + size * 0.5, cy + size * 0.6, cx + size * 1.1, cy + size * 0.9), fill=white, width=max(3, int(size * 0.05)))
	elif motif == "bone":
		w, h = size * 0.85, size * 0.22
		draw.rounded_rectangle((cx - w, cy - h, cx + w, cy + h), radius=int(h), fill=white)
		for sx in (-1, 1):
			for sy in (-1, 1):
				r = size * 0.24
				draw.ellipse((cx + sx * w - r, cy + sy * h * 0.9 - r, cx + sx * w + r, cy + sy * h * 0.9 + r), fill=white)
	elif motif == "fish":
		draw.ellipse((cx - size * 0.75, cy - size * 0.42, cx + size * 0.45, cy + size * 0.42), fill=white)
		draw.polygon(((cx + size * 0.35, cy), (cx + size * 0.9, cy - size * 0.4), (cx + size * 0.9, cy + size * 0.4)), fill=white)
		r = size * 0.08
		draw.ellipse((cx - size * 0.5 - r, cy - size * 0.1 - r, cx - size * 0.5 + r, cy - size * 0.1 + r), fill=ink)
	else:
		_paw(draw, cx, cy, size * 0.45, white)


def _paw(draw, cx, cy, r, fill):
	draw.ellipse((cx - r, cy - r * 0.45, cx + r, cy + r * 1.05), fill=fill)
	for dx, dy in ((-1.2, -1.05), (-0.42, -1.6), (0.42, -1.6), (1.2, -1.05)):
		t = r * 0.38
		draw.ellipse((cx + dx * r - t, cy + dy * r - t * 1.2, cx + dx * r + t, cy + dy * r + t * 1.2), fill=fill)


def _wordmark(name, colour):
	"""A plain wordmark for a fictional demo brand."""
	image = Image.new("RGB", (480, 180), "white")
	draw = ImageDraw.Draw(image)
	font = ImageFont.load_default(size=54)
	ink = _rgb(colour)
	_paw(draw, 64, 98, 22, ink)
	draw.text((118, 90), name, font=font, fill=ink, anchor="lm")
	return image


def _replace_global(kind, rows):
	doc = frappe.get_doc("Component Instance", {"component_type": kind, "is_global": 1})
	doc.set("contents", [])
	for row in rows:
		doc.append("contents", row)
	doc.save(ignore_permissions=True)


def _rows(doc):
	fields = ("field_key", "row_key", "language", "text_value", "rich_value", "image_value", "image_alt_text", "link_value", "select_value", "sort_order")
	return [{field: row.get(field) for field in fields} for row in doc.contents]
