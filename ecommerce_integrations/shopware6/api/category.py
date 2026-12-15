"""Import Shopware 6 categories as ERPNext Item Groups."""

import requests

import frappe
from frappe.utils.nestedset import rebuild_tree

from ecommerce_integrations.shopware6.api.auth import (
	REQUEST_TIMEOUT,
	ShopwareAuthError,
	build_url,
	get_access_token,
)
from ecommerce_integrations.shopware6.constants import SHOPWARE_CATEGORY_ID_FIELD

CATEGORY_SEARCH_ENDPOINT = "/api/search/category"
PAGE_SIZE = 100
ROOT_ITEM_GROUP = "All Item Groups"


def list_categories(shopware_account: str) -> list[dict]:
	"""Return all Shopware categories (id, parentId, name, active) for the given account."""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	url = build_url(account, CATEGORY_SEARCH_ENDPOINT)

	categories = []
	page = 1
	while True:
		try:
			response = requests.post(
				url,
				json={"page": page, "limit": PAGE_SIZE},
				# Without this, Shopware returns JSON:API format (fields nested under
				# "attributes") instead of the flat shape this module expects.
				headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
				timeout=REQUEST_TIMEOUT,
			)
			response.raise_for_status()
		except requests.exceptions.RequestException as e:
			frappe.log_error(
				title="Shopware Category: Fetch Failed", message=f"Account: {shopware_account}\n{e}"
			)
			raise ShopwareAuthError(f"Could not fetch categories from Shopware: {e}") from e

		page_data = response.json().get("data", [])
		categories.extend(page_data)
		if len(page_data) < PAGE_SIZE:
			break
		page += 1

	return categories


def import_categories(shopware_account: str) -> dict:
	"""Import Shopware categories as ERPNext Item Groups, preserving hierarchy.

	Returns {"created": int, "skipped": int}.
	"""
	categories = list_categories(shopware_account)
	by_id = {c["id"]: c for c in categories}

	children_of: dict[str, list[str]] = {}
	for c in categories:
		children_of.setdefault(c.get("parentId"), []).append(c["id"])

	created = 0
	skipped = 0

	def import_node(category_id: str, parent_item_group: str) -> None:
		nonlocal created, skipped
		node = by_id[category_id]
		is_group = 1 if children_of.get(category_id) else 0

		existing_name = frappe.db.get_value("Item Group", {SHOPWARE_CATEGORY_ID_FIELD: category_id}, "name")
		if existing_name:
			skipped += 1
		else:
			item_group_name = _unique_item_group_name(node["name"], category_id)
			frappe.get_doc(
				{
					"doctype": "Item Group",
					"item_group_name": item_group_name,
					"parent_item_group": parent_item_group,
					"is_group": is_group,
					SHOPWARE_CATEGORY_ID_FIELD: category_id,
				}
			).insert(ignore_permissions=True)
			created += 1

		for child_id in children_of.get(category_id, []):
			import_node(child_id, existing_name or item_group_name)

	# Roots are categories whose parent wasn't part of the fetched set (Shopware's
	# hidden per-sales-channel root categories fall in here too).
	root_ids = [c["id"] for c in categories if c.get("parentId") not in by_id]
	for root_id in root_ids:
		import_node(root_id, ROOT_ITEM_GROUP)

	frappe.db.commit()
	rebuild_tree("Item Group")

	return {"created": created, "skipped": skipped}


def _unique_item_group_name(name: str, category_id: str) -> str:
	"""Return `name`, or a disambiguated variant if an unrelated Item Group already uses it."""
	if not frappe.db.exists("Item Group", name):
		return name
	return f"{name} (Shopware {category_id[:8]})"
