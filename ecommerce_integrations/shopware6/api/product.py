"""Import Shopware 6 products as ERPNext Items, including variants."""

import frappe
import requests

from ecommerce_integrations.shopware6.api.auth import (
	REQUEST_TIMEOUT,
	ShopwareAuthError,
	build_url,
	get_access_token,
)
from ecommerce_integrations.shopware6.constants import (
	SHOPWARE_CATEGORY_ID_FIELD,
	SHOPWARE_PRODUCT_ID_FIELD,
	SHOPWARE_VARIANT_ID_FIELD,
)

PRODUCT_SEARCH_ENDPOINT = "/api/search/product"
PAGE_SIZE = 100
FALLBACK_ITEM_GROUP = "All Item Groups"
DEFAULT_STOCK_UOM = "Nos"


def list_products(shopware_account: str) -> list[dict]:
	"""Return all top-level Shopware products (parents, or standalone products without
	variants) for the given account. Each product with variants carries its variant
	children embedded under "children", each with their own "options" (the Shopware
	property/value matrix that drives the variant) - Shopware leaves a parent's own
	"options" empty, so children are the only source for attribute values.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, PRODUCT_SEARCH_ENDPOINT)

	products = []
	page = 1
	while True:
		try:
			response = requests.post(
				url,
				json={
					"page": page,
					"limit": PAGE_SIZE,
					"filter": [{"type": "equals", "field": "parentId", "value": None}],
					"associations": {
						"categories": {},
						"children": {"associations": {"options": {"associations": {"group": {}}}}},
					},
				},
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
	"""Import Shopware products as ERPNext Items. Products with variants become a
	template Item (has_variants=1) plus one Item Variant per child; products without
	variants become a single flat Item, as before.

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

		item_group = _resolve_item_group(product, category_to_item_group)
		children = product.get("children") or []

		if not children:
			if frappe.db.exists("Item", item_code):
				skipped += 1
				continue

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
			continue

		option_groups = _collect_option_groups(children)
		for group_name, values in option_groups.items():
			_ensure_item_attribute(group_name, values)

		if frappe.db.exists("Item", item_code):
			skipped += 1
		else:
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item_code,
					"item_name": product.get("name") or item_code,
					"description": product.get("description"),
					"item_group": item_group,
					"stock_uom": DEFAULT_STOCK_UOM,
					"has_variants": 1,
					"attributes": [{"attribute": group_name} for group_name in option_groups],
					SHOPWARE_PRODUCT_ID_FIELD: product["id"],
				}
			).insert(ignore_permissions=True)
			created += 1

		for child in children:
			child_code = child.get("productNumber")
			if not child_code:
				continue

			if frappe.db.exists("Item", child_code):
				skipped += 1
				continue

			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": child_code,
					"item_name": child.get("name") or product.get("name") or child_code,
					"description": child.get("description") or product.get("description"),
					"item_group": item_group,
					"stock_uom": DEFAULT_STOCK_UOM,
					"has_variants": 0,
					"variant_of": item_code,
					"attributes": _build_variant_attributes(child),
					SHOPWARE_VARIANT_ID_FIELD: child["id"],
				}
			).insert(ignore_permissions=True)
			created += 1

	frappe.db.commit()

	return {"created": created, "skipped": skipped}


def _resolve_item_group(product: dict, category_to_item_group: dict) -> str:
	"""Return the Item Group mapped to this product's first Shopware category already
	imported as an Item Group (see #12), or the fallback if none matches."""
	for category in product.get("categories") or []:
		mapped = category_to_item_group.get(category.get("id"))
		if mapped:
			return mapped
	return FALLBACK_ITEM_GROUP


def _collect_option_groups(children: list[dict]) -> dict[str, list[str]]:
	"""Return {property group name: [distinct values]} collected across all variant
	children's "options"."""
	groups: dict[str, list[str]] = {}
	for child in children:
		for option in child.get("options") or []:
			group_name = (option.get("group") or {}).get("name")
			value = option.get("name")
			if not group_name or not value:
				continue
			values = groups.setdefault(group_name, [])
			if value not in values:
				values.append(value)
	return groups


def _build_variant_attributes(child: dict) -> list[dict]:
	"""Return this variant's [{"attribute": group_name, "attribute_value": value}, ...]
	built from its own "options"."""
	attributes = []
	for option in child.get("options") or []:
		group_name = (option.get("group") or {}).get("name")
		value = option.get("name")
		if group_name and value:
			attributes.append({"attribute": group_name, "attribute_value": value})
	return attributes


def _generate_abbr(value: str, existing_abbrs: set[str]) -> str:
	"""Return a <=10-char abbreviation for `value`, unique (case-insensitive) among
	`existing_abbrs`. Plain `value[:10]` collides on real-world data where two values
	share the same first 10 characters (e.g. two "Keralux® ..." variants) - ERPNext's
	own Item Attribute validation rejects duplicate abbreviations outright, so a
	colliding abbr is disambiguated with a numeric suffix instead."""
	base = value[:10] or "-"
	abbr = base
	suffix = 1
	while abbr.lower() in existing_abbrs:
		suffix += 1
		cut = 10 - len(str(suffix))
		abbr = f"{base[:cut]}{suffix}"
	existing_abbrs.add(abbr.lower())
	return abbr


def _ensure_item_attribute(group_name: str, values: list[str]) -> None:
	"""Create the Item Attribute for this property group if missing, or append any
	values not already present (case-insensitive)."""
	if not frappe.db.exists("Item Attribute", group_name):
		existing_abbrs: set[str] = set()
		frappe.get_doc(
			{
				"doctype": "Item Attribute",
				"attribute_name": group_name,
				"item_attribute_values": [
					{"attribute_value": v, "abbr": _generate_abbr(v, existing_abbrs)} for v in values
				],
			}
		).insert(ignore_permissions=True)
		return

	item_attribute = frappe.get_doc("Item Attribute", group_name)
	if item_attribute.numeric_values:
		return
	existing = {v.attribute_value.lower() for v in item_attribute.item_attribute_values}
	existing_abbrs = {v.abbr.lower() for v in item_attribute.item_attribute_values}
	added = False
	for value in values:
		if value.lower() not in existing:
			item_attribute.append(
				"item_attribute_values", {"attribute_value": value, "abbr": _generate_abbr(value, existing_abbrs)}
			)
			existing.add(value.lower())
			added = True
	if added:
		item_attribute.save(ignore_permissions=True)
