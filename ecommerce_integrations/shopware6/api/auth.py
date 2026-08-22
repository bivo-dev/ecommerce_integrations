"""OAuth2 client-credentials authentication against the Shopware 6 Admin API."""

import frappe
import requests

CACHE_KEY_PREFIX = "shopware6_access_token"
TOKEN_ENDPOINT = "/api/oauth/token"
VERSION_ENDPOINT = "/api/_info/version"
REQUEST_TIMEOUT = 30
# Renew slightly before the token actually expires, so a request never races
# the exact expiry boundary.
EXPIRY_BUFFER_SECONDS = 30


class ShopwareAuthError(Exception):
	"""Raised when authentication against the Shopware Admin API fails."""


def get_access_token(shopware_account: str, force_renew: bool = False) -> str:
	"""Return a valid access token for the given Shopware Account.

	Serves a cached token when one is still valid; otherwise fetches and
	caches a new one. Set force_renew=True to skip the cache.
	"""
	cache_key = f"{CACHE_KEY_PREFIX}:{shopware_account}"

	if not force_renew:
		cached_token = frappe.cache().get_value(cache_key)
		if cached_token:
			return cached_token

	access_token, expires_in = _fetch_token(shopware_account)

	frappe.cache().set_value(
		cache_key, access_token, expires_in_sec=max(expires_in - EXPIRY_BUFFER_SECONDS, 0)
	)
	return access_token


def get_version(shopware_account: str, force_renew: bool = False) -> str:
	"""Return the Shopware version string, verifying the stored credentials."""
	access_token = get_access_token(shopware_account, force_renew=force_renew)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = _build_url(account, VERSION_ENDPOINT)

	try:
		response = requests.get(
			url, headers={"Authorization": f"Bearer {access_token}"}, timeout=REQUEST_TIMEOUT
		)
		response.raise_for_status()
	except requests.exceptions.RequestException as e:
		frappe.log_error(
			title="Shopware Auth: Version Check Failed", message=f"Account: {shopware_account}\n{e}"
		)
		raise ShopwareAuthError(f"Could not fetch Shopware version from {url}: {e}") from e

	return response.json().get("version", "unknown")


def _build_url(account, endpoint: str) -> str:
	"""Join the account's API base URL with an endpoint path."""
	return account.api_url.rstrip("/") + endpoint


def _fetch_token(shopware_account: str) -> tuple[str, int]:
	"""Request a fresh access token via the client-credentials grant."""
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = _build_url(account, TOKEN_ENDPOINT)

	payload = {
		"grant_type": "client_credentials",
		"client_id": account.client_id,
		"client_secret": account.get_password("client_secret"),
	}

	try:
		response = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT)
	except requests.exceptions.RequestException as e:
		frappe.log_error(title="Shopware Auth: Network Error", message=f"Account: {shopware_account}\n{e}")
		raise ShopwareAuthError(f"Could not reach Shopware Admin API at {url}: {e}") from e

	if response.status_code in (401, 403):
		frappe.log_error(
			title="Shopware Auth: Invalid Credentials",
			message=f"Account: {shopware_account}\n{response.text}",
		)
		raise ShopwareAuthError(
			f"Shopware rejected the credentials for account '{shopware_account}' "
			f"(HTTP {response.status_code})."
		)

	try:
		response.raise_for_status()
	except requests.exceptions.HTTPError as e:
		frappe.log_error(
			title="Shopware Auth: API Error", message=f"Account: {shopware_account}\n{e}\n{response.text}"
		)
		raise ShopwareAuthError(f"Shopware Admin API returned an error: {e}") from e

	data = response.json()
	return data["access_token"], int(data["expires_in"])
