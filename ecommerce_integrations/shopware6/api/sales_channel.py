"""Read-only Sales Channel lookups against the Shopware 6 Admin API."""

import requests

import frappe

from ecommerce_integrations.shopware6.api.auth import (
	REQUEST_TIMEOUT,
	ShopwareAuthError,
	build_url,
	get_access_token,
)

SALES_CHANNEL_ENDPOINT = "/api/sales-channel"
SALES_CHANNEL_DOMAIN_ENDPOINT = "/api/sales-channel-domain"


def list_sales_channels(shopware_account: str) -> list[dict]:
	"""Return all Sales Channels (id, name, active) for the given account."""
	return _get_collection(shopware_account, SALES_CHANNEL_ENDPOINT)


def list_sales_channel_domains(shopware_account: str) -> list[dict]:
	"""Return all Sales Channel Domains (id, salesChannelId, url) for the given account."""
	return _get_collection(shopware_account, SALES_CHANNEL_DOMAIN_ENDPOINT)


def _get_collection(shopware_account: str, endpoint: str) -> list[dict]:
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, endpoint)

	try:
		response = requests.get(
			url,
			# Without this, Shopware returns JSON:API format (fields nested under
			# "attributes") instead of the flat shape this module expects.
			headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
			timeout=REQUEST_TIMEOUT,
		)
		response.raise_for_status()
	except requests.exceptions.RequestException as e:
		frappe.log_error(
			title="Shopware Sales Channel: Fetch Failed", message=f"Account: {shopware_account}\n{e}"
		)
		raise ShopwareAuthError(f"Could not fetch {endpoint} from Shopware: {e}") from e

	return response.json().get("data", [])
