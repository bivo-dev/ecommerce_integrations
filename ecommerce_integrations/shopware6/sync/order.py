"""Scheduled order import for all active Shopware Accounts."""

import frappe

from ecommerce_integrations.shopware6.api.auth import ShopwareAuthError
from ecommerce_integrations.shopware6.api.order import import_orders


def sync_orders_hourly() -> None:
	"""Import new orders for every active Shopware Account, called hourly via
	`hooks.py` -> `scheduler_events.hourly`. Does nothing if no Shopware Account is
	active. A per-account `ShopwareAuthError` (the only exception `import_orders()`
	ever lets through - every per-order error is already caught and logged inside
	it, see #27) is logged and doesn't stop the remaining accounts.

	Pure polling (#27's architecture decision) - `import_orders()` re-checks a
	fixed lookback window every run, deduplicating via `shopware_order_id`, so a
	missed hourly run is self-healing on the next one without any cursor state."""
	accounts = frappe.get_all("Shopware Account", filters={"is_active": 1}, pluck="name")
	if not accounts:
		return

	for account in accounts:
		try:
			import_orders(account)
		except ShopwareAuthError as e:
			frappe.log_error(
				title="Shopware Order: Scheduled Sync Failed", message=f"Account: {account}\n{e}"
			)
