"""Push Item name/description/meta fields to Shopware per storefront language."""

import requests

import frappe

from ecommerce_integrations.shopware6.api.auth import REQUEST_TIMEOUT, build_url, get_access_token
from ecommerce_integrations.shopware6.constants import (
	META_DESCRIPTION_FIELD,
	META_TITLE_FIELD,
	SHOPWARE_PRODUCT_ID_FIELD,
	SHOPWARE_VARIANT_ID_FIELD,
)

PRODUCT_ENDPOINT = "/api/product"


def push_translations(shopware_account: str) -> dict:
	"""Push name/description/meta_title/meta_description for every Item already
	pushed to Shopware as a standalone product or a variant (#16/#19 -
	`has_variants=0` covers both; template Items, `has_variants=1`, are correctly
	excluded), for every distinct language configured across this account's active
	Storefronts' domains (#7/#11).

	One item corresponds to one Shopware product; one PATCH /api/product/{id} call
	writes all its languages at once via a nested `translations` object keyed by
	language id. Live-verified this is the only way that actually works: the
	sub-resource endpoint named in the issue text (`PATCH
	/api/product/{id}/translations/{languageId}`) silently ignores the languageId in
	the URL and always overwrites the same (apparently default) translation slot,
	regardless of which language id is passed - confirmed by pushing two different
	languages to the same product and finding only the first row present afterwards.

	Returns {"pushed": int, "skipped_not_pushed": int, "failed": int}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, PRODUCT_ENDPOINT)

	language_ids = _collect_language_ids(shopware_account)
	if not language_ids:
		return {"pushed": 0, "skipped_not_pushed": 0, "failed": 0}

	items = frappe.get_all(
		"Item",
		filters={"has_variants": 0},
		fields=[
			"name",
			"item_name",
			"description",
			META_TITLE_FIELD,
			META_DESCRIPTION_FIELD,
			SHOPWARE_PRODUCT_ID_FIELD,
			SHOPWARE_VARIANT_ID_FIELD,
		],
	)

	pushed = 0
	skipped_not_pushed = 0
	failed = 0

	for item in items:
		# See price.py's push_prices() for why both fields are checked: a variant
		# Item (#19) stores its id under SHOPWARE_VARIANT_ID_FIELD, a standalone Item
		# (#16) only ever has SHOPWARE_PRODUCT_ID_FIELD set.
		product_id = item.get(SHOPWARE_VARIANT_ID_FIELD) or item.get(SHOPWARE_PRODUCT_ID_FIELD)
		if not product_id:
			skipped_not_pushed += 1
			continue

		try:
			_push_item_translations(item, product_id, language_ids, access_token, url)
		except requests.exceptions.RequestException as e:
			failed += 1
			frappe.log_error(title="Shopware Translation: Push Failed", message=f"Item: {item.name}\n{e}")
			continue
		pushed += 1

	return {"pushed": pushed, "skipped_not_pushed": skipped_not_pushed, "failed": failed}


def _collect_language_ids(shopware_account: str) -> set[str]:
	"""Return the distinct Shopware language IDs configured across all domains of
	this account's active Storefronts (#7/#11's `Shopware Storefront Domain.
	shopware_language_id`, already resolved and persisted - no live lookup here)."""
	storefronts = frappe.get_all(
		"Shopware Storefront", filters={"shopware_account": shopware_account, "is_active": 1}, pluck="name"
	)

	language_ids: set[str] = set()
	for storefront in storefronts:
		domains = frappe.get_all(
			"Shopware Storefront Domain",
			filters={"parent": storefront, "shopware_language_id": ["is", "set"]},
			pluck="shopware_language_id",
		)
		language_ids.update(domains)

	return language_ids


def _push_item_translations(
	item, product_id: str, language_ids: set[str], access_token: str, url: str
) -> None:
	"""PATCH this item's name/description/meta fields into every given Shopware
	product translation in a single request. Empty/unset ERPNext values are omitted
	rather than overwriting an existing translation with a blank."""
	translation_fields = {}
	if item.item_name:
		translation_fields["name"] = item.item_name
	if item.description:
		translation_fields["description"] = item.description
	if item.get(META_TITLE_FIELD):
		translation_fields["metaTitle"] = item.get(META_TITLE_FIELD)
	if item.get(META_DESCRIPTION_FIELD):
		translation_fields["metaDescription"] = item.get(META_DESCRIPTION_FIELD)

	if not translation_fields:
		return

	payload = {"translations": {language_id: translation_fields for language_id in language_ids}}
	response = requests.patch(
		f"{url}/{product_id}",
		json=payload,
		headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
