// Copyright (c) 2026, Frappe and contributors
// For license information, please see license.txt

frappe.ui.form.on("Shopware Storefront", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Fetch Sales Channel ID"), () => {
			frappe.call({
				doc: frm.doc,
				method: "fetch_sales_channel_id",
				callback: (r) => {
					if (!r.exc) refresh_field("sales_channel_id");
				},
			});
		});
	},
});
