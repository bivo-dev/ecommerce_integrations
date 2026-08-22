"""Scheduled stock sync for all active Shopware Accounts."""

import frappe

from ecommerce_integrations.shopware6.api.auth import ShopwareAuthError
from ecommerce_integrations.shopware6.api.stock import push_stock


def sync_stock_hourly() -> None:
	"""Push stock for every active Shopware Account, called hourly via
	`hooks.py` -> `scheduler_events.hourly`. Does nothing if no Shopware Account
	is active. A per-account `ShopwareAuthError` (the only exception `push_stock()`
	ever lets through - every per-item error is already caught and logged inside
	it, see #20) is logged and doesn't stop the remaining accounts."""
	accounts = frappe.get_all("Shopware Account", filters={"is_active": 1}, pluck="name")
	if not accounts:
		return

	for account in accounts:
		try:
			push_stock(account)
		except ShopwareAuthError as e:
			frappe.log_error(title="Shopware Stock: Scheduled Sync Failed", message=f"Account: {account}\n{e}")
