"""Import Shopware 6 products as ERPNext Items."""

import frappe
import requests

from ecommerce_integrations.shopware6.api.auth import (
	REQUEST_TIMEOUT,
	ShopwareAuthError,
	build_url,
	get_access_token,
)
from ecommerce_integrations.shopware6.constants import SHOPWARE_CATEGORY_ID_FIELD, SHOPWARE_PRODUCT_ID_FIELD

PRODUCT_SEARCH_ENDPOINT = "/api/search/product"
PAGE_SIZE = 100
FALLBACK_ITEM_GROUP = "All Item Groups"
DEFAULT_STOCK_UOM = "Nos"


def list_products(shopware_account: str) -> list[dict]:
	"""Return all Shopware products (id, productNumber, name, description, categories)
	for the given account."""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, PRODUCT_SEARCH_ENDPOINT)

	products = []
	page = 1
	while True:
		try:
			response = requests.post(
				url,
				json={"page": page, "limit": PAGE_SIZE, "associations": {"categories": {}}},
				# Without this, Shopware returns JSON:API format (fields nested under
				# "attributes") instead of the flat shape this module expects.
				headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
				timeout=REQUEST_TIMEOUT,
			)
			response.raise_for_status()
		except requests.exceptions.RequestException as e:
			frappe.log_error(title="Shopware Product: Fetch Failed", message=f"Account: {shopware_account}\n{e}")
			raise ShopwareAuthError(f"Could not fetch products from Shopware: {e}") from e

		page_data = response.json().get("data", [])
		products.extend(page_data)
		if len(page_data) < PAGE_SIZE:
			break
		page += 1

	return products


def import_products(shopware_account: str) -> dict:
	"""Import Shopware products as ERPNext Items, linked to already-imported Item Groups.

	Returns {"created": int, "skipped": int}.
	"""
	products = list_products(shopware_account)

	category_to_item_group = {
		row.shopware_category_id: row.name
		for row in frappe.get_all(
			"Item Group", filters={SHOPWARE_CATEGORY_ID_FIELD: ["is", "set"]}, fields=["name", SHOPWARE_CATEGORY_ID_FIELD]
		)
	}

	created = 0
	skipped = 0

	for product in products:
		item_code = product.get("productNumber")
		if not item_code:
			continue

		if frappe.db.exists("Item", item_code):
			skipped += 1
			continue

		item_group = FALLBACK_ITEM_GROUP
		for category in product.get("categories") or []:
			mapped = category_to_item_group.get(category.get("id"))
			if mapped:
				item_group = mapped
				break

		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_name": product.get("name") or item_code,
				"description": product.get("description"),
				"item_group": item_group,
				"stock_uom": DEFAULT_STOCK_UOM,
				SHOPWARE_PRODUCT_ID_FIELD: product["id"],
			}
		).insert(ignore_permissions=True)
		created += 1

	frappe.db.commit()

	return {"created": created, "skipped": skipped}
