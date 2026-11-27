"""Browser checks for the storefront (CR-01 §12 tests 9 to 12).

Needs Playwright and a Chromium build. It does not need a running site:

    bench --site 123pets.localhost execute market_place.tests.storefront_fixture.write_home \\
        --kwargs "{'path': '/tmp/mp/home_ar', 'language': 'ar'}"
    uv run --with playwright python check_storefront.py /tmp/mp/home_ar.html \\
        --chromium /usr/bin/chromium-browser

The page is served from that file. Its /assets/market_place/* files come from
this app's public folder, and /api/method/* calls get empty answers.
Exit code 0 means every check passed.
"""

import argparse
import gzip
import json
import mimetypes
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ORIGIN = "http://storefront.test"
PUBLIC = Path(__file__).resolve().parents[2] / "public"
JS_BUDGET = 30 * 1024
CLS_BUDGET = 0.1
WIDTHS = (360, 768, 1024, 1280)
results = []


def check(name, passed, detail=""):
	results.append({"check": name, "pass": bool(passed), "detail": detail})


def serve(html):
	def handler(route):
		url = route.request.url[len(ORIGIN) :].split("?")[0]
		if url in ("", "/"):
			return route.fulfill(body=html, content_type="text/html; charset=utf-8")
		if url.startswith("/assets/market_place/"):
			file = PUBLIC / url[len("/assets/market_place/") :]
			if file.is_file():
				kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
				return route.fulfill(body=file.read_bytes(), content_type=kind)
		if url.startswith("/api/method/"):
			method = url.rsplit("/", 1)[1]
			message = {
				"market_place.storefront.get_cart_summary": {"count": 0, "subtotal": 0},
				"market_place.storefront.get_wishlist_summary": {"count": 0, "items": []},
				"market_place.storefront.search_products": {
					"items": [
						{"item_code": "MOCK-1", "item_name": "منتج تجريبي", "route": "/product/MOCK-1", "rate": 10, "in_stock": True, "is_new": False}
					]
				},
			}.get(method, [])
			return route.fulfill(body=json.dumps({"message": message}), content_type="application/json")
		return route.fulfill(status=404, body="")

	return handler


def open_page(browser, html, width, reduced=False):
	context = browser.new_context(
		viewport={"width": width, "height": 900},
		reduced_motion="reduce" if reduced else "no-preference",
	)
	page = context.new_page()
	errors = []
	page.on("pageerror", lambda exc: errors.append(str(exc)))
	page.route(f"{ORIGIN}/**", serve(html))
	page.goto(f"{ORIGIN}/")
	page.wait_for_load_state("networkidle")
	return context, page, errors


def active_slide(page):
	return page.evaluate(
		"""() => Array.from(document.querySelectorAll('[data-mp-carousel] [data-mp-slide]'))
			.findIndex((slide) => slide.hasAttribute('data-active'))"""
	)


def run(html, chromium):
	with sync_playwright() as playwright:
		options = {"args": ["--no-sandbox"]}
		if chromium:
			options["executable_path"] = chromium
		browser = playwright.chromium.launch(**options)

		# 9. RTL smoke test.
		for width in WIDTHS:
			context, page, errors = open_page(browser, html, width)
			direction = page.get_attribute("html", "dir")
			overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
			check(f"rtl: no horizontal scroll at {width}px", direction == "rtl" and overflow <= 0, f"dir={direction} overflow={overflow}px")
			check(f"no script errors at {width}px", not errors, "; ".join(errors))
			context.close()

		context, page, _ = open_page(browser, html, 1280)
		carousel = page.locator("[data-mp-carousel]").first
		nxt = carousel.locator("[data-mp-next]").first
		prv = carousel.locator("[data-mp-prev]").first
		if nxt.count() and prv.count():
			next_box, prev_box = nxt.bounding_box(), prv.bounding_box()
			check("rtl: next arrow sits on the left", next_box["x"] < prev_box["x"], f"next x={next_box['x']:.0f} prev x={prev_box['x']:.0f}")
			flip = page.evaluate(
				"(el) => getComputedStyle(el.querySelector('.mp-icon-chevron') || el).transform", nxt.element_handle()
			)
			check("rtl: next chevron is mirrored", flip not in ("none", ""), f"transform={flip}")
			nxt.click()
			check("rtl: next shows slide 2", active_slide(page) == 1, f"active={active_slide(page)}")
		else:
			check("rtl: carousel arrows exist", False, "no [data-mp-next]/[data-mp-prev]")
		context.close()

		# 10. Reduced motion disables autoplay. The same page without it advances.
		context, page, _ = open_page(browser, html, 1280)
		page.mouse.move(5, 890)
		page.wait_for_timeout(5000)
		check("autoplay advances without reduced motion", active_slide(page) >= 1, f"active={active_slide(page)}")
		context.close()
		context, page, _ = open_page(browser, html, 1280, reduced=True)
		page.mouse.move(5, 890)
		page.wait_for_timeout(5000)
		check("reduced motion: autoplay is off", active_slide(page) == 0, f"active={active_slide(page)}")
		transition = page.evaluate("getComputedStyle(document.querySelector('[data-mp-track]')).transitionDuration")
		check("reduced motion: no slide transition", transition in ("0s", ""), f"transition={transition}")
		context.close()

		# 11. Keyboard: mega menu, carousel, tabs.
		context, page, _ = open_page(browser, html, 1280)
		trigger = page.locator("[data-mp-dept-button]").first
		trigger.focus()
		check("keyboard: focus opens the mega menu", trigger.get_attribute("aria-expanded") == "true")
		on_top = page.evaluate(
			"""() => {
				const panel = document.querySelector('.mp-dept.is-open .mp-mega');
				if (!panel) return false;
				const box = panel.getBoundingClientRect();
				const hit = document.elementFromPoint(box.left + box.width / 2, box.top + Math.min(box.height / 2, 40));
				return !!hit && panel.contains(hit);
			}"""
		)
		check("mega menu panel is visible on top of the page", on_top)
		page.keyboard.press("Escape")
		focused = page.evaluate("document.activeElement.hasAttribute('data-mp-dept-button')")
		check("keyboard: Esc closes and keeps focus", trigger.get_attribute("aria-expanded") == "false" and focused)
		page.locator("[data-mp-carousel] [data-mp-next]").first.focus()
		before = active_slide(page)
		page.keyboard.press("ArrowLeft")
		check("keyboard: ArrowLeft moves forward in RTL", active_slide(page) == (before + 1), f"{before} -> {active_slide(page)}")
		tabs = page.locator("[data-mp-tabs] [role='tab']")
		if tabs.count() >= 2:
			tabs.first.focus()
			page.keyboard.press("ArrowLeft")
			check(
				"keyboard: ArrowLeft selects the next tab in RTL",
				tabs.nth(1).get_attribute("aria-selected") == "true"
				and page.evaluate("document.activeElement.getAttribute('role') === 'tab'"),
			)
		else:
			check("keyboard: tabs exist", False, f"{tabs.count()} tabs")
		context.close()
		context, page, _ = open_page(browser, html, 1280)
		page.keyboard.press("Tab")
		check("skip link is first in tab order", page.evaluate("document.activeElement.classList.contains('mp-skip')"))
		context.close()

		# 12. Layout shift at mobile width, and touch targets.
		context, page, _ = open_page(browser, html, 360)
		page.evaluate(
			"""() => { window.__cls = 0; new PerformanceObserver((list) => {
				for (const entry of list.getEntries()) if (!entry.hadRecentInput) window.__cls += entry.value;
			}).observe({ type: 'layout-shift', buffered: true }); }"""
		)
		page.mouse.wheel(0, 2500)
		page.wait_for_timeout(1500)
		cls = page.evaluate("window.__cls")
		check(f"CLS under {CLS_BUDGET} at 360px", cls < CLS_BUDGET, f"cls={cls:.4f}")
		small = page.evaluate(
			"""() => Array.from(document.querySelectorAll('header button, header a, .mp-wish, .mp-add, [data-mp-next], [data-mp-prev]'))
				.filter((el) => el.offsetParent !== null)
				.map((el) => { const r = el.getBoundingClientRect(); return [el.className || el.tagName, Math.round(r.width), Math.round(r.height)]; })
				.filter(([, w, h]) => w < 44 || h < 44)"""
		)
		check("touch targets are at least 44x44 at 360px", not small, json.dumps(small[:6], ensure_ascii=False))
		context.close()
		browser.close()

	size = len(gzip.compress((PUBLIC / "js" / "storefront.js").read_bytes()))
	check("storefront JS within 30 KB gzipped", size <= JS_BUDGET, f"{size} bytes")


def main():
	parser = argparse.ArgumentParser()
	parser.add_argument("html")
	parser.add_argument("--chromium", default=None)
	args = parser.parse_args()
	run(Path(args.html).read_text(encoding="utf-8"), args.chromium)
	for row in results:
		print(("PASS " if row["pass"] else "FAIL ") + row["check"] + (f"  ({row['detail']})" if row["detail"] else ""))
	failed = [row for row in results if not row["pass"]]
	print(f"{len(results) - len(failed)}/{len(results)} passed")
	sys.exit(1 if failed else 0)


if __name__ == "__main__":
	main()
