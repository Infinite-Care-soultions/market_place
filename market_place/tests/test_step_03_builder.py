# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import base64
import io

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import cint, set_request
from frappe.website.serve import get_response, get_response_content
from PIL import Image

from market_place.builder import (
	publish_site,
	reset_page,
	save_draft,
	save_theme,
	upload_builder_image,
)
from market_place.renderer import clear_renderer_cache

DRAFT_TITLE = "DRAFT-ONLY-TITLE"
SEED_AR = "أهلاً بكم في متجر الحيوانات"
SEED_EN = "Welcome to the pet shop"


class TestStep03Builder(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		clear_renderer_cache()

	def tearDown(self):
		clear_renderer_cache()
		frappe.set_user("Administrator")
		super().tearDown()

	def test_guest_preview_is_forbidden(self):
		self.assertTrue(frappe.db.exists("Page", "pet-shop"))
		frappe.set_user("Guest")
		response = self._preview()
		self.assertEqual(response.status_code, 403)

	def test_manager_saves_draft_without_publishing(self):
		try:
			frappe.set_user(self._manager())
			before = frappe.db.get_single_value("Website Publication", "snapshot") or ""
			version = cint(frappe.db.get_single_value("Website Publication", "version"))
			save_draft("home", [self._hero_payload(DRAFT_TITLE, "Draft title")])
			self.assertEqual(frappe.db.get_single_value("Website Publication", "snapshot") or "", before)
			self.assertEqual(cint(frappe.db.get_single_value("Website Publication", "version")), version)
			response = self._preview()
			self.assertEqual(response.status_code, 200)
			self.assertEqual(response.headers.get("X-Robots-Tag"), "noindex")
			self.assertIn("no-store", response.headers.get("Cache-Control", ""))
			self.assertIn(DRAFT_TITLE, response.get_data(as_text=True))
		finally:
			frappe.set_user("Administrator")
			self._restore_hero()

	def test_draft_is_absent_from_guest_html(self):
		try:
			frappe.set_user(self._manager())
			save_draft("home", [self._hero_payload(DRAFT_TITLE, "Draft title")])
			frappe.set_user("Guest")
			html = self._public("/")
			self.assertNotIn(DRAFT_TITLE, html)
		finally:
			frappe.set_user("Administrator")
			self._restore_hero()

	def test_rejected_uploads(self):
		samples = (
			("icon.svg", b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'),
			("photo.jpg", b"this is not an image"),
			("big.jpg", b"\x00" * (2 * 1024 * 1024 + 1)),
		)
		for filename, content in samples:
			with self.assertRaises(frappe.ValidationError):
				upload_builder_image(filename, content)

	def test_png_upload_creates_original_webp_and_mobile(self):
		buffer = io.BytesIO()
		Image.new("RGB", (1200, 400), (15, 110, 86)).save(buffer, format="PNG")
		result = None
		try:
			result = upload_builder_image("pet.png", base64.b64encode(buffer.getvalue()).decode())
			self.assertEqual(len({result["original"], result["webp"], result["mobile"]}), 3)
			original = self._image(result["original"])
			webp = self._image(result["webp"])
			mobile = self._image(result["mobile"])
			self.assertEqual(original.format, "PNG")
			self.assertEqual(webp.format, "WEBP")
			self.assertEqual(mobile.format, "WEBP")
			self.assertEqual(mobile.width, 800)
		finally:
			self._delete_uploads(result)

	def test_color_and_font_are_rejected(self):
		color = frappe.db.get_single_value("Site Theme", "primary_color")
		font = frappe.db.get_single_value("Site Theme", "heading_font")
		with self.assertRaises(frappe.ValidationError):
			save_theme({"primary_color": "red"})
		with self.assertRaises(frappe.ValidationError):
			save_theme({"heading_font": "Comic Sans"})
		self.assertEqual(frappe.db.get_single_value("Site Theme", "primary_color"), color)
		self.assertEqual(frappe.db.get_single_value("Site Theme", "heading_font"), font)

	def test_reset_restores_seed_without_publishing(self):
		publish_site()
		version = cint(frappe.db.get_single_value("Website Publication", "version"))
		snapshot = frappe.db.get_single_value("Website Publication", "snapshot")
		try:
			save_draft("home", [self._hero_payload("EDITED-HERO", "Edited hero")])
			reset_page("home")
			titles = self._hero_titles()
			self.assertEqual(titles["ar"], SEED_AR)
			self.assertEqual(titles["en"], SEED_EN)
			self.assertEqual(cint(frappe.db.get_single_value("Website Publication", "version")), version)
			self.assertEqual(frappe.db.get_single_value("Website Publication", "snapshot"), snapshot)
			self.assertNotIn("EDITED-HERO", snapshot)
		finally:
			reset_page("home")

	def test_shop_cannot_publish_without_product_grid(self):
		name = frappe.db.get_value("Component Instance", {"page": "shop", "component_type": "product_grid"}, "name")
		section = frappe.get_doc("Component Instance", name)
		section.hidden = 1
		section.save()
		try:
			with self.assertRaises(frappe.ValidationError):
				publish_site()
		finally:
			section.hidden = 0
			section.save()

	def _manager(self):
		email = "shop.builder@123pets.localhost"
		if frappe.db.exists("User", email):
			return email
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Shop",
				"last_name": "Builder",
				"send_welcome_email": 0,
				"user_type": "System User",
				"roles": [{"role": "Shop Builder Manager"}],
			}
		).insert(ignore_permissions=True)
		return email

	def _hero_name(self):
		return frappe.db.get_value("Component Instance", {"page": "home", "component_type": "hero"}, "name")

	def _hero_payload(self, arabic, english):
		return {
			"name": self._hero_name(),
			"contents": [
				{"field_key": "title", "row_key": "", "language": "ar", "text_value": arabic},
				{"field_key": "title", "row_key": "", "language": "en", "text_value": english},
			],
		}

	def _hero_titles(self):
		doc = frappe.get_doc("Component Instance", self._hero_name())
		return {row.language: row.text_value for row in doc.contents if row.field_key == "title"}

	def _restore_hero(self):
		save_draft("home", [self._hero_payload(SEED_AR, SEED_EN)])

	def _preview(self):
		set_request(method="GET", path="/builder-preview", query_string="page=home&lang=ar")
		return get_response("/builder-preview")

	def _public(self, path):
		set_request(method="GET", path=path, query_string="lang=ar")
		return get_response_content(path)

	def _image(self, file_url):
		content = frappe.get_doc("File", {"file_url": file_url}).get_content()
		return Image.open(io.BytesIO(content))

	def _delete_uploads(self, result):
		if not result:
			return
		for url in (result.get("original"), result.get("webp"), result.get("mobile")):
			name = frappe.db.get_value("File", {"file_url": url}, "name")
			if name:
				frappe.delete_doc("File", name, ignore_permissions=True, force=True)
