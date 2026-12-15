"""Import new Shopware 6 orders as ERPNext Sales Orders (#27)."""

from typing import Any

import requests

import frappe
from frappe.utils import add_days, flt, get_datetime, getdate, nowdate

from ecommerce_integrations.shopware6.api.auth import (
	REQUEST_TIMEOUT,
	ShopwareAuthError,
	build_url,
	get_access_token,
)
from ecommerce_integrations.shopware6.constants import (
	SHOPWARE_ORDER_ID_FIELD,
	SHOPWARE_ORDER_NUMBER_FIELD,
	SHOPWARE_ORDER_STATUS_FIELD,
	SHOPWARE_PRODUCT_ID_FIELD,
	SHOPWARE_VARIANT_ID_FIELD,
)
from ecommerce_integrations.shopware6.customer import get_or_create_customer
from ecommerce_integrations.shopware6.utils.tax import determine_customer_tax_treatment

ORDER_SEARCH_ENDPOINT = "/api/search/order"
PAGE_SIZE = 100
LOOKBACK_DAYS = 3
SHIPPING_ITEM_CODE = "Shipping"


class _OrderSkip(Exception):
	"""Raised internally to abort processing of a single order with a specific,
	pre-decided skip category - never guessed, always a deliberate `frappe.log_error()`."""

	def __init__(self, category: str, message: str):
		self.category = category
		self.message = message
		super().__init__(message)


def import_orders(shopware_account: str) -> dict:
	"""Fetch orders placed in the last `LOOKBACK_DAYS` days and create ERPNext Sales
	Orders for the ones that can be unambiguously resolved.

	Deliberately stateless (no "last synced" cursor field): every run re-checks the
	whole lookback window, deduplicating purely via `SHOPWARE_ORDER_ID_FIELD` - robust
	against a missed/failed scheduler run without any extra bookkeeping (#27's
	architecture decision: pure polling, no webhook, matching the project's
	established `scheduler_events` pattern from #21/#22).

	Per order, resolved in this order (fail loud, never guess - same principle as
	#18/#20/#25):
	1. Already imported (`SHOPWARE_ORDER_ID_FIELD` exists) -> skipped_existing.
	2. Cancelled in Shopware -> skipped_cancelled.
	3. `salesChannelId` -> active `Shopware Storefront` (company/price_list/warehouse).
	   None found -> skipped_no_storefront. Storefront resolution itself is #29's full
	   scope, but a Sales Order needs `company` to exist at all, so the lookup on the
	   already-complete `Shopware Storefront` DocType (#7) happens here too.
	4. Customer: resolved or created via `shopware6.customer.get_or_create_customer()`
	   (#28) - matched by Shopware customer ID first, then e-mail against an
	   existing ERPNext Customer, else created with a Billing/Shipping Address and
	   Contact. `skipped_no_customer` only fires for the practically-impossible case
	   of an order with neither a customer ID nor an e-mail.
	5. Line items (`type == "product"` only) resolved via `shopware_variant_id`/
	   `shopware_product_id` (#16/#19). Any unresolved item skips the whole order
	   (no partial orders) -> skipped_item_not_found. A line item with more than one
	   simultaneous tax rate is a conflict, not a guess -> failed.
	6. `Sales Taxes and Charges` rows (#30): EU cross-border B2B reverse charge
	   (`shopware6.utils.tax.determine_customer_tax_treatment()`, #25/#26) applies
	   the storefront's configured `eu_b2b_tax_template` as-is; every other case
	   (domestic B2B/B2C, third-country export incl. Switzerland - #26 already
	   guarantees `reverse_charge=False` there) looks up `Shopware Tax Mapping`
	   (#23) per tax rate actually present on the order. Any present rate with no
	   matching mapping skips the whole order -> skipped_no_tax_mapping.

	Item rates are net-of-tax regardless (matching ERPNext's own Sales Order
	convention): taken as-is when Shopware's `taxStatus` is already `"net"`,
	otherwise converted from the delivered gross price using the same unrounded
	`gross / (1 + tax_rate/100)` formula #18 already uses in the opposite direction
	when pushing prices to Shopware.

	The created Sales Order is only submitted (`docstatus=1`) if the account's
	`auto_submit_orders` is set - otherwise it stays a draft for manual review
	(user decision, default off).

	Returns {"created", "skipped_existing", "skipped_cancelled", "skipped_no_storefront",
	"skipped_no_customer", "skipped_item_not_found", "skipped_no_tax_mapping", "failed"}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, ORDER_SEARCH_ENDPOINT)

	counts = {
		"created": 0,
		"skipped_existing": 0,
		"skipped_cancelled": 0,
		"skipped_no_storefront": 0,
		"skipped_no_customer": 0,
		"skipped_item_not_found": 0,
		"skipped_no_tax_mapping": 0,
		"failed": 0,
	}

	for order_data in _fetch_recent_orders(access_token, url, shopware_account):
		order_id = order_data.get("id")
		order_number = order_data.get("orderNumber", "")

		if frappe.db.exists("Sales Order", {SHOPWARE_ORDER_ID_FIELD: order_id}):
			counts["skipped_existing"] += 1
			continue

		try:
			so_name = _create_sales_order(order_data, shopware_account, account)
		except _OrderSkip as e:
			counts[e.category] += 1
			if e.category != "skipped_cancelled":
				frappe.log_error(
					title="Shopware Order Import: Skipped",
					message=f"Order: {order_number} ({order_id})\n{e.message}",
				)
			continue
		except Exception as e:
			counts["failed"] += 1
			frappe.db.rollback()
			frappe.log_error(
				title="Shopware Order Import: Failed",
				message=f"Order: {order_number} ({order_id})\n{e}",
			)
			continue

		frappe.db.commit()
		counts["created"] += 1
		frappe.logger("shopware6").info(f"Imported Sales Order {so_name} from Shopware order {order_number}")

	return counts


def _fetch_recent_orders(access_token: str, url: str, shopware_account: str) -> list[dict]:
	"""Return every order placed in the last `LOOKBACK_DAYS` days, paginated, with all
	associations this module needs."""
	from_date = add_days(nowdate(), -LOOKBACK_DAYS)

	orders = []
	page = 1
	while True:
		criteria = {
			"page": page,
			"limit": PAGE_SIZE,
			"filter": [
				{
					"type": "range",
					"field": "orderDateTime",
					"parameters": {"gte": f"{from_date}T00:00:00.000Z"},
				}
			],
			"associations": {
				"stateMachineState": {},
				"lineItems": {},
				"orderCustomer": {},
				"billingAddress": {"associations": {"country": {}, "countryState": {}}},
				"deliveries": {
					"associations": {
						"shippingOrderAddress": {"associations": {"country": {}, "countryState": {}}}
					}
				},
				"currency": {},
				"salesChannel": {},
			},
		}
		try:
			response = requests.post(
				url,
				json=criteria,
				headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
				timeout=REQUEST_TIMEOUT,
			)
			response.raise_for_status()
		except requests.exceptions.RequestException as e:
			frappe.log_error(
				title="Shopware Order: Fetch Failed", message=f"Account: {shopware_account}\n{e}"
			)
			raise ShopwareAuthError(f"Could not fetch orders from Shopware: {e}") from e

		page_data = response.json().get("data", [])
		orders.extend(page_data)
		if len(page_data) < PAGE_SIZE:
			break
		page += 1

	return orders


def _create_sales_order(order_data: dict, shopware_account: str, account) -> str:
	order_id = order_data.get("id")
	order_number = order_data.get("orderNumber", "")

	order_state = (order_data.get("stateMachineState") or {}).get("technicalName", "")
	if order_state == "cancelled":
		raise _OrderSkip("skipped_cancelled", "Order is cancelled in Shopware.")

	storefront = _resolve_storefront(order_data, shopware_account)
	customer = get_or_create_customer(order_data, storefront)
	if not customer:
		raise _OrderSkip(
			"skipped_no_customer", "Order has neither a Shopware customer ID nor an e-mail address."
		)

	tax_status = order_data.get("taxStatus", "gross")
	so = frappe.new_doc("Sales Order")
	so.customer = customer
	so.company = storefront.company
	so.selling_price_list = storefront.price_list
	order_date = (
		get_datetime(order_data.get("orderDateTime")) if order_data.get("orderDateTime") else nowdate()
	)
	so.transaction_date = getdate(order_date)
	so.delivery_date = getdate(order_date)
	so.currency = (order_data.get("currency") or {}).get("isoCode") or storefront.currency
	so.conversion_rate = _resolve_conversion_rate(so.currency, storefront.company, so.transaction_date)
	so.set(SHOPWARE_ORDER_ID_FIELD, order_id)
	so.set(SHOPWARE_ORDER_NUMBER_FIELD, order_number)
	so.set(SHOPWARE_ORDER_STATUS_FIELD, order_state)

	for line_item in order_data.get("lineItems") or []:
		if line_item.get("type") != "product":
			continue
		so.append("items", _map_line_item(line_item, storefront.warehouse, tax_status))

	if not so.items:
		raise _OrderSkip("skipped_item_not_found", "Order has no resolvable product line items.")

	_apply_taxes(so, order_data, storefront)

	shipping_costs = order_data.get("shippingCosts") or {}
	shipping_total = flt(shipping_costs.get("totalPrice"))
	if shipping_total:
		so.append(
			"items",
			{
				"item_code": _get_or_create_shipping_item(),
				"qty": 1,
				"rate": _net_rate(shipping_total, 1, shipping_costs, tax_status),
				"warehouse": storefront.warehouse,
			},
		)

	so.insert(ignore_permissions=True)
	if account.auto_submit_orders:
		so.submit()

	return so.name


def _apply_taxes(so, order_data: dict, storefront) -> None:
	"""Build the Sales Order's `Sales Taxes and Charges` rows from Shopware's own,
	already-computed order-level tax breakdown (#30).

	EU cross-border B2B reverse charge (`determine_customer_tax_treatment()`, #25/#26)
	applies the storefront's configured `eu_b2b_tax_template` as-is - its rows (if any)
	are copied onto the Sales Order and `taxes_and_charges` is set to the template name,
	so `erpnext_germany`'s automatic legal-notice text (#25) picks it up transparently
	once that app is installed, with no code change here.

	Every other case (domestic B2B/B2C, or a third-country export such as Switzerland -
	#26 already guarantees `reverse_charge=False` there, so no special-casing needed)
	looks up `Shopware Tax Mapping` (#23) per tax rate actually present on the order,
	taken from `order_data["price"]["calculatedTaxes"]` - already aggregated by Shopware
	across every line item and shipping, not re-derived here. `charge_type="Actual"`
	with Shopware's own delivered `tax` amount is used deliberately instead of a
	percentage-based row: ERPNext's own bundled tax templates rely on per-Item Tax
	Templates for correctly splitting a mixed-rate order (not built here, not
	requested), and a flat rate would misapply itself across the whole net total.
	A present tax rate with no matching `Shopware Tax Mapping` entry skips the whole
	order (`_OrderSkip("skipped_no_tax_mapping", ...)`) rather than guessing an
	account or silently dropping the tax."""
	treatment = determine_customer_tax_treatment(order_data, storefront.name)

	if treatment["reverse_charge"]:
		so.taxes_and_charges = treatment["tax_template"]
		template = frappe.get_doc("Sales Taxes and Charges Template", treatment["tax_template"])
		for row in template.taxes:
			so.append(
				"taxes",
				{
					"charge_type": row.charge_type,
					"account_head": row.account_head,
					"rate": row.rate,
					"description": row.description,
					"cost_center": row.cost_center,
				},
			)
		return

	calculated_taxes = ((order_data.get("price") or {}).get("calculatedTaxes")) or []
	for entry in calculated_taxes:
		if not flt(entry.get("price")):
			continue

		tax_rate = flt(entry.get("taxRate"))
		account_head = frappe.db.get_value(
			"Shopware Tax Mapping",
			{"shopware_storefront": storefront.name, "tax_rate": tax_rate},
			"tax_account",
		)
		if not account_head:
			raise _OrderSkip(
				"skipped_no_tax_mapping",
				f"No Shopware Tax Mapping found for storefront {storefront.name} and tax rate {tax_rate}%.",
			)

		so.append(
			"taxes",
			{
				"charge_type": "Actual",
				"account_head": account_head,
				"tax_amount": flt(entry.get("tax")),
				"rate": tax_rate,
				"description": f"{tax_rate}% (Shopware)",
			},
		)


def _resolve_conversion_rate(order_currency: str, company: str, transaction_date) -> float:
	"""Return the Sales Order `conversion_rate` for `order_currency` against `company`'s
	default currency. 1.0 when they already match (the common case for a single-
	country storefront, #9). Otherwise resolved via ERPNext's own `Currency
	Exchange` mechanism - not silently defaulted to 1, which would misstate the
	order's real value; an unresolvable rate raises `_OrderSkip("failed", ...)`
	instead of guessing (same principle as #18's price conflict)."""
	company_currency = frappe.db.get_value("Company", company, "default_currency")
	if order_currency == company_currency:
		return 1.0

	from erpnext.setup.utils import get_exchange_rate

	rate = get_exchange_rate(order_currency, company_currency, transaction_date)
	if not rate:
		raise _OrderSkip(
			"failed",
			f"No exchange rate found for {order_currency} -> {company_currency} on {transaction_date}.",
		)
	return rate


def _resolve_storefront(order_data: dict, shopware_account: str):
	sales_channel_id = order_data.get("salesChannelId")
	storefront_name = frappe.db.get_value(
		"Shopware Storefront",
		{"shopware_account": shopware_account, "sales_channel_id": sales_channel_id, "is_active": 1},
		"name",
	)
	if not storefront_name:
		raise _OrderSkip(
			"skipped_no_storefront",
			f"No active Shopware Storefront found for sales channel {sales_channel_id}.",
		)
	return frappe.get_doc("Shopware Storefront", storefront_name)


def _map_line_item(line_item: dict, warehouse: str, tax_status: str) -> dict:
	item_id = line_item.get("referencedId")
	item_code = frappe.db.get_value(
		"Item", {SHOPWARE_VARIANT_ID_FIELD: item_id}, "item_code"
	) or frappe.db.get_value("Item", {SHOPWARE_PRODUCT_ID_FIELD: item_id}, "item_code")
	if not item_code:
		raise _OrderSkip(
			"skipped_item_not_found",
			f"No ERPNext Item found for Shopware product/variant id {item_id} ({line_item.get('label')}).",
		)

	quantity = flt(line_item.get("quantity")) or 1
	unit_price = flt(line_item.get("unitPrice"))
	price = line_item.get("price") or {}

	return {
		"item_code": item_code,
		"qty": quantity,
		"rate": _net_rate(unit_price, quantity, price, tax_status),
		"warehouse": warehouse,
	}


def _net_rate(gross_or_net_total_per_unit: float, quantity: float, price: dict, tax_status: str) -> float:
	"""Return the net-of-tax rate for a Shopware CalculatedPrice-shaped `price`
	(`unitPrice`/`totalPrice` for a line item, or a plain totalPrice for shipping,
	passed as `gross_or_net_total_per_unit`). If `tax_status` is already `"net"`,
	the delivered amount is used as-is. If `"gross"`, it's converted using the same
	unrounded `gross / (1 + tax_rate/100)` formula #18 uses when pushing prices to
	Shopware. A line item split across more than one simultaneous tax rate is a
	conflict, not something to guess - raises `_OrderSkip("failed", ...)`."""
	if tax_status == "net":
		return gross_or_net_total_per_unit

	calculated_taxes = price.get("calculatedTaxes") or []
	if len(calculated_taxes) > 1:
		raise _OrderSkip(
			"failed",
			f"Line item price is split across {len(calculated_taxes)} tax rates - not representable "
			"as a single Sales Order Item rate.",
		)
	if not calculated_taxes:
		return gross_or_net_total_per_unit

	tax_rate = flt(calculated_taxes[0].get("taxRate"))
	if not tax_rate:
		return gross_or_net_total_per_unit
	return gross_or_net_total_per_unit / (1 + tax_rate / 100)


def _get_or_create_shipping_item() -> str:
	"""Return (creating if necessary) a single, non-stock service Item used for the
	shipping-cost line on every imported order - deliberately not per-storefront,
	simplest workable option per the #27 design."""
	if frappe.db.exists("Item", SHIPPING_ITEM_CODE):
		return SHIPPING_ITEM_CODE

	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": SHIPPING_ITEM_CODE,
			"item_name": SHIPPING_ITEM_CODE,
			"item_group": "All Item Groups",
			"is_stock_item": 0,
			"stock_uom": "Nos",
		}
	)
	item.insert(ignore_permissions=True)
	return item.name
