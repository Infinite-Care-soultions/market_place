# Copyright (c) 2026, beshoy atef and contributors
# License: MIT. See license.txt

import hashlib
import io

import frappe
from frappe import _
from frappe.utils.file_manager import save_file
from PIL import Image, UnidentifiedImageError

MAX_BYTES = 2 * 1024 * 1024
MAX_DIMENSION = 4096
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def store_builder_image(filename, content):
	"""Store one builder image as the original, a WebP, and an 800-wide WebP."""
	if not isinstance(content, bytes):
		frappe.throw(_("Upload a JPEG, PNG, or WebP image"), frappe.ValidationError)
	if len(content) > MAX_BYTES:
		frappe.throw(_("Image must be 2 MB or smaller"), frappe.ValidationError)
	_reject_svg_or_gif(filename, content)
	image = _open_image(content)
	if image.format not in ALLOWED_FORMATS:
		frappe.throw(_("Upload a JPEG, PNG, or WebP image"), frappe.ValidationError)
	if image.width > MAX_DIMENSION or image.height > MAX_DIMENSION:
		frappe.throw(_("Image must be 4096 pixels or smaller on each side"), frappe.ValidationError)

	digest = hashlib.sha256(content).hexdigest()[:16]
	extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image.format]
	original = _attach(f"shop-{digest}-original.{extension}", content)
	webp = _attach(f"shop-{digest}.webp", _webp_bytes(image, 1200))
	mobile_name = webp.file_url.rsplit("/", 1)[-1].rsplit(".", 1)[0] + "-800.webp"
	mobile = _attach(mobile_name, _webp_bytes(image, 800))
	return {
		"original": original.file_url,
		"webp": webp.file_url,
		"mobile": mobile.file_url,
		"image_value": webp.file_url,
	}


def _reject_svg_or_gif(filename, content):
	lowered = (filename or "").lower()
	if lowered.endswith(".svg") or lowered.endswith(".gif"):
		frappe.throw(_("Upload a JPEG, PNG, or WebP image"), frappe.ValidationError)
	sniff = content[:256].lstrip().lower()
	if sniff.startswith((b"<?xml", b"<svg")) or b"<svg" in sniff:
		frappe.throw(_("Upload a JPEG, PNG, or WebP image"), frappe.ValidationError)
	if sniff.startswith((b"gif87a", b"gif89a")):
		frappe.throw(_("Upload a JPEG, PNG, or WebP image"), frappe.ValidationError)


def _open_image(content):
	try:
		image = Image.open(io.BytesIO(content))
		image.load()
	except (UnidentifiedImageError, OSError):
		frappe.throw(_("Upload a JPEG, PNG, or WebP image"), frappe.ValidationError)
	return image


def _webp_bytes(image, max_width):
	has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
	frame = image.convert("RGBA" if has_alpha else "RGB")
	if frame.width > max_width:
		height = max(1, round(frame.height * max_width / frame.width))
		frame = frame.resize((max_width, height), Image.Resampling.LANCZOS)
	buffer = io.BytesIO()
	frame.save(buffer, format="WEBP", quality=80, method=4)
	return buffer.getvalue()


def _attach(filename, content):
	return save_file(filename, content, "Site Theme", "Site Theme", is_private=0)
