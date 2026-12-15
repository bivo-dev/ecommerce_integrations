"""Push Item stock levels to Shopware."""

import requests

import frappe
from frappe.utils import flt, now_datetime

from ecommerce_integrations.shopware6.api.auth import REQUEST_TIMEOUT, build_url, get_access_token
from ecommerce_integrations.shopware6.constants import (
	SHOPWARE_PRODUCT_ID_FIELD,
	SHOPWARE_STOCK_SYNCED_AT_FIELD,
	SHOPWARE_STOCK_SYNCED_QTY_FIELD,
	SHOPWARE_VARIANT_ID_FIELD,
)

PRODUCT_ENDPOINT = "/api/product"


def push_stock(shopware_account: str, full_sync: bool) -> dict:
	"""Push real stock levels for every Item already pushed to Shopware as a
	standalone product or a variant (#16/#19 - `has_variants=0` covers both;
	template Items, `has_variants=1`, are correctly excluded and keep #16/#19's
	`stock: 0` placeholder), reading `Bin.actual_qty` from the warehouse configured
	on each active Storefront. One PATCH /api/product/{id} per item.

	Shopware only stores a single, global `stock` value per product (confirmed
	against the official ADR `2023-05-15-stock-api.md`: "We have only one field
	stock in the product definition") - there is no per-Sales-Channel/warehouse
	stock in Shopware's core. Since `Shopware Storefront.warehouse` is configured
	per storefront (#10), an item sold via multiple active storefronts only has a
	single, unambiguous source warehouse if all of them share the *same*
	warehouse - matching this issue's title ("... (1 Warehouse) ..."). If an
	item's active storefronts resolve to more than one distinct warehouse, this
	is reported as `failed` rather than guessed/summed (same principle as #18's
	`_PriceConflict`); multi-warehouse aggregation is explicitly out of scope.

	Negative `Bin.actual_qty` is clamped to 0 (per the issue text), unconditionally
	- no configurable toggle.

	`full_sync` has no default - every caller must state its intent explicitly
	(#22). If `False`, an item whose freshly-computed stock equals its last
	successfully pushed value (`SHOPWARE_STOCK_SYNCED_QTY_FIELD`, unset on an
	item's first sync) is skipped without an API call (`skipped_unchanged`) -
	used by the hourly scheduled job (#21) to avoid redundant PATCHes. If `True`,
	every item is pushed unconditionally regardless of its last known value -
	used by the manual "Push Stock" button, keeping a full sync always available
	on demand (per the issue text). Either way, a successful push updates
	`SHOPWARE_STOCK_SYNCED_QTY_FIELD`/`SHOPWARE_STOCK_SYNCED_AT_FIELD`, so a full
	sync also keeps the baseline for future delta runs current.

	Returns {"pushed": int, "skipped_not_pushed": int, "skipped_no_warehouse": int,
	"skipped_unchanged": int, "failed": int}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, PRODUCT_ENDPOINT)

	warehouses = frappe.get_all(
		"Shopware Storefront",
		filters={"shopware_account": shopware_account, "is_active": 1},
		pluck="warehouse",
	)
	distinct_warehouses = set(warehouses)

	counts = {
		"pushed": 0,
		"skipped_not_pushed": 0,
		"skipped_no_warehouse": 0,
		"skipped_unchanged": 0,
		"failed": 0,
	}
	if not distinct_warehouses:
		return counts

	items = frappe.get_all(
		"Item",
		filters={"has_variants": 0},
		fields=[
			"name",
			"item_code",
			SHOPWARE_PRODUCT_ID_FIELD,
			SHOPWARE_VARIANT_ID_FIELD,
			SHOPWARE_STOCK_SYNCED_QTY_FIELD,
			SHOPWARE_STOCK_SYNCED_AT_FIELD,
		],
	)

	for item in items:
		# See price.py's push_prices() for why both fields are checked: a variant
		# Item (#19) stores its id under SHOPWARE_VARIANT_ID_FIELD, a standalone
		# Item (#16) only ever has SHOPWARE_PRODUCT_ID_FIELD set.
		product_id = item.get(SHOPWARE_VARIANT_ID_FIELD) or item.get(SHOPWARE_PRODUCT_ID_FIELD)
		if not product_id:
			counts["skipped_not_pushed"] += 1
			continue

		if len(distinct_warehouses) > 1:
			counts["failed"] += 1
			frappe.log_error(
				title="Shopware Stock: Push Failed",
				message=(
					f"Item: {item.name}\nActive storefronts for this account resolve to "
					f"{len(distinct_warehouses)} different warehouses ({sorted(distinct_warehouses)}) "
					"- a single Shopware stock value can't represent more than one warehouse."
				),
			)
			continue

		warehouse = next(iter(distinct_warehouses))
		if not warehouse:
			counts["skipped_no_warehouse"] += 1
			continue

		actual_qty = frappe.db.get_value(
			"Bin", {"item_code": item.item_code, "warehouse": warehouse}, "actual_qty"
		)
		stock = max(0, int(flt(actual_qty)))

		# SHOPWARE_STOCK_SYNCED_QTY_FIELD is an Int field, which Frappe defaults to
		# 0 (not NULL) for an Item that has never been synced - indistinguishable
		# from "synced to a real value of 0". SHOPWARE_STOCK_SYNCED_AT_FIELD
		# (Datetime) correctly defaults to None/unset, so it - not the qty field -
		# is the reliable "has this item ever been synced" gate.
		never_synced = item.get(SHOPWARE_STOCK_SYNCED_AT_FIELD) is None
		if not full_sync and not never_synced and stock == item.get(SHOPWARE_STOCK_SYNCED_QTY_FIELD):
			counts["skipped_unchanged"] += 1
			continue

		try:
			_push_item_stock(product_id, stock, access_token, url)
		except requests.exceptions.RequestException as e:
			counts["failed"] += 1
			frappe.log_error(title="Shopware Stock: Push Failed", message=f"Item: {item.name}\n{e}")
			continue

		frappe.db.set_value(
			"Item",
			item.name,
			{SHOPWARE_STOCK_SYNCED_QTY_FIELD: stock, SHOPWARE_STOCK_SYNCED_AT_FIELD: now_datetime()},
			update_modified=False,
		)
		counts["pushed"] += 1

	return counts


def _push_item_stock(product_id: str, stock: int, access_token: str, url: str) -> None:
	"""PATCH this item's real stock quantity - replaces #16/#19's `stock: 0` placeholder."""
	response = requests.patch(
		f"{url}/{product_id}",
		json={"stock": stock},
		headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
