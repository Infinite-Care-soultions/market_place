(function () {
	var root = document.documentElement;
	var rtl = root.getAttribute("dir") === "rtl";
	var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
	var token = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
	var added = document.body.getAttribute("data-added") || "";
	var saved = document.body.getAttribute("data-saved") || "";

	var liveTimer = 0;
	function live(message) {
		var region = document.querySelector("[data-mp-live]");
		if (!region) return;
		region.textContent = message || "";
		window.clearTimeout(liveTimer);
		if (message) liveTimer = window.setTimeout(function () { region.textContent = ""; }, 3000);
	}

	// Footer columns are open in the HTML. On phones they fold into accordions.
	var wide = window.matchMedia("(min-width: 768px)");
	function syncFooter() {
		document.querySelectorAll(".mp-footer-col").forEach(function (column) { column.open = wide.matches; });
	}
	syncFooter();
	if (wide.addEventListener) wide.addEventListener("change", syncFooter);

	function post(method, args) {
		return fetch("/api/method/" + method, {
			method: "POST",
			credentials: "same-origin",
			headers: {
				"Content-Type": "application/json",
				Accept: "application/json",
				"X-Frappe-CSRF-Token": token,
			},
			body: JSON.stringify(args || {}),
		}).then(function (response) {
			return response.json();
		});
	}

	function get(method, params) {
		var query = params ? "?" + new URLSearchParams(params).toString() : "";
		return fetch("/api/method/" + method + query, {
			credentials: "same-origin",
			headers: { Accept: "application/json" },
		}).then(function (response) {
			if (!response.ok) throw new Error(String(response.status));
			return response.json();
		});
	}

	function label(name) {
		return document.body.getAttribute("data-label-" + name) || "";
	}

	function setCount(selector, value) {
		var badge = document.querySelector(selector);
		if (!badge) return;
		var number = Number(value) || 0;
		var before = Number(badge.getAttribute("data-value")) || 0;
		badge.hidden = number <= 0;
		badge.textContent = number > 99 ? "99+" : String(number);
		badge.setAttribute("data-value", String(number));
		// A short bump when the count goes up after the first load.
		if (!reduced && badge.hasAttribute("data-ready") && number > before) {
			badge.classList.remove("is-bump");
			void badge.offsetWidth;
			badge.classList.add("is-bump");
		}
		badge.setAttribute("data-ready", "");
	}

	// Mark the department the shopper is browsing.
	if (window.location.pathname === "/shop") {
		var group = new URLSearchParams(window.location.search).get("item_group");
		if (group) {
			document.querySelectorAll("[data-mp-dept-button]").forEach(function (button) {
				if (button.getAttribute("data-group") === group) {
					button.setAttribute("aria-current", "page");
					button.closest("[data-mp-dept]").classList.add("is-current");
				}
			});
		}
	}

	var wished = {};

	function refreshCart() {
		return get("market_place.storefront.get_cart_summary")
			.then(function (payload) { setCount("[data-cart-count]", (payload.message || {}).count); })
			.catch(function () { setCount("[data-cart-count]", 0); });
	}

	function refreshWishlist() {
		return get("market_place.storefront.get_wishlist_summary")
			.then(function (payload) {
				var data = payload.message || {};
				wished = {};
				(data.items || []).forEach(function (code) { wished[code] = true; });
				setCount("[data-wish-count]", data.count);
				markHearts(document);
			})
			.catch(function () { setCount("[data-wish-count]", 0); });
	}

	function markHearts(scope) {
		scope.querySelectorAll("[data-mp-wish]").forEach(function (button) {
			button.setAttribute("aria-pressed", wished[button.getAttribute("data-item")] ? "true" : "false");
		});
	}

	function readCookie(name) {
		var match = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
		return match ? decodeURIComponent(match[1]) : "";
	}

	document.querySelectorAll("[data-mp-dept]").forEach(function (dept) {
		var button = dept.querySelector("[data-mp-dept-button]");
		var timer = 0;
		if (!button) return;
		function open(state) {
			dept.classList.toggle("is-open", state);
			button.setAttribute("aria-expanded", state ? "true" : "false");
		}
		button.addEventListener("mouseenter", function () {
			window.clearTimeout(timer);
			timer = window.setTimeout(function () { open(true); }, 150);
		});
		dept.addEventListener("mouseleave", function () {
			window.clearTimeout(timer);
			timer = window.setTimeout(function () { open(false); }, 150);
		});
		button.addEventListener("focus", function () { open(true); });
		button.addEventListener("click", function () {
			open(button.getAttribute("aria-expanded") !== "true");
		});
		button.addEventListener("keydown", function (event) {
			if (event.key === "Escape") {
				open(false);
				button.focus();
			}
		});
	});

	var drawer = document.querySelector("[data-mp-drawer]");
	var menuButton = document.querySelector("[data-mp-menu]");
	if (drawer && menuButton) {
		menuButton.addEventListener("click", function () {
			var open = drawer.hasAttribute("hidden");
			drawer.toggleAttribute("hidden", !open);
			menuButton.setAttribute("aria-expanded", open ? "true" : "false");
			if (open) {
				var closer = drawer.querySelector("[data-mp-close]");
				if (closer) closer.focus();
			}
		});
		drawer.addEventListener("click", function (event) {
			if (event.target.closest("[data-mp-close]")) {
				drawer.setAttribute("hidden", "");
				menuButton.setAttribute("aria-expanded", "false");
				menuButton.focus();
			}
		});
		drawer.addEventListener("keydown", function (event) {
			if (event.key === "Escape") {
				drawer.setAttribute("hidden", "");
				menuButton.setAttribute("aria-expanded", "false");
				menuButton.focus();
			}
		});
	}

	// Delivery location: a filterable dropdown (a bottom sheet on phones).
	// The choice only previews the cart fee. Checkout prices from the submitted governorate.
	document.querySelectorAll("[data-mp-delivery]").forEach(function (box) {
		var panel = box.querySelector("[data-mp-delivery-panel]");
		var toggle = box.querySelector("[data-mp-delivery-toggle]");
		var label = box.querySelector("[data-mp-delivery-label]");
		var filter = box.querySelector("[data-mp-delivery-filter]");
		var empty = box.querySelector("[data-mp-delivery-empty]");
		if (!panel || !toggle) return;
		var options = Array.prototype.slice.call(panel.querySelectorAll("[data-governorate]"));
		var saved = readCookie("mp_governorate").replace(/[^a-z-]/g, "");

		function mark(key) {
			options.forEach(function (option) {
				option.setAttribute("aria-selected", option.getAttribute("data-governorate") === key ? "true" : "false");
			});
		}
		var current = options.filter(function (option) { return option.getAttribute("data-governorate") === saved; })[0];
		function nameOf(option) {
			var name = option.querySelector(".mp-gov-name");
			return (name || option).textContent.trim();
		}
		if (current) {
			if (label) label.textContent = nameOf(current);
			mark(saved);
		}

		function visible() {
			return options.filter(function (option) { return !option.parentElement.hidden; });
		}
		function setOpen(open, returnFocus) {
			panel.hidden = !open;
			box.classList.toggle("is-open", open);
			toggle.setAttribute("aria-expanded", open ? "true" : "false");
			if (open) {
				if (filter) { filter.value = ""; applyFilter(); filter.focus(); }
				var selected = panel.querySelector("[aria-selected='true']");
				if (selected) selected.scrollIntoView({ block: "nearest" });
			} else if (returnFocus) {
				toggle.focus();
			}
		}
		function fold(text) {
			return (text || "").toLowerCase().replace(/[\u064b-\u065f\u0670]/g, "")
				.replace(/[أإآٱ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه").trim();
		}
		function applyFilter() {
			var needle = fold(filter ? filter.value : "");
			var shown = 0;
			options.forEach(function (option) {
				var match = !needle || fold(nameOf(option)).indexOf(needle) !== -1
					|| option.getAttribute("data-governorate").indexOf(needle) !== -1;
				option.parentElement.hidden = !match;
				if (match) shown += 1;
			});
			if (empty) empty.hidden = shown > 0;
		}
		function choose(option) {
			var key = option.getAttribute("data-governorate");
			document.cookie = "mp_governorate=" + encodeURIComponent(key) + "; path=/; max-age=31536000; SameSite=Lax";
			mark(key);
			if (label) label.textContent = nameOf(option);
			setOpen(false, true);
			// The cart page renders the fee preview on the server.
			if (window.location.pathname === "/cart") window.location.reload();
		}

		toggle.addEventListener("click", function () { setOpen(panel.hidden, false); });
		panel.addEventListener("click", function (event) {
			if (event.target.closest("[data-mp-delivery-close]")) return setOpen(false, true);
			var option = event.target.closest("[data-governorate]");
			if (option) choose(option);
		});
		if (filter) filter.addEventListener("input", applyFilter);
		panel.addEventListener("keydown", function (event) {
			if (event.key === "Escape") { event.preventDefault(); return setOpen(false, true); }
			if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
			event.preventDefault();
			var list = visible();
			if (!list.length) return;
			var index = list.indexOf(document.activeElement);
			var next = event.key === "ArrowDown" ? index + 1 : index - 1;
			if (index === -1) next = event.key === "ArrowDown" ? 0 : list.length - 1;
			list[(next + list.length) % list.length].focus();
		});
		if (filter) filter.addEventListener("keydown", function (event) {
			if (event.key === "Enter") {
				var first = visible()[0];
				if (first) { event.preventDefault(); choose(first); }
			}
		});
		document.addEventListener("click", function (event) {
			if (!panel.hidden && !box.contains(event.target)) setOpen(false, false);
		});
	});

	document.querySelectorAll("[data-mp-carousel]").forEach(function (carousel) {
		var track = carousel.querySelector("[data-mp-track]");
		var slides = carousel.querySelectorAll("[data-mp-slide]");
		if (!track || !slides.length) return;
		var index = 0;
		var timer = 0;
		var autoplay = carousel.getAttribute("data-autoplay") === "on" && !reduced;
		var interval = (parseInt(carousel.getAttribute("data-interval"), 10) || 6) * 1000;
		function show(next) {
			index = (next + slides.length) % slides.length;
			var sign = rtl ? 1 : -1;
			track.style.transform = "translateX(" + sign * index * 100 + "%)";
			slides.forEach(function (slide, slideIndex) {
				slide.toggleAttribute("data-active", slideIndex === index);
			});
			carousel.querySelectorAll("[data-mp-dot]").forEach(function (dot) {
				var current = Number(dot.getAttribute("data-mp-dot")) === index;
				dot.setAttribute("aria-current", current ? "true" : "false");
			});
		}
		function stop() { window.clearInterval(timer); timer = 0; }
		function start() {
			if (!autoplay || timer) return;
			timer = window.setInterval(function () { show(index + 1); }, interval);
		}
		carousel.addEventListener("click", function (event) {
			if (event.target.closest("[data-mp-next]")) show(index + 1);
			if (event.target.closest("[data-mp-prev]")) show(index - 1);
			var dot = event.target.closest("[data-mp-dot]");
			if (dot) show(Number(dot.getAttribute("data-mp-dot")));
			var pause = event.target.closest("[data-mp-pause]");
			if (pause) {
				var paused = pause.getAttribute("aria-pressed") === "true";
				pause.setAttribute("aria-pressed", paused ? "false" : "true");
				if (paused) start();
				else stop();
			}
		});
		carousel.addEventListener("keydown", function (event) {
			if (event.key === "ArrowRight") show(index + (rtl ? -1 : 1));
			if (event.key === "ArrowLeft") show(index + (rtl ? 1 : -1));
		});
		carousel.addEventListener("mouseenter", stop);
		carousel.addEventListener("mouseleave", start);
		carousel.addEventListener("focusin", stop);
		carousel.addEventListener("focusout", start);
		var touchStart = 0;
		carousel.addEventListener("touchstart", function (event) {
			touchStart = event.changedTouches[0].clientX;
		}, { passive: true });
		carousel.addEventListener("touchend", function (event) {
			var delta = event.changedTouches[0].clientX - touchStart;
			if (Math.abs(delta) < 40) return;
			var forward = rtl ? delta > 0 : delta < 0;
			show(index + (forward ? 1 : -1));
		}, { passive: true });
		document.addEventListener("visibilitychange", function () {
			if (document.hidden) stop();
			else start();
		});
		show(0);
		start();
	});

	document.querySelectorAll("[data-mp-tabs]").forEach(function (tabs) {
		tabs.addEventListener("click", function (event) {
			var button = event.target.closest("[role='tab']");
			if (!button) return;
			var panel = document.getElementById(button.getAttribute("aria-controls"));
			tabs.querySelectorAll("[role='tab']").forEach(function (tab) {
				var selected = tab === button;
				tab.setAttribute("aria-selected", selected ? "true" : "false");
				tab.tabIndex = selected ? 0 : -1;
			});
			tabs.parentElement.querySelectorAll("[role='tabpanel']").forEach(function (item) {
				item.hidden = item !== panel;
			});
			if (panel && panel.getAttribute("data-loaded") !== "1") loadTab(button, panel);
		});
		tabs.addEventListener("keydown", function (event) {
			var tabsOnly = Array.prototype.slice.call(tabs.querySelectorAll("[role='tab']"));
			var current = tabsOnly.indexOf(document.activeElement);
			if (current < 0) return;
			var step = 0;
			if (event.key === "ArrowRight") step = rtl ? -1 : 1;
			if (event.key === "ArrowLeft") step = rtl ? 1 : -1;
			if (!step) return;
			event.preventDefault();
			var next = tabsOnly[(current + step + tabsOnly.length) % tabsOnly.length];
			next.focus();
			next.click();
		});
	});

	function loadTab(button, panel) {
		var group = button.getAttribute("data-group");
		var limit = Number(button.getAttribute("data-limit")) || 8;
		var url = "/api/method/market_place.storefront.search_products?item_group="
			+ encodeURIComponent(group) + "&sort=newest&page=1";
		fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
			.then(function (response) { return response.json(); })
			.then(function (payload) {
				var items = ((payload.message || {}).items || []).slice(0, limit);
				if (!items.length) {
					button.hidden = true;
					panel.setAttribute("data-loaded", "1");
					return;
				}
				panel.innerHTML = "";
				var row = document.createElement("div");
				row.className = "mp-scroller";
				items.forEach(function (item) { row.appendChild(cardNode(item)); });
				panel.appendChild(row);
				panel.setAttribute("data-loaded", "1");
				markHearts(panel);
				bindCards(panel);
			})
			.catch(function () { panel.setAttribute("data-loaded", "1"); });
	}

	function cardNode(item) {
		var card = document.createElement("article");
		card.className = "mp-card";
		card.setAttribute("data-item-code", item.item_code);
		var name = escapeHtml(item.item_name);
		var href = escapeHtml(item.route);
		var code = escapeHtml(item.item_code);
		var price = item.rate === null || item.rate === undefined ? "" : Number(item.rate).toFixed(2);
		var heart = document.querySelector(".mp-wish .mp-icon");
		var html = '<div class="mp-card-media">'
			+ (item.is_new ? '<span class="mp-badge">' + escapeHtml(label("new")) + "</span>" : "")
			+ '<a href="' + href + '">'
			+ (item.image ? '<img src="' + escapeHtml(item.image) + '" alt="' + name + '" loading="lazy">' : '<span class="mp-noimage" aria-hidden="true">' + (heartIcon("paw")) + "</span>")
			+ "</a>"
			+ '<button type="button" class="mp-icon-button mp-wish" data-mp-wish data-item="' + code
			+ '" aria-pressed="false" aria-label="' + escapeHtml(label("save")) + '">'
			+ (heart ? heart.outerHTML : "") + "</button></div>"
			+ '<h3><a href="' + href + '">' + name + "</a></h3>"
			+ (price ? '<p class="mp-price">' + price + " " + escapeHtml(document.body.getAttribute("data-currency")) + "</p>"
				: '<p class="mp-price mp-price-soon">' + escapeHtml(label("soon")) + "</p>");
		if (!price) {
			html += '<button class="mp-add mp-button mp-button-sm" type="button" disabled aria-disabled="true">' + escapeHtml(label("unavailable")) + "</button>";
		} else if (item.in_stock === false) {
			html += '<button class="mp-add mp-button mp-button-sm" type="button" disabled aria-disabled="true">' + escapeHtml(label("out")) + "</button>";
		} else {
			html += '<a class="mp-add mp-button mp-button-sm" href="' + href + '" data-mp-add data-item="' + code + '">' + heartIcon("cart") + "<span>" + escapeHtml(label("add")) + "</span></a>";
		}
		card.innerHTML = html;
		return card;
	}

	// Copy an inline SVG icon that is already on the page (icons are server-rendered).
	function heartIcon(name) {
		var icon = document.querySelector(".mp-icon-" + name);
		return icon ? icon.outerHTML : "";
	}

	function escapeHtml(value) {
		return String(value || "").replace(/[&<>"']/g, function (char) {
			return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
		});
	}

	function bindCards(scope) {
		(scope || document).querySelectorAll("[data-mp-add]").forEach(function (button) {
			if (button.dataset.bound) return;
			button.dataset.bound = "1";
			button.addEventListener("click", function (event) {
				if (button.getAttribute("aria-disabled") === "true") {
					event.preventDefault();
					return;
				}
				event.preventDefault();
				if (button.getAttribute("aria-busy") === "true") return;
				// Busy spinner while saving, then a short "added" state.
				var text = button.querySelector("span");
				var original = text ? text.textContent : "";
				button.setAttribute("aria-busy", "true");
				post("market_place.storefront.add_to_cart", { item_code: button.getAttribute("data-item"), qty: 1 })
					.then(function (payload) {
						if (payload.exc || payload.exception) throw new Error("add failed");
						button.removeAttribute("aria-busy");
						button.classList.add("is-done");
						if (text) text.textContent = added + " ✓";
						window.setTimeout(function () {
							button.classList.remove("is-done");
							if (text) text.textContent = original;
						}, 1600);
						live(added);
						return refreshCart();
					})
					.catch(function () {
						button.removeAttribute("aria-busy");
						live("");
					});
			});
		});
		(scope || document).querySelectorAll("[data-mp-wish]").forEach(function (button) {
			if (button.dataset.bound) return;
			button.dataset.bound = "1";
			button.addEventListener("click", function () {
				var code = button.getAttribute("data-item");
				var remove = button.getAttribute("aria-pressed") === "true";
				var method = remove ? "remove_from_wishlist" : "add_to_wishlist";
				post("market_place.storefront." + method, { item_code: code })
					.then(function (payload) {
						if (payload.exc || payload.exception) throw new Error("wishlist failed");
						var codes = payload.message || [];
						wished = {};
						codes.forEach(function (item) { wished[item] = true; });
						setCount("[data-wish-count]", codes.length);
						markHearts(document);
						live(remove ? label("removed") : saved);
					})
					.catch(function () { live(""); });
			});
		});
	}
	bindCards(document);
	refreshCart();
	refreshWishlist();

	document.querySelectorAll("[data-mp-search]").forEach(function (input) {
		var list = document.getElementById(input.getAttribute("aria-controls"));
		if (!list) return;
		var timer = 0;
		var active = -1;
		var latest = "";

		function close() {
			list.hidden = true;
			list.innerHTML = "";
			active = -1;
			input.setAttribute("aria-expanded", "false");
			input.removeAttribute("aria-activedescendant");
		}

		function highlight(next) {
			var options = list.querySelectorAll("[role='option']");
			if (!options.length) return;
			active = (next + options.length) % options.length;
			options.forEach(function (option, index) {
				option.setAttribute("aria-selected", index === active ? "true" : "false");
			});
			input.setAttribute("aria-activedescendant", options[active].id);
		}

		// Wrap the typed text in <mark> when it appears as-is in the label.
		function markMatch(text, query) {
			var safe = escapeHtml(text);
			var at = text.toLowerCase().indexOf(query.toLowerCase());
			if (!query || at < 0) return safe;
			return escapeHtml(text.slice(0, at)) + "<mark>" + escapeHtml(text.slice(at, at + query.length)) + "</mark>"
				+ escapeHtml(text.slice(at + query.length));
		}

		function render(results, query) {
			if (!results.length && !query) return close();
			var paw = heartIcon("paw");
			var rows = results.map(function (row, index) {
				var image = row.type === "category"
					? '<span class="mp-suggest-thumb is-category" aria-hidden="true">' + paw + "</span>"
					: row.image ? '<img class="mp-suggest-thumb" src="' + escapeHtml(row.image) + '" alt="" loading="lazy">'
					: '<span class="mp-suggest-thumb" aria-hidden="true">' + paw + "</span>";
				var kind = row.type === "category" ? "<small>" + escapeHtml(label("category")) + "</small>" : "";
				return '<li role="option" id="mp-suggest-' + index + '" aria-selected="false">'
					+ '<a href="' + escapeHtml(row.href) + '" tabindex="-1">' + image
					+ '<span class="mp-suggest-label">' + markMatch(row.label, query) + "</span>" + kind + "</a></li>";
			});
			rows.push('<li role="option" id="mp-suggest-all" aria-selected="false" class="mp-suggest-all">'
				+ '<a href="/shop?q=' + encodeURIComponent(query) + '" tabindex="-1">'
				+ escapeHtml(label("all-results")) + " «" + escapeHtml(query) + "»</a></li>");
			list.innerHTML = rows.join("");
			list.hidden = false;
			active = -1;
			input.setAttribute("aria-expanded", "true");
		}

		input.addEventListener("input", function () {
			window.clearTimeout(timer);
			var query = input.value.trim();
			if (query.length < 2 || query.length > 60) return close();
			timer = window.setTimeout(function () {
				latest = query;
				get("market_place.storefront.search_suggest", { query: query })
					.then(function (payload) {
						if (latest === query) render(payload.message || [], query);
					})
					.catch(close);
			}, 250);
		});

		input.addEventListener("keydown", function (event) {
			if (list.hidden) return;
			if (event.key === "ArrowDown") { event.preventDefault(); highlight(active + 1); }
			else if (event.key === "ArrowUp") { event.preventDefault(); highlight(active - 1); }
			else if (event.key === "Escape") { close(); }
			else if (event.key === "Enter" && active >= 0) {
				var link = list.querySelectorAll("[role='option'] a")[active];
				if (link) { event.preventDefault(); window.location.href = link.href; }
			}
		});

		input.addEventListener("blur", function () {
			window.setTimeout(close, 150);
		});
	});

	// Quantity steppers: − / + within 1..999. In the cart a change saves itself.
	document.querySelectorAll("[data-mp-qty]").forEach(function (box) {
		var input = box.querySelector("input");
		var form = box.closest("form");
		var autosave = form && form.hasAttribute("data-mp-qty-form");
		var timer = 0;
		if (!input) return;
		function clamp(value) {
			var number = parseInt(String(value).replace(/[٠-٩]/g, function (d) { return "٠١٢٣٤٥٦٧٨٩".indexOf(d); }), 10);
			if (!number || number < 1) number = 1;
			return Math.min(number, 999);
		}
		function changed() {
			input.value = clamp(input.value);
			box.querySelector("[data-mp-qty-step='-1']").disabled = Number(input.value) <= 1;
			box.querySelector("[data-mp-qty-step='1']").disabled = Number(input.value) >= 999;
			if (!autosave) return;
			window.clearTimeout(timer);
			timer = window.setTimeout(function () {
				var submit = form.querySelector("[data-mp-qty-submit]");
				if (submit) submit.setAttribute("aria-busy", "true");
				form.submit();
			}, 700);
		}
		box.addEventListener("click", function (event) {
			var step = event.target.closest("[data-mp-qty-step]");
			if (!step) return;
			input.value = clamp(Number(input.value || 1) + Number(step.getAttribute("data-mp-qty-step")));
			changed();
		});
		input.addEventListener("change", changed);
		box.querySelector("[data-mp-qty-step='-1']").disabled = clamp(input.value) <= 1;
		// With JS the cart saves on change, so the Update button is not needed.
		if (autosave) {
			var submit = form.querySelector("[data-mp-qty-submit]");
			if (submit) submit.hidden = true;
		}
	});

	// Shop filters: a select applies at once. Price fields still use the Apply button.
	document.querySelectorAll("[data-mp-filters]").forEach(function (form) {
		form.addEventListener("change", function (event) {
			// requestSubmit runs the submit handler below; submit() would skip it.
			if (event.target.matches("[data-mp-autosubmit]")) {
				if (form.requestSubmit) form.requestSubmit();
				else form.submit();
			}
		});
		form.addEventListener("submit", function () {
			// Leave empty fields out of the URL.
			form.querySelectorAll("input[name], select[name]").forEach(function (field) {
				if (!field.value) field.disabled = true;
			});
		});
		var more = form.querySelector("[data-mp-filters-more]");
		var narrow = window.matchMedia("(max-width: 767px)");
		var hasActive = !!form.querySelector(".mp-filters-count");
		if (more && narrow.matches && !hasActive) more.open = false;
	});

	// Back to top: smooth unless the visitor asked for reduced motion. Focus moves to the top too.
	document.querySelectorAll("[data-mp-to-top]").forEach(function (link) {
		link.addEventListener("click", function (event) {
			event.preventDefault();
			window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
			var top = document.getElementById("mp-top");
			if (top) top.focus({ preventScroll: true });
		});
	});

	// "Read more" appears only when the SEO text is actually clamped.
	document.querySelectorAll("[data-mp-more]").forEach(function (button) {
		var seo = document.getElementById(button.getAttribute("aria-controls"));
		if (!seo) return;
		button.hidden = seo.scrollHeight <= seo.clientHeight + 2;
		button.addEventListener("click", function () {
			var open = seo.classList.toggle("is-open");
			button.setAttribute("aria-expanded", open ? "true" : "false");
			button.textContent = open ? (button.getAttribute("data-less") || button.textContent) : (button.getAttribute("data-more") || button.textContent);
		});
	});
})();
