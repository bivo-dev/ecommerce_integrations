"""Push EAN/GTIN, customs tariff number, brand (manufacturer) and weight from
ERPNext Items to Shopware (#36).

All four ERPNext-side fields (`Item.barcodes`, `Item.customs_tariff_number`,
`Item.brand`, `Item.weight_per_unit`/`weight_uom`) are native, already-existing
fields - no new ERPNext custom fields needed. The Shopware-side target for the
customs tariff number is also native to this project's real shop, not
something we add: `GET /api/search/custom-field-set` confirmed a
`pickware_shipping_customs_information` custom field set (from the Pickware
Shipping plugin, already installed) with exactly this field.

No delta-sync here (unlike #22/#31): these values change rarely and there is
no scheduled job planned for them, so every push() call always does a full
PATCH for the four fields the Item currently has, in the same style as
translation.py/price.py.
"""

import uuid

import requests

import frappe

from ecommerce_integrations.shopware6.api.auth import REQUEST_TIMEOUT, build_url, get_access_token
from ecommerce_integrations.shopware6.constants import SHOPWARE_PRODUCT_ID_FIELD, SHOPWARE_VARIANT_ID_FIELD

PRODUCT_ENDPOINT = "/api/product"
MANUFACTURER_ENDPOINT = "/api/product-manufacturer"
MANUFACTURER_SEARCH_ENDPOINT = "/api/search/product-manufacturer"

# Live-verified against this shop's Shopware Admin API (Pickware Shipping plugin).
CUSTOMS_TARIFF_CUSTOM_FIELD = "pickware_shipping_customs_information_tariff_number"

# The only weight UOMs that exist in this bench (`frappe.get_all("UOM")`).
WEIGHT_UOM_TO_KG = {
	"Kg": 1.0,
	"Gram": 0.001,
	"Pound": 0.45359237,
	"Ounce": 0.028349523125,
}


def push_product_data(shopware_account: str) -> dict:
	"""Push EAN, brand (as Shopware manufacturer), customs tariff number and weight
	for every Item already pushed to Shopware as a standalone product or a variant
	(#16/#19 - `has_variants=0` covers both). Each of the four fields is included
	in the PATCH only if the Item actually has a value for it - a missing field is
	left untouched on the Shopware side, never overwritten with empty.

	Returns {"pushed": int, "skipped_not_pushed": int, "skipped_no_data": int,
	"skipped_no_weight_uom": int, "failed": int}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}

	items = frappe.get_all(
		"Item",
		filters={"has_variants": 0},
		fields=[
			"name",
			"brand",
			"customs_tariff_number",
			"weight_per_unit",
			"weight_uom",
			SHOPWARE_PRODUCT_ID_FIELD,
			SHOPWARE_VARIANT_ID_FIELD,
		],
	)

	counts = {
		"pushed": 0,
		"skipped_not_pushed": 0,
		"skipped_no_data": 0,
		"skipped_no_weight_uom": 0,
		"failed": 0,
	}
	manufacturer_cache: dict[str, str] = {}

	for item in items:
		# See price.py's push_prices() for why both fields are checked: a variant
		# Item (#19) stores its id under SHOPWARE_VARIANT_ID_FIELD, a standalone
		# Item (#16) only ever has SHOPWARE_PRODUCT_ID_FIELD set.
		product_id = item.get(SHOPWARE_VARIANT_ID_FIELD) or item.get(SHOPWARE_PRODUCT_ID_FIELD)
		if not product_id:
			counts["skipped_not_pushed"] += 1
			continue

		payload: dict = {}
		unmapped_weight_uom = False

		ean = _resolve_ean(item.name)
		if ean:
			payload["ean"] = ean

		if item.customs_tariff_number:
			payload["customFields"] = {CUSTOMS_TARIFF_CUSTOM_FIELD: item.customs_tariff_number}

		if item.weight_per_unit:
			factor = WEIGHT_UOM_TO_KG.get(item.weight_uom)
			if factor is None:
				unmapped_weight_uom = True
			else:
				payload["weight"] = item.weight_per_unit * factor

		try:
			if item.brand:
				payload["manufacturerId"] = _ensure_manufacturer(
					item.brand, access_token, account, manufacturer_cache
				)

			if not payload:
				# Count each item exactly once: an unmapped weight UOM is the more
				# specific reason when it's the only field the item had. If other
				# fields did make it into the payload, the item is still pushed -
				# only its weight is silently left out.
				counts["skipped_no_weight_uom" if unmapped_weight_uom else "skipped_no_data"] += 1
				continue

			response = requests.patch(
				build_url(account, f"{PRODUCT_ENDPOINT}/{product_id}"),
				json=payload,
				headers=headers,
				timeout=REQUEST_TIMEOUT,
			)
			response.raise_for_status()
		except requests.exceptions.RequestException as e:
			counts["failed"] += 1
			frappe.log_error(title="Shopware Product Data: Push Failed", message=f"Item: {item.name}\n{e}")
			continue

		counts["pushed"] += 1

	return counts


def _resolve_ean(item_name: str) -> str | None:
	"""Return the first EAN-typed barcode on the Item, or a plausible numeric
	fallback if none is explicitly typed as EAN. Same approach as Marcel's
	reference fork's `product_sync/api.py::_resolve_ean()`."""
	barcodes = frappe.get_all(
		"Item Barcode", filters={"parent": item_name}, fields=["barcode", "barcode_type"], order_by="idx asc"
	)
	for row in barcodes:
		if (row.barcode_type or "").upper() == "EAN" and row.barcode:
			return row.barcode
	for row in barcodes:
		barcode = (row.barcode or "").strip()
		if barcode.isdigit() and len(barcode) in (8, 13, 14):
			return barcode
	return None


def _ensure_manufacturer(name: str, access_token: str, account, cache: dict[str, str]) -> str:
	"""Return the id of the Shopware product-manufacturer with this name, creating
	it if missing. Cached per push_product_data() run - no persisted mapping in
	ERPNext. Adapted from product.py's `_ensure_property_group()`."""
	if name in cache:
		return cache[name]

	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
	response = requests.post(
		build_url(account, MANUFACTURER_SEARCH_ENDPOINT),
		json={"filter": [{"type": "equals", "field": "name", "value": name}], "limit": 1},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	data = response.json().get("data", [])
	if data:
		cache[name] = data[0]["id"]
		return cache[name]

	manufacturer_id = uuid.uuid4().hex
	response = requests.post(
		build_url(account, MANUFACTURER_ENDPOINT),
		json={"id": manufacturer_id, "name": name},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	cache[name] = manufacturer_id
	return manufacturer_id
