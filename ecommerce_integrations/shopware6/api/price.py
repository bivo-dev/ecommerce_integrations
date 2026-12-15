"""Push Item prices and tax rate to Shopware per storefront currency."""

import requests

import frappe

from ecommerce_integrations.shopware6.api.auth import REQUEST_TIMEOUT, build_url, get_access_token
from ecommerce_integrations.shopware6.constants import SHOPWARE_PRODUCT_ID_FIELD, SHOPWARE_VARIANT_ID_FIELD

PRODUCT_ENDPOINT = "/api/product"
CURRENCY_SEARCH_ENDPOINT = "/api/search/currency"
TAX_SEARCH_ENDPOINT = "/api/search/tax"


class _PriceConflict(Exception):
	"""Raised when two of an item's active storefronts share a currency but carry a
	different price_list_rate for it - a flat price array can't represent two
	different amounts for the same currency (Shopware's answer to this is Advanced
	Pricing `ruleId` entries, deliberately not adopted here, see #18 architecture
	notes)."""


def push_prices(shopware_account: str) -> dict:
	"""Push real prices and tax id for every Item already pushed to Shopware as a
	standalone product or a variant (#16/#19 - `has_variants=0` covers both; template
	Items, `has_variants=1`, are correctly excluded and keep #16/#19's `price: 0`
	placeholder), reading price_list_rate from each active Storefront's configured
	Price List. One PATCH /api/product/{id} per item, with a price array carrying
	one entry per distinct currency across this item's storefronts and the item's
	real taxId (replacing #16's arbitrary placeholder).

	`gross` is the ERPNext price list rate as-is (the exact customer-facing price);
	`net` is a raw, unrounded `gross / (1 + tax_rate/100)` float division - live
	verified this matches what the Shopware Administration itself computes when
	linking gross/net in its price editor, so no extra rounding is applied.

	Returns {"pushed": int, "skipped_not_pushed": int, "skipped_no_price": int,
	"skipped_no_tax_rate": int, "failed": int}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, PRODUCT_ENDPOINT)

	storefronts = frappe.get_all(
		"Shopware Storefront",
		filters={"shopware_account": shopware_account, "is_active": 1},
		fields=["name", "price_list", "currency"],
	)

	counts = {
		"pushed": 0,
		"skipped_not_pushed": 0,
		"skipped_no_price": 0,
		"skipped_no_tax_rate": 0,
		"failed": 0,
	}
	if not storefronts:
		return counts

	currency_ids = _get_currency_ids(access_token, account, {s.currency for s in storefronts})
	tax_ids_by_rate = _get_tax_ids_by_rate(access_token, account)

	items = frappe.get_all(
		"Item",
		filters={"has_variants": 0},
		fields=["name", "item_code", SHOPWARE_PRODUCT_ID_FIELD, SHOPWARE_VARIANT_ID_FIELD],
	)

	for item in items:
		# A variant Item (variant_of set, #19) stores its Shopware id under
		# SHOPWARE_VARIANT_ID_FIELD, not SHOPWARE_PRODUCT_ID_FIELD - a standalone
		# Item (#16) only ever has the latter set, so this never picks the wrong one.
		product_id = item.get(SHOPWARE_VARIANT_ID_FIELD) or item.get(SHOPWARE_PRODUCT_ID_FIELD)
		if not product_id:
			counts["skipped_not_pushed"] += 1
			continue

		tax_rate = _get_item_tax_rate(item.name)
		if tax_rate is None:
			counts["skipped_no_tax_rate"] += 1
			continue

		tax_id = tax_ids_by_rate.get(float(tax_rate))
		if tax_id is None:
			counts["failed"] += 1
			frappe.log_error(
				title="Shopware Price: Push Failed",
				message=f"Item: {item.name}\nNo Shopware tax entity found for rate {tax_rate}%.",
			)
			continue

		try:
			prices = _collect_prices(item, storefronts, currency_ids, tax_rate)
		except _PriceConflict as e:
			counts["failed"] += 1
			frappe.log_error(title="Shopware Price: Push Failed", message=f"Item: {item.name}\n{e}")
			continue

		if not prices:
			counts["skipped_no_price"] += 1
			continue

		try:
			_push_item_price(product_id, tax_id, prices, access_token, url)
		except requests.exceptions.RequestException as e:
			counts["failed"] += 1
			frappe.log_error(title="Shopware Price: Push Failed", message=f"Item: {item.name}\n{e}")
			continue
		counts["pushed"] += 1

	return counts


def _get_currency_ids(access_token: str, account, iso_codes: set[str]) -> dict[str, str]:
	"""Return {iso_code: shopware_currency_id} for the given ISO codes. `isoCode` is
	a real, filterable field on Shopware's currency entity - unlike `isSystemDefault`
	(see #16's stolperfalle) - but we fetch once and match client-side anyway since
	there are only ever a handful of currencies."""
	response = requests.post(
		build_url(account, CURRENCY_SEARCH_ENDPOINT),
		json={"limit": 50},
		headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	return {c["isoCode"]: c["id"] for c in response.json().get("data", []) if c.get("isoCode") in iso_codes}


def _get_tax_ids_by_rate(access_token: str, account) -> dict[float, str]:
	"""Return {tax_rate: shopware_tax_id} for every tax entity configured in
	Shopware, fetched once per run."""
	response = requests.post(
		build_url(account, TAX_SEARCH_ENDPOINT),
		json={"limit": 50},
		headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	return {float(t["taxRate"]): t["id"] for t in response.json().get("data", [])}


def _get_item_tax_rate(item_code: str) -> float | None:
	"""Return this Item's tax rate in percent, read from its first configured Item
	Tax Template (`Item.taxes` -> `Item Tax Template` -> `Item Tax Template Detail.
	tax_rate`). #18 assumes the rate *class* (standard vs. reduced) is the same
	across all of an item's storefronts/companies - only price/currency vary per
	storefront. None if the Item has no Item Tax Template assigned at all."""
	templates = frappe.get_all("Item Tax", filters={"parent": item_code}, pluck="item_tax_template", limit=1)
	if not templates:
		return None

	rates = frappe.get_all(
		"Item Tax Template Detail", filters={"parent": templates[0]}, pluck="tax_rate", limit=1
	)
	if not rates:
		return None
	return rates[0]


def _collect_prices(item, storefronts: list, currency_ids: dict[str, str], tax_rate: float) -> list[dict]:
	"""Return one Shopware price entry per distinct currency across `storefronts`
	for which this item has a price in the storefront's configured Price List.
	Raises _PriceConflict if two storefronts share a currency with a different
	price_list_rate for this item."""
	gross_by_currency_id: dict[str, float] = {}

	for storefront in storefronts:
		gross = frappe.db.get_value(
			"Item Price",
			{
				"item_code": item.item_code,
				"price_list": storefront.price_list,
				"selling": 1,
				"price_list_rate": [">", 0],
			},
			"price_list_rate",
		)
		if not gross:
			continue

		currency_id = currency_ids.get(storefront.currency)
		if not currency_id:
			raise _PriceConflict(f"No Shopware currency found for ISO code {storefront.currency}.")

		existing = gross_by_currency_id.get(currency_id)
		if existing is not None and existing != gross:
			raise _PriceConflict(
				f"Conflicting prices for currency {storefront.currency}: {existing} vs {gross} "
				f"(storefront {storefront.name}) - not representable without Shopware Advanced Pricing rules."
			)
		gross_by_currency_id[currency_id] = gross

	return [
		{"currencyId": currency_id, "gross": gross, "net": gross / (1 + tax_rate / 100), "linked": True}
		for currency_id, gross in gross_by_currency_id.items()
	]


def _push_item_price(product_id: str, tax_id: str, prices: list[dict], access_token: str, url: str) -> None:
	"""PATCH this item's real tax id and price array (all currencies at once) in a
	single request - replaces #16's placeholder taxId/price."""
	response = requests.patch(
		f"{url}/{product_id}",
		json={"taxId": tax_id, "price": prices},
		headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
