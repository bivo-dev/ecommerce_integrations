"""Import and push Shopware 6 products, including variants."""

import uuid

import requests

import frappe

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
PRODUCT_ENDPOINT = "/api/product"
TAX_SEARCH_ENDPOINT = "/api/search/tax"
CURRENCY_SEARCH_ENDPOINT = "/api/search/currency"
PROPERTY_GROUP_ENDPOINT = "/api/property-group"
PROPERTY_GROUP_SEARCH_ENDPOINT = "/api/search/property-group"
PROPERTY_GROUP_OPTION_ENDPOINT = "/api/property-group-option"
PROPERTY_GROUP_OPTION_SEARCH_ENDPOINT = "/api/search/property-group-option"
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
			frappe.log_error(
				title="Shopware Product: Fetch Failed", message=f"Account: {shopware_account}\n{e}"
			)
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
			"Item Group",
			filters={SHOPWARE_CATEGORY_ID_FIELD: ["is", "set"]},
			fields=["name", SHOPWARE_CATEGORY_ID_FIELD],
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


def push_items(shopware_account: str) -> dict:
	"""Push all simple ERPNext Items (no variants, no template - those are #19's
	scope) to Shopware as products: create a new product if the Item has no linked
	Shopware Product ID yet, otherwise update the existing one. Only item_code, name
	and active status are synced (per issue scope) - price/stock/tax are set to
	placeholder values on create only, to satisfy Shopware's mandatory fields, and are
	never touched again afterwards (#18's scope).

	Returns {"created": int, "updated": int, "failed": int}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, PRODUCT_ENDPOINT)

	tax_id = _get_fallback_tax_id(access_token, account)
	currency_id = _get_default_currency_id(access_token, account)

	items = frappe.get_all(
		"Item",
		filters={"has_variants": 0, "variant_of": ["in", ["", None]]},
		fields=["name", "item_code", "item_name", "disabled", SHOPWARE_PRODUCT_ID_FIELD],
	)

	created = 0
	updated = 0
	failed = 0

	for item in items:
		try:
			result = _push_item(item, access_token, url, tax_id, currency_id)
		except requests.exceptions.RequestException as e:
			failed += 1
			frappe.log_error(title="Shopware Product: Push Failed", message=f"Item: {item.name}\n{e}")
			continue

		if result == "created":
			created += 1
		else:
			updated += 1

	frappe.db.commit()

	return {"created": created, "updated": updated, "failed": failed}


def _get_fallback_tax_id(access_token: str, account) -> str:
	"""Return any existing Shopware tax entity's id. #16 only needs *a* valid taxId
	to satisfy Shopware's mandatory field on create - matching an ERPNext Item Tax
	Template to a specific rate is #18's scope."""
	response = requests.post(
		build_url(account, TAX_SEARCH_ENDPOINT),
		json={"limit": 1},
		headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	data = response.json().get("data", [])
	if not data:
		raise ShopwareAuthError("No tax rate found in Shopware - cannot push products without one.")
	return data[0]["id"]


def _get_default_currency_id(access_token: str, account) -> str:
	"""Return Shopware's system default currency id. `isSystemDefault` is a runtime
	field and cannot be used as a search filter (Shopware returns
	FRAMEWORK__RUNTIME_FIELD_IN_CRITERIA) - fetch all currencies and filter
	client-side instead. Needed only to satisfy the mandatory `price` object on
	create; the placeholder price itself carries no real amount - the real
	price/currency mapping is #18's scope."""
	response = requests.post(
		build_url(account, CURRENCY_SEARCH_ENDPOINT),
		json={"limit": 50},
		headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	for currency in response.json().get("data", []):
		if currency.get("isSystemDefault"):
			return currency["id"]
	raise ShopwareAuthError("No system default currency found in Shopware.")


def _push_item(item, access_token: str, url: str, tax_id: str, currency_id: str) -> str:
	"""Create or update a single simple Item as a Shopware product. Returns
	"created" or "updated". Raises requests.exceptions.RequestException on failure -
	the caller counts it and continues with the next item."""
	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
	existing_id = item.get(SHOPWARE_PRODUCT_ID_FIELD)

	if existing_id:
		response = requests.patch(
			f"{url}/{existing_id}",
			json={"name": item.item_name, "active": not item.disabled},
			headers=headers,
			timeout=REQUEST_TIMEOUT,
		)
		response.raise_for_status()
		return "updated"

	new_id = uuid.uuid4().hex
	response = requests.post(
		url,
		json={
			"id": new_id,
			"productNumber": item.item_code,
			"name": item.item_name,
			"active": not item.disabled,
			"taxId": tax_id,
			"stock": 0,
			"price": [{"currencyId": currency_id, "gross": 0, "net": 0, "linked": False}],
		},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	frappe.db.set_value("Item", item.name, SHOPWARE_PRODUCT_ID_FIELD, new_id, update_modified=False)
	return "created"


def push_variants(shopware_account: str) -> dict:
	"""Push ERPNext template Items (has_variants=1) and their variant children to
	Shopware: the template becomes a parent product carrying `configuratorSettings`,
	each variant becomes a child product with `parentId` + `options`. Item
	Attributes become Shopware property groups, their values - only the ones
	actually used by a variant, not the full declared value list - become
	property-group options (created or reused by name, cached per run, no
	persisted mapping in ERPNext).

	Every run pushes all matching templates/variants unconditionally, create if
	unlinked, update (name/active/configuratorSettings resp. options) if linked -
	same idempotent, non-deleting semantics as #16. Real variant prices/tax are
	#18's `push_prices()` scope, not duplicated here.

	Returns {"templates_created": int, "templates_updated": int,
	"variants_created": int, "variants_updated": int, "failed": int}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, PRODUCT_ENDPOINT)

	tax_id = _get_fallback_tax_id(access_token, account)
	currency_id = _get_default_currency_id(access_token, account)

	templates = frappe.get_all(
		"Item",
		filters={"has_variants": 1},
		fields=["name", "item_code", "item_name", "disabled", SHOPWARE_PRODUCT_ID_FIELD],
	)

	counts = {
		"templates_created": 0,
		"templates_updated": 0,
		"variants_created": 0,
		"variants_updated": 0,
		"failed": 0,
	}
	property_group_ids: dict[str, str] = {}
	property_option_ids: dict[tuple[str, str], str] = {}

	for template in templates:
		variants = frappe.get_all(
			"Item",
			filters={"variant_of": template.item_code},
			fields=["name", "item_code", "item_name", "disabled", SHOPWARE_VARIANT_ID_FIELD],
		)
		if not variants:
			continue

		try:
			option_ids_by_variant, all_option_ids = _resolve_variant_options(
				variants, access_token, account, property_group_ids, property_option_ids
			)
		except requests.exceptions.RequestException as e:
			counts["failed"] += 1
			frappe.log_error(title="Shopware Variant: Push Failed", message=f"Template: {template.name}\n{e}")
			continue

		try:
			result = _push_template(
				template, list(all_option_ids), access_token, account, url, tax_id, currency_id
			)
		except requests.exceptions.RequestException as e:
			counts["failed"] += 1
			frappe.log_error(title="Shopware Variant: Push Failed", message=f"Template: {template.name}\n{e}")
			continue
		counts[f"templates_{result}"] += 1

		parent_id = frappe.db.get_value("Item", template.name, SHOPWARE_PRODUCT_ID_FIELD)

		for variant in variants:
			try:
				result = _push_variant(
					variant,
					parent_id,
					option_ids_by_variant[variant.name],
					access_token,
					url,
					tax_id,
					currency_id,
				)
			except requests.exceptions.RequestException as e:
				counts["failed"] += 1
				frappe.log_error(title="Shopware Variant: Push Failed", message=f"Item: {variant.name}\n{e}")
				continue
			counts[f"variants_{result}"] += 1

	frappe.db.commit()

	return counts


def _resolve_variant_options(
	variants: list,
	access_token: str,
	account,
	property_group_ids: dict[str, str],
	property_option_ids: dict[tuple[str, str], str],
) -> tuple[dict[str, list[str]], set[str]]:
	"""Ensure a Shopware property group + option exists for every attribute/value
	actually used across `variants`' own `Item Variant Attribute` rows. Returns
	({variant Item name: [option ids]}, {all option ids used by any variant})."""
	option_ids_by_variant: dict[str, list[str]] = {}
	all_option_ids: set[str] = set()

	for variant in variants:
		rows = frappe.get_all(
			"Item Variant Attribute",
			filters={"parent": variant.name},
			fields=["attribute", "attribute_value"],
		)
		variant_option_ids = []
		for row in rows:
			if not row.attribute_value:
				continue
			group_id = _ensure_property_group(row.attribute, access_token, account, property_group_ids)
			option_id = _ensure_property_option(
				group_id, row.attribute_value, access_token, account, property_option_ids
			)
			variant_option_ids.append(option_id)
			all_option_ids.add(option_id)
		option_ids_by_variant[variant.name] = variant_option_ids

	return option_ids_by_variant, all_option_ids


def _ensure_property_group(name: str, access_token: str, account, cache: dict[str, str]) -> str:
	"""Return the id of the Shopware property group with this name, creating it if
	missing. Cached per push_variants() run - no persisted mapping in ERPNext."""
	if name in cache:
		return cache[name]

	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
	response = requests.post(
		build_url(account, PROPERTY_GROUP_SEARCH_ENDPOINT),
		json={"filter": [{"type": "equals", "field": "name", "value": name}], "limit": 1},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	data = response.json().get("data", [])
	if data:
		cache[name] = data[0]["id"]
		return cache[name]

	group_id = uuid.uuid4().hex
	response = requests.post(
		build_url(account, PROPERTY_GROUP_ENDPOINT),
		json={"id": group_id, "name": name, "displayType": "text", "sortingType": "alphanumeric"},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	cache[name] = group_id
	return group_id


def _ensure_property_option(
	group_id: str, value: str, access_token: str, account, cache: dict[tuple[str, str], str]
) -> str:
	"""Return the id of the Shopware property-group option with this value within
	the given group, creating it if missing. Cached per push_variants() run."""
	key = (group_id, value)
	if key in cache:
		return cache[key]

	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
	response = requests.post(
		build_url(account, PROPERTY_GROUP_OPTION_SEARCH_ENDPOINT),
		json={
			"filter": [
				{"type": "equals", "field": "groupId", "value": group_id},
				{"type": "equals", "field": "name", "value": value},
			],
			"limit": 1,
		},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	data = response.json().get("data", [])
	if data:
		cache[key] = data[0]["id"]
		return cache[key]

	option_id = uuid.uuid4().hex
	response = requests.post(
		build_url(account, PROPERTY_GROUP_OPTION_ENDPOINT),
		json={"id": option_id, "groupId": group_id, "name": value},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	cache[key] = option_id
	return option_id


def _push_template(
	item, option_ids: list[str], access_token: str, account, url: str, tax_id: str, currency_id: str
) -> str:
	"""Create or update a template Item as a Shopware parent product, with
	configuratorSettings covering every option actually used by its variants (sent
	on both create and update, so an existing product doesn't lose its configurator
	axis on a later run). Returns "created" or "updated".

	On update, existing configuratorSettings are deleted first, one by one, before
	the new list is PATCHed in. Live-verified this is required: re-sending an
	optionId that's already linked from a prior run fails with a 500 foreign key
	violation (`product_configurator_setting.property_group_option_id`); deleting
	first and then re-linking works cleanly. Variant `options` doesn't have this
	problem (re-sending an already-linked option there succeeds), so the clear-first
	step is only needed here - see docs/stolperfallen.md."""
	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
	existing_id = item.get(SHOPWARE_PRODUCT_ID_FIELD)
	configurator_settings = [{"optionId": option_id} for option_id in option_ids]

	if existing_id:
		_clear_configurator_settings(existing_id, access_token, account)
		response = requests.patch(
			f"{url}/{existing_id}",
			json={
				"name": item.item_name,
				"active": not item.disabled,
				"configuratorSettings": configurator_settings,
			},
			headers=headers,
			timeout=REQUEST_TIMEOUT,
		)
		response.raise_for_status()
		return "updated"

	new_id = uuid.uuid4().hex
	response = requests.post(
		url,
		json={
			"id": new_id,
			"productNumber": item.item_code,
			"name": item.item_name,
			"active": not item.disabled,
			"taxId": tax_id,
			"stock": 0,
			"price": [{"currencyId": currency_id, "gross": 0, "net": 0, "linked": False}],
			"configuratorSettings": configurator_settings,
		},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	frappe.db.set_value("Item", item.name, SHOPWARE_PRODUCT_ID_FIELD, new_id, update_modified=False)
	return "created"


def _clear_configurator_settings(product_id: str, access_token: str, account) -> None:
	"""Delete every existing product-configurator-setting row on this product, one
	by one via its own endpoint - required before re-PATCHing configuratorSettings
	on update, see _push_template's docstring."""
	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
	response = requests.post(
		build_url(account, PRODUCT_SEARCH_ENDPOINT),
		json={
			"filter": [{"type": "equals", "field": "id", "value": product_id}],
			"associations": {"configuratorSettings": {}},
		},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	data = response.json().get("data", [])
	if not data:
		return

	for setting in data[0].get("configuratorSettings") or []:
		response = requests.delete(
			build_url(account, f"{PRODUCT_ENDPOINT}/{product_id}/configurator-settings/{setting['id']}"),
			headers=headers,
			timeout=REQUEST_TIMEOUT,
		)
		response.raise_for_status()


def _push_variant(
	item, parent_id: str, option_ids: list[str], access_token: str, url: str, tax_id: str, currency_id: str
) -> str:
	"""Create or update a variant Item as a Shopware child product linked to its
	parent via `parentId`, with `options` covering its own attribute values (sent
	on both create and update, same reasoning as _push_template). Returns
	"created" or "updated"."""
	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
	existing_id = item.get(SHOPWARE_VARIANT_ID_FIELD)
	options = [{"id": option_id} for option_id in option_ids]

	if existing_id:
		response = requests.patch(
			f"{url}/{existing_id}",
			json={
				"name": item.item_name,
				"active": not item.disabled,
				"parentId": parent_id,
				"options": options,
			},
			headers=headers,
			timeout=REQUEST_TIMEOUT,
		)
		response.raise_for_status()
		return "updated"

	new_id = uuid.uuid4().hex
	response = requests.post(
		url,
		json={
			"id": new_id,
			"parentId": parent_id,
			"productNumber": item.item_code,
			"name": item.item_name,
			"active": not item.disabled,
			"taxId": tax_id,
			"stock": 0,
			"price": [{"currencyId": currency_id, "gross": 0, "net": 0, "linked": False}],
			"options": options,
		},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	response.raise_for_status()
	frappe.db.set_value("Item", item.name, SHOPWARE_VARIANT_ID_FIELD, new_id, update_modified=False)
	return "created"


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
				"item_attribute_values",
				{"attribute_value": value, "abbr": _generate_abbr(value, existing_abbrs)},
			)
			existing.add(value.lower())
			added = True
	if added:
		item_attribute.save(ignore_permissions=True)
