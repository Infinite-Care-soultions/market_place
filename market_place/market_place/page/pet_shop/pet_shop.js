frappe.pages["pet-shop"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Pet Shop"),
		single_column: true,
	});
	frappe.breadcrumbs.add("Market Place");
	wrapper.pet_shop = new market_place.PetShopBuilder(page);
};

frappe.provide("market_place");

market_place.PetShopBuilder = class PetShopBuilder {
	constructor(page) {
		this.page = page;
		this.page_key = "home";
		this.selected = null;
		this.width = "desktop";
		this.preview_lang = "ar";
		this.make();
		this.load();
	}

	make() {
		this.page.set_primary_action(__("Publish"), () => this.publish());
		this.page.set_secondary_action(__("Save draft"), () => this.save_draft());
		this.page.add_inner_button(__("Reset page"), () => this.reset_page());
		this.body = $(`
			<div class="mp-builder">
				<div class="mp-builder-card">
					<h3>${__("Pages")}</h3>
					<div class="mp-page-list"></div>
					<h3>${__("Theme")}</h3>
					<div class="mp-theme"></div>
				</div>
				<div class="mp-builder-card">
					<h3>${__("Sections")}</h3>
					<div class="mp-section-list"></div>
					<button class="btn btn-default btn-sm mp-add">${__("Add section")}</button>
					<h3>${__("Properties")}</h3>
					<div class="mp-properties"></div>
				</div>
				<div class="mp-builder-card">
					<h3>${__("Preview")}</h3>
					<button class="btn btn-default btn-sm" data-width="desktop">${__("Desktop")}</button>
					<button class="btn btn-default btn-sm" data-width="mobile">${__("Mobile")}</button>
					<button class="btn btn-default btn-sm" data-preview-lang="ar">العربية</button>
					<button class="btn btn-default btn-sm" data-preview-lang="en">English</button>
					<div class="mp-preview-frame"><iframe title="${__("Shop preview")}"></iframe></div>
				</div>
			</div>
		`).appendTo(this.page.main);
		this.body.on("click", "[data-page]", (event) => {
			this.page_key = $(event.currentTarget).attr("data-page");
			this.selected = null;
			this.render();
		});
		this.body.on("click", "[data-section]", (event) => {
			if ($(event.target).closest("button").length && !$(event.target).hasClass("mp-pick")) {
				return;
			}
			this.selected = $(event.currentTarget).attr("data-section");
			this.render_properties();
		});
		this.body.on("click", ".mp-add", () => this.add_section());
		this.body.on("click", "[data-width]", (event) => {
			this.width = $(event.currentTarget).attr("data-width");
			this.refresh_preview();
		});
		this.body.on("click", "[data-preview-lang]", (event) => {
			this.preview_lang = $(event.currentTarget).attr("data-preview-lang");
			this.refresh_preview();
		});
		this.body.on("change", "[data-theme='english_enabled']", () => this.sync_language());
		$(`
			<div class="mp-assistant">
				<h3>${__("Assistant")}</h3>
				<div class="mp-assistant-log" aria-live="polite"></div>
				<textarea class="mp-assistant-input" maxlength="500" rows="3" placeholder="${__("Ask to change a color, the font size, or the content of a section")}"></textarea>
				<button type="button" class="btn btn-primary btn-sm mp-ask">${__("Apply")}</button>
			</div>
		`).appendTo(this.body.find(".mp-preview-frame").parent());
		this.body.on("click", ".mp-ask", () => this.ask_assistant());
		$(`
			<div class="mp-builder-card mp-orders">
				<h3>${__("Website orders")}</h3>
				<input type="date" data-order-from>
				<input type="date" data-order-to>
				<select data-order-status>
					<option value="">${__("Status")}</option>
					<option>Draft</option>
					<option>To Deliver and Bill</option>
					<option>Completed</option>
					<option>Cancelled</option>
				</select>
				<button class="btn btn-default btn-sm mp-load-orders">${__("Refresh")}</button>
				<div class="mp-order-list"></div>
			</div>
		`).appendTo(this.page.main.parent());
		this.page.main.parent().on("click", ".mp-load-orders", () => this.load_orders());
		this.page.main.parent().on("click", "[data-confirm]", (event) => {
			this.order_action("confirm_order", $(event.currentTarget).attr("data-confirm"));
		});
		this.page.main.parent().on("click", "[data-cancel]", (event) => {
			this.order_action("cancel_order", $(event.currentTarget).attr("data-cancel"));
		});
	}

	load() {
		frappe.call({ method: "market_place.builder.get_builder_state" }).then((response) => {
			this.state = response.message;
			this.render();
			this.load_orders();
		});
	}

	load_orders() {
		const root = this.page.main.parent();
		frappe.call({
			method: "market_place.checkout.list_orders",
			args: {
				from_date: root.find("[data-order-from]").val(),
				to_date: root.find("[data-order-to]").val(),
				status: root.find("[data-order-status]").val(),
			},
		}).then((response) => {
			const list = root.find(".mp-order-list").empty();
			const whatsapp = response.message.whatsapp;
			(response.message.orders || []).forEach((order) => {
				const row = $(`<div class="mp-field"></div>`).appendTo(list);
				const link = $(`<a></a>`).attr("href", `/app/sales-order/${order.name}`).text(order.name);
				row.append(link);
				row.append(` ${order.customer_name || ""} · ${order.customer_phone || ""} · ${order.governorate || ""} · ${order.transaction_date || ""} · ${order.grand_total} · ${order.status}`);
				if (whatsapp) {
					row.append(` <a href="${whatsapp}" target="_blank">${__("WhatsApp")}</a>`);
				}
				if (order.docstatus === 0) {
					$(`<button class="btn btn-default btn-xs" data-confirm="${order.name}">${__("Confirm")}</button>`).appendTo(row);
				}
				if (order.docstatus === 1) {
					$(`<button class="btn btn-default btn-xs" data-cancel="${order.name}">${__("Cancel")}</button>`).appendTo(row);
				}
			});
		});
	}

	order_action(method, name) {
		frappe.call({ method: `market_place.checkout.${method}`, args: { name } }).then(() => this.load_orders());
	}

	render() {
		this.render_pages();
		this.render_theme();
		this.render_sections();
		this.render_properties();
		this.sync_language();
		this.refresh_preview();
	}

	render_pages() {
		const list = this.body.find(".mp-page-list").empty();
		(this.state.pages || []).forEach((page) => {
			const active = page.page_key === this.page_key ? " is-active" : "";
			$(`<button class="btn btn-default btn-sm mp-pick${active}" data-page="${page.page_key}"></button>`)
				.text(`${page.route} · ${page.page_key}`)
				.appendTo(list);
		});
	}

	render_theme() {
		const theme = this.state.theme || {};
		const box = this.body.find(".mp-theme").empty();
		this.render_warnings(box, this.state.theme_warnings || []);
		this.theme_input(box, "shop_name_ar", __("Shop name (Arabic)"), theme.shop_name_ar);
		this.theme_input(box, "shop_name_en", __("Shop name (English)"), theme.shop_name_en, true);
		["primary_color", "secondary_color", "accent_color", "background_color", "text_color", "button_text_color"].forEach(
			(field) => {
				const row = $(`<div class="mp-field"><label>${frappe.model.unscrub(field)}</label></div>`).appendTo(box);
				$(`<input type="color" data-theme="${field}">`).val(theme[field] || "#000000").appendTo(row);
			}
		);
		this.theme_select(box, "heading_font", __("Heading font"), this.state.fonts, theme.heading_font);
		this.theme_select(box, "body_font", __("Body font"), this.state.fonts, theme.body_font);
		this.theme_select(box, "border_radius", __("Radius"), this.state.radii, theme.border_radius);
		this.theme_select(box, "button_style", __("Button"), this.state.button_styles, theme.button_style);
		const size = $(`<div class="mp-field"><label>${__("Base font size")}</label></div>`).appendTo(box);
		$(`<input type="number" min="14" max="20" data-theme="base_font_size">`).val(theme.base_font_size || 16).appendTo(size);
		const english = $(`<div class="mp-field"></div>`).appendTo(box);
		$(`<label><input type="checkbox" data-theme="english_enabled"> ${__("English enabled")}</label>`)
			.find("input")
			.prop("checked", !!theme.english_enabled)
			.end()
			.appendTo(english);
	}

	theme_input(box, field, label, value, english) {
		const row = $(`<div class="mp-field ${english ? "mp-en" : ""}"><label></label></div>`);
		row.find("label").text(label);
		$(`<input type="text" data-theme="${field}">`).val(value || "").appendTo(row);
		box.append(row);
	}

	theme_select(box, field, label, options, value) {
		const row = $(`<div class="mp-field"><label></label><select data-theme="${field}"></select></div>`);
		row.find("label").text(label);
		(options || []).forEach((option) => {
			row.find("select").append($("<option></option>").val(option).text(option));
		});
		row.find("select").val(value);
		box.append(row);
	}

	render_sections() {
		const list = this.body.find(".mp-section-list").empty();
		[
			[this.state.header, "header"],
			[this.state.footer, "footer"],
		].forEach(([row, key]) => {
			if (!row) {
				return;
			}
			this.section_button(list, row, key);
		});
		((this.state.sections || {})[this.page_key] || []).forEach((row) => {
			this.section_button(list, row);
		});
	}

	section_button(list, row, global_key) {
		const active = this.selected === row.name ? " is-active" : "";
		const item = $(`<div data-section="${row.name}"></div>`).appendTo(list);
		$(`<button class="btn btn-default btn-sm mp-pick${active}"></button>`)
			.text(this.section_label(row) + (row.hidden ? ` (${__("hidden")})` : ""))
			.appendTo(item);
		if ((row.warnings || []).length) {
			$(`<span class="mp-warning-badge"></span>`)
				.text(`⚠ ${row.warnings.length}`)
				.attr("title", row.warnings.join("\n"))
				.appendTo(item);
		}
		if (!global_key) {
			$(`<button class="btn btn-default btn-xs" data-move="up">${__("Up")}</button>`)
				.on("click", () => this.move(row.name, "up"))
				.appendTo(item);
			$(`<button class="btn btn-default btn-xs" data-move="down">${__("Down")}</button>`)
				.on("click", () => this.move(row.name, "down"))
				.appendTo(item);
			$(`<button class="btn btn-default btn-xs" data-hide="1"></button>`)
				.text(row.hidden ? __("Show") : __("Hide"))
				.on("click", () => this.hide(row.name, row.hidden ? 0 : 1))
				.appendTo(item);
			$(`<button class="btn btn-default btn-xs">${__("Remove")}</button>`)
				.on("click", () => this.remove(row.name))
				.appendTo(item);
		}
	}

	render_properties() {
		const box = this.body.find(".mp-properties").empty();
		const page = (this.state.pages || []).find((row) => row.page_key === this.page_key);
		if (page) {
			const locked = page.page_key === "home" || page.page_key === "shop";
			const enabled = $(`<div class="mp-field"><label><input type="checkbox" data-page-field="enabled"> ${__("Enabled")}</label></div>`);
			enabled.find("input").prop("checked", !!page.enabled).prop("disabled", locked);
			box.append(enabled);
			["seo_title_ar", "seo_description_ar"].forEach((field) => this.page_input(box, field, page[field], false));
			["seo_title_en", "seo_description_en"].forEach((field) => this.page_input(box, field, page[field], true));
		}
		const section = this.selected_section();
		if (!section) {
			return;
		}
		$(`<h4 class="mp-section-title"></h4>`).text(this.section_label(section)).appendTo(box);
		this.render_warnings(box, section.warnings || []);
		const definition = (this.state.component_types || []).find((row) => row.type_key === section.component_type);
		(definition?.field_definitions || []).forEach((field) => {
			if (field.value_type === "group") {
				this.group_field(box, section, field);
			} else if (field.repeatable) {
				this.repeatable_field(box, section, field);
			} else {
				this.field_input(box, section, field, field.key, "");
			}
		});
		this.sync_language();
	}

	render_warnings(box, warnings) {
		if (!warnings.length) {
			return;
		}
		const list = $(`<div class="mp-warnings" role="status"></div>`).appendTo(box);
		$(`<strong></strong>`).text(__("Check before publishing")).appendTo(list);
		const items = $("<ul></ul>").appendTo(list);
		warnings.forEach((message) => $("<li></li>").text(message).appendTo(items));
	}

	page_input(box, field, value, english) {
		const row = $(`<div class="mp-field ${english ? "mp-en" : ""}"><label></label></div>`);
		row.find("label").text(frappe.model.unscrub(field));
		$(`<input type="text" data-page-field="${field}">`).val(value || "").appendTo(row);
		box.append(row);
	}

	// One field, scalar or a child of a group row. `field_key` is "slides.headline" for a child.
	field_input(box, section, field, field_key, row_key) {
		const row = this.content_row(section, field_key, row_key);
		const translatable = field.translatable !== false;
		const wrap = $(`<div class="mp-field"></div>`)
			.attr({
				"data-field": field_key,
				"data-row": row_key,
				"data-type": field.value_type,
				"data-translatable": translatable ? "1" : "0",
			})
			.appendTo(box);
		$("<label></label>")
			.text(__(field.label) + (field.required ? " *" : ""))
			.appendTo(wrap);
		const value = (language) => (row[language] || {})[this.column_for(field.value_type)] || "";
		const type = field.value_type;
		if (type === "image") {
			this.image_input(wrap, row);
		} else if (type === "select") {
			this.select_input(wrap, field.select_options || [], value("ar"));
		} else if (type === "icon") {
			this.icon_input(wrap, value("ar"));
		} else if (["item_group", "brand", "product"].includes(type)) {
			this.link_input(wrap, type, value("ar"));
		} else {
			const languages = translatable ? ["ar", "en"] : ["ar"];
			languages.forEach((language) => this.text_input(wrap, field, language, value(language)));
		}
		return wrap;
	}

	text_input(wrap, field, language, value) {
		const part = this.part_for(field.value_type);
		const line = $(`<div class="mp-lang-row ${language === "en" ? "mp-en" : ""}"></div>`).appendTo(wrap);
		if (field.translatable !== false) {
			$(`<span class="mp-lang-tag"></span>`).text(language === "ar" ? "ع" : "EN").appendTo(line);
		}
		const input = field.value_type === "rich" ? $("<textarea rows='4'></textarea>") : $(`<input type="text">`);
		input.attr({ "data-part": part, "data-lang": language, dir: language === "ar" ? "rtl" : "ltr" }).val(value).appendTo(line);
		const max = Number(field.max_length) || 0;
		if (max && field.value_type !== "rich") {
			input.attr("maxlength", max);
			const counter = $(`<small class="mp-counter"></small>`).appendTo(line);
			const update = () => {
				const length = (input.val() || "").length;
				counter.text(`${length}/${max}`).toggleClass("is-full", length >= max);
			};
			input.on("input", update);
			update();
		}
	}

	image_input(wrap, row) {
		const ar = row.ar || {};
		const en = row.en || {};
		const line = $(`<div class="mp-image-row"></div>`).appendTo(wrap);
		const thumb = $(`<img class="mp-thumb" alt="">`).appendTo(line);
		const input = $(`<input type="text" data-part="image" data-lang="ar" placeholder="${__("Image URL")}">`)
			.val(ar.image_value || "")
			.appendTo(line);
		const show = () => {
			const src = input.val();
			thumb.attr("src", src || "").toggle(!!src);
		};
		input.on("change input", show);
		show();
		$(`<button class="btn btn-default btn-xs" type="button">${__("Upload")}</button>`)
			.on("click", () => this.upload(input, show))
			.appendTo(line);
		[
			["ar", ar.image_alt_text, __("Alt text (Arabic)")],
			["en", en.image_alt_text, __("Alt text (English)")],
		].forEach(([language, alt, placeholder]) => {
			$(`<input type="text" data-part="alt" data-lang="${language}" class="${language === "en" ? "mp-en" : ""}">`)
				.attr({ placeholder, dir: language === "ar" ? "rtl" : "ltr" })
				.val(alt || "")
				.appendTo(wrap);
		});
	}

	select_input(wrap, options, value) {
		const select = $(`<select data-part="select" data-lang="ar"></select>`).appendTo(wrap);
		select.append($("<option></option>").val("").text(__("Choose…")));
		options.forEach((option) => select.append($("<option></option>").val(option).text(__(frappe.model.unscrub(option)))));
		select.val(value || "");
	}

	icon_input(wrap, value) {
		const hidden = $(`<input type="hidden" data-part="select" data-lang="ar">`).val(value || "").appendTo(wrap);
		const grid = $(`<div class="mp-icon-grid" role="radiogroup"></div>`).appendTo(wrap);
		(this.state.icons || []).forEach((icon) => {
			$(`<button type="button" class="mp-icon-choice" role="radio"></button>`)
				.attr({ title: icon, "aria-label": icon, "aria-checked": icon === value ? "true" : "false", "data-icon": icon })
				.append($("<img alt=''>").attr("src", `/assets/market_place/icons/${icon}.svg`))
				.on("click", (event) => {
					hidden.val(icon);
					grid.find("[data-icon]").attr("aria-checked", "false");
					$(event.currentTarget).attr("aria-checked", "true");
				})
				.appendTo(grid);
		});
	}

	link_input(wrap, type, value) {
		const options = { item_group: "Item Group", brand: "Brand", product: "Item" }[type];
		const df = { fieldtype: "Link", fieldname: `${type}_${frappe.utils.get_random(6)}`, options, label: "" };
		if (type === "product") {
			// Only Items the public catalog lists.
			df.get_query = () => ({ filters: { disabled: 0, is_sales_item: 1, show_on_website: 1 } });
		}
		const holder = $(`<div class="mp-link"></div>`).appendTo(wrap);
		const control = frappe.ui.form.make_control({ parent: holder, df, render_input: true, only_input: true });
		control.$input.attr({ "data-part": "select", "data-lang": "ar", placeholder: __("Search {0}", [__(options)]) });
		control.set_value(value || "");
	}

	group_field(box, section, field) {
		const min = Number(field.min_rows) || 0;
		const max = Number(field.max_rows) || 0;
		const group = $(`<fieldset class="mp-group"></fieldset>`).attr({ "data-group": field.key, "data-min": min, "data-max": max }).appendTo(box);
		const legend = $("<legend></legend>").appendTo(group);
		$("<span></span>").text(__(field.label) + (field.required ? " *" : "")).appendTo(legend);
		$(`<small class="mp-group-count"></small>`).appendTo(legend);
		const rows = $(`<div class="mp-group-rows"></div>`).appendTo(group);
		this.group_row_keys(section, field.key).forEach((row_key) => this.group_row(rows, section, field, row_key));
		$(`<button class="btn btn-default btn-xs mp-group-add" type="button"></button>`)
			.text(__("Add {0}", [__(field.label)]))
			.on("click", () => {
				this.group_row(rows, section, field, frappe.utils.get_random(10));
				this.update_group(group);
				rows.children().last().find("input, select, textarea").first().trigger("focus");
			})
			.appendTo(group);
		this.update_group(group);
	}

	group_row(rows, section, field, row_key) {
		const card = $(`<div class="mp-group-row"></div>`).attr("data-row-key", row_key).appendTo(rows);
		const bar = $(`<div class="mp-group-bar"></div>`).appendTo(card);
		$(`<strong class="mp-group-index"></strong>`).appendTo(bar);
		[
			["up", "↑", __("Move up")],
			["down", "↓", __("Move down")],
			["remove", "✕", __("Remove")],
		].forEach(([action, text, title]) => {
			$(`<button type="button" class="btn btn-default btn-xs"></button>`)
				.attr({ "data-row-action": action, title, "aria-label": title })
				.text(text)
				.on("click", () => this.group_action(card, action))
				.appendTo(bar);
		});
		(field.fields || []).forEach((child) => this.field_input(card, section, child, `${field.key}.${child.key}`, row_key));
		this.sync_language();
	}

	group_action(card, action) {
		const group = card.closest(".mp-group");
		if (action === "up" && card.prev().length) {
			card.insertBefore(card.prev());
		} else if (action === "down" && card.next().length) {
			card.insertAfter(card.next());
		} else if (action === "remove") {
			card.remove();
		}
		this.update_group(group);
	}

	// Keep the counter, row numbers, and button states in line with the min/max limits.
	update_group(group) {
		const min = Number(group.attr("data-min")) || 0;
		const max = Number(group.attr("data-max")) || 0;
		const cards = group.find(".mp-group-row");
		const count = cards.length;
		group.find(".mp-group-count").text(max ? ` ${count}/${max}` : ` ${count}`);
		group.toggleClass("is-short", count < min).toggleClass("is-over", !!max && count > max);
		group.find(".mp-group-add").prop("disabled", !!max && count >= max);
		cards.each((index, element) => {
			const card = $(element);
			card.find(".mp-group-index").text(`#${index + 1}`);
			card.find("[data-row-action='up']").prop("disabled", index === 0);
			card.find("[data-row-action='down']").prop("disabled", index === count - 1);
			card.find("[data-row-action='remove']").prop("disabled", count <= min);
		});
	}

	group_row_keys(section, group_key) {
		const prefix = `${group_key}.`;
		const order = {};
		(section.contents || []).forEach((row, index) => {
			if ((row.field_key || "").startsWith(prefix) && !(row.row_key in order)) {
				order[row.row_key] = [Number(row.sort_order) || 0, index];
			}
		});
		return Object.keys(order).sort((a, b) => order[a][0] - order[b][0] || order[a][1] - order[b][1]);
	}

	// Legacy flat repeaters (one value per row, no child fields).
	repeatable_field(box, section, field) {
		const keys = [];
		(section.contents || []).forEach((row) => {
			if (row.field_key === field.key && row.row_key && !keys.includes(row.row_key)) {
				keys.push(row.row_key);
			}
		});
		const rows = $(`<div></div>`).appendTo(box);
		keys.forEach((row_key) => this.field_input(rows, section, field, field.key, row_key));
		$(`<button class="btn btn-default btn-xs" type="button">${__("Add row")}</button>`)
			.on("click", () => {
				this.field_input(rows, section, field, field.key, frappe.utils.get_random(10));
				this.sync_language();
			})
			.appendTo(box);
	}

	content_row(section, field_key, row_key) {
		const grouped = { ar: {}, en: {} };
		(section.contents || []).forEach((row) => {
			if (row.field_key === field_key && (row.row_key || "") === (row_key || "")) {
				grouped[row.language] = row;
			}
		});
		return grouped;
	}

	part_for(value_type) {
		if (["select", "icon", "item_group", "brand", "product"].includes(value_type)) {
			return "select";
		}
		return { text: "text", rich: "rich", image: "image", link: "link" }[value_type] || "text";
	}

	column_for(value_type) {
		return {
			text: "text_value",
			rich: "rich_value",
			image: "image_value",
			link: "link_value",
		}[this.part_for(value_type)] || "select_value";
	}

	section_label(section) {
		const type = (this.state.component_types || []).find((row) => row.type_key === section.component_type);
		return type ? __(type.title) : section.component_type;
	}

	selected_section() {
		if (!this.selected) {
			return null;
		}
		if (this.state.header && this.state.header.name === this.selected) {
			return this.state.header;
		}
		if (this.state.footer && this.state.footer.name === this.selected) {
			return this.state.footer;
		}
		return ((this.state.sections || {})[this.page_key] || []).find((row) => row.name === this.selected) || null;
	}

	sync_language() {
		const enabled = this.body.find("[data-theme='english_enabled']").is(":checked");
		this.body.find(".mp-en").toggle(!!enabled);
		this.body.find("[data-preview-lang='en']").prop("disabled", !enabled);
		if (!enabled && this.preview_lang === "en") {
			this.preview_lang = "ar";
		}
	}

	ask_assistant() {
		const input = this.body.find(".mp-assistant-input");
		const message = (input.val() || "").trim();
		if (!message) {
			this._assistant_note(__("Describe the change you want"));
			return;
		}
		const button = this.body.find(".mp-ask").prop("disabled", true);
		const request = frappe.call({
			method: "market_place.assistant.suggest_changes",
			args: { message, page_key: this.page_key },
			error_handlers: {
				ValidationError: (response) => this._assistant_server_message(response),
				PermissionError: (response) => this._assistant_server_message(response),
			},
		});
		request.done((response) => {
			const reply = response.message || {};
			const arabic = /[\u0600-\u06FF]/.test(message) || (frappe.boot.lang || "").startsWith("ar");
			const text = arabic ? reply.reply_ar || reply.reply_en : reply.reply_en || reply.reply_ar;
			this._assistant_note(text || __("Saved"));
			input.val("");
			this.load();
		});
		request.always(() => {
			button.prop("disabled", false);
		});
	}

	_assistant_note(text) {
		$("<p></p>").text(text || "").appendTo(this.body.find(".mp-assistant-log"));
	}

	_assistant_server_message(response) {
		let text = __("The change was not saved");
		try {
			const messages = JSON.parse((response && response._server_messages) || "[]");
			const parsed = messages.map((item) => (JSON.parse(item) || {}).message || "").filter(Boolean);
			if (parsed.length) {
				text = parsed.join(" ");
			}
		} catch (error) {
			text = __("The change was not saved");
		}
		this._assistant_note(text);
	}

	refresh_preview() {
		const frame = this.body.find(".mp-preview-frame");
		frame.toggleClass("is-mobile", this.width === "mobile");
		this.body.find("[data-width]").each((_, button) => {
			$(button).toggleClass("is-active", $(button).attr("data-width") === this.width);
		});
		this.body.find("[data-preview-lang]").each((_, button) => {
			$(button).toggleClass("is-active", $(button).attr("data-preview-lang") === this.preview_lang);
		});
		frame.find("iframe").attr(
			"src",
			`/builder-preview?page=${encodeURIComponent(this.page_key)}&lang=${this.preview_lang}&t=${Date.now()}`
		);
	}

	theme_values() {
		const values = {};
		this.body.find("[data-theme]").each((_, input) => {
			const $input = $(input);
			const field = $input.attr("data-theme");
			values[field] = input.type === "checkbox" ? ($input.is(":checked") ? 1 : 0) : $input.val();
		});
		return values;
	}

	page_values() {
		const values = {};
		this.body.find("[data-page-field]").each((_, input) => {
			const $input = $(input);
			values[$input.attr("data-page-field")] = input.type === "checkbox" ? ($input.is(":checked") ? 1 : 0) : $input.val();
		});
		return values;
	}

	// Read the panel back into content rows. DOM order is the saved order.
	collect_contents(root) {
		const contents = [];
		root.find("[data-field]").each((_, element) => {
			const $field = $(element);
			const card = $field.closest(".mp-group-row");
			const sort_order = card.length ? card.index() : 0;
			const translatable = $field.attr("data-translatable") !== "0";
			const type = $field.attr("data-type");
			// Images keep one file on the Arabic row and alt text per language.
			const languages = translatable || type === "image" ? ["ar", "en"] : ["ar"];
			const read = (part, language) => $field.find(`[data-part='${part}'][data-lang='${language}']`).val() || "";
			languages.forEach((language) => {
				contents.push({
					field_key: $field.attr("data-field"),
					row_key: $field.attr("data-row") || "",
					language,
					sort_order,
					text_value: read("text", language),
					rich_value: read("rich", language),
					image_value: read("image", language),
					image_alt_text: read("alt", language),
					link_value: read("link", language),
					select_value: read("select", language),
				});
			});
		});
		return contents;
	}

	save_draft() {
		const section = this.selected_section();
		const calls = [
			frappe.call({
				method: "market_place.builder.save_theme",
				args: { values: this.theme_values() },
			}),
			frappe.call({
				method: "market_place.builder.save_page",
				args: { page_key: this.page_key, values: this.page_values() },
			}),
		];
		const contents = section ? this.collect_contents(this.body.find(".mp-properties")) : [];
		if (section && !contents.length) {
			frappe.msgprint(__("The section fields are not on the page yet. Reload the builder before saving."));
			return Promise.resolve();
		}
		if (section && (section.component_type === "header" || section.component_type === "footer")) {
			calls.push(
				frappe.call({
					method: "market_place.builder.save_global",
					args: { component_type: section.component_type, contents },
				})
			);
		} else if (section) {
			calls.push(
				frappe.call({
					method: "market_place.builder.save_draft",
					args: {
						page_key: this.page_key,
						sections: [{ name: section.name, contents }],
					},
				})
			);
		}
		return Promise.all(calls).then(() => this.load());
	}

	publish() {
		this.save_draft().then(() => {
			frappe.call({ method: "market_place.builder.publish_site" }).then(() => {
				frappe.show_alert({ message: __("Shop published"), indicator: "green" });
				this.refresh_preview();
			});
		});
	}

	reset_page() {
		frappe.confirm(__("Reset this page to the shipped content?"), () => {
			frappe.call({
				method: "market_place.builder.reset_page",
				args: { page_key: this.page_key },
			}).then(() => this.load());
		});
	}

	add_section() {
		const types = (this.state.component_types || []).filter((row) => {
			if (!row.allowed_pages) {
				return false;
			}
			return row.allowed_pages.split(",").map((page) => page.trim()).includes(this.page_key);
		});
		const dialog = new frappe.ui.Dialog({
			title: __("Add section"),
			fields: [{ fieldname: "component_type", fieldtype: "Select", label: __("Section"), options: types.map((row) => row.type_key).join("\n"), reqd: 1 }],
			primary_action: (values) => {
				frappe.call({
					method: "market_place.builder.add_section",
					args: { page_key: this.page_key, component_type: values.component_type },
				}).then(() => {
					dialog.hide();
					this.load();
				});
			},
		});
		dialog.show();
	}

	move(name, direction) {
		frappe.call({
			method: "market_place.builder.move_section",
			args: { name, direction },
		}).then(() => this.load());
	}

	hide(name, hidden) {
		frappe.call({
			method: "market_place.builder.set_section_hidden",
			args: { name, hidden },
		}).then(() => this.load());
	}

	remove(name) {
		frappe.call({ method: "market_place.builder.remove_section", args: { name } }).then(() => {
			this.selected = null;
			this.load();
		});
	}

	upload(input, done) {
		const picker = document.createElement("input");
		picker.type = "file";
		picker.accept = "image/png,image/jpeg,image/webp";
		picker.onchange = () => {
			const file = picker.files && picker.files[0];
			if (!file) {
				return;
			}
			if (file.size > 2 * 1024 * 1024) {
				frappe.msgprint(__("Image must be 2 MB or smaller"));
				return;
			}
			const reader = new FileReader();
			reader.onload = () => {
				frappe.call({
					method: "market_place.builder.upload_builder_image",
					args: { filename: file.name, filedata: reader.result },
				}).then((response) => {
					input.val(response.message.image_value);
					if (done) {
						done();
					}
				});
			};
			reader.readAsDataURL(file);
		};
		picker.click();
	}
};
