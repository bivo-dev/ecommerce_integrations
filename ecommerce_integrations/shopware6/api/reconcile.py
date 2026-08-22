"""Link pre-existing ERPNext Items to Shopware products/variants by SKU."""

import frappe

from ecommerce_integrations.shopware6.api.product import list_products
from ecommerce_integrations.shopware6.constants import SHOPWARE_PRODUCT_ID_FIELD, SHOPWARE_VARIANT_ID_FIELD


def reconcile_items(shopware_account: str) -> dict:
	"""Link ERPNext Items that already existed before any Shopware import to their
	matching Shopware product/variant, by item_code == productNumber. Only sets the
	Shopware ID custom field - no other Item field is touched, and already-linked
	Items are left untouched.

	Returns {"linked": int, "not_found": int, "already_linked": int}.
	"""
	products = list_products(shopware_account)

	sku_map: dict[str, tuple[str, bool]] = {}
	for product in products:
		code = product.get("productNumber")
		if code:
			sku_map[code] = (product["id"], False)
		for child in product.get("children") or []:
			child_code = child.get("productNumber")
			if child_code:
				sku_map[child_code] = (child["id"], True)

	already_linked = len(
		frappe.get_all(
			"Item",
			or_filters={SHOPWARE_PRODUCT_ID_FIELD: ["is", "set"], SHOPWARE_VARIANT_ID_FIELD: ["is", "set"]},
			pluck="name",
		)
	)

	candidates = frappe.get_all(
		"Item",
		filters=[
			[SHOPWARE_PRODUCT_ID_FIELD, "in", ["", None]],
			[SHOPWARE_VARIANT_ID_FIELD, "in", ["", None]],
		],
		fields=["name", "item_code"],
	)

	linked = 0
	not_found = 0
	for item in candidates:
		match = sku_map.get(item.item_code)
		if not match:
			not_found += 1
			continue
		shopware_id, is_variant = match
		field = SHOPWARE_VARIANT_ID_FIELD if is_variant else SHOPWARE_PRODUCT_ID_FIELD
		frappe.db.set_value("Item", item.name, field, shopware_id, update_modified=False)
		linked += 1

	frappe.db.commit()

	return {"linked": linked, "not_found": not_found, "already_linked": already_linked}
