// Copyright (c) 2026, Frappe and contributors
// For license information, please see license.txt

frappe.ui.form.on("Shopware Storefront", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Fetch Shopware Mapping"), () => {
			frappe.call({
				doc: frm.doc,
				method: "fetch_shopware_mapping",
				callback: (r) => {
					if (!r.exc) {
						refresh_field("sales_channel_id");
						refresh_field("domains");
					}
				},
			});
		});
	},
});
