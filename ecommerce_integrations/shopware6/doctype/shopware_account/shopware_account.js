// Copyright (c) 2026, Frappe and contributors
// For license information, please see license.txt

frappe.ui.form.on("Shopware Account", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Test Connection"), () => {
			frappe.call({ doc: frm.doc, method: "test_connection" });
		});
		frm.add_custom_button(__("Import Categories"), () => {
			frappe.call({ doc: frm.doc, method: "import_categories" });
		});
		frm.add_custom_button(__("Import Products"), () => {
			frappe.call({ doc: frm.doc, method: "import_products" });
		});
		frm.add_custom_button(__("Reconcile Items"), () => {
			frappe.call({ doc: frm.doc, method: "reconcile_items" });
		});
		frm.add_custom_button(__("Push Items"), () => {
			frappe.call({ doc: frm.doc, method: "push_items" });
		});
		frm.add_custom_button(__("Push Descriptions"), () => {
			frappe.call({ doc: frm.doc, method: "push_translations" });
		});
		frm.add_custom_button(__("Push Prices"), () => {
			frappe.call({ doc: frm.doc, method: "push_prices" });
		});
		frm.add_custom_button(__("Push Variants"), () => {
			frappe.call({ doc: frm.doc, method: "push_variants" });
		});
		frm.add_custom_button(__("Push Stock"), () => {
			frappe.call({ doc: frm.doc, method: "push_stock" });
		});
	},
});
