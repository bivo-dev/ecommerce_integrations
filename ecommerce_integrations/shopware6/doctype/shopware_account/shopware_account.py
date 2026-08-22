# Copyright (c) 2026, Frappe and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.model.document import Document

from ecommerce_integrations.shopware6.api.auth import ShopwareAuthError, get_version
from ecommerce_integrations.shopware6.api.category import import_categories as _import_categories
from ecommerce_integrations.shopware6.constants import SHOPWARE_CATEGORY_ID_FIELD


class ShopwareAccount(Document):
	def validate(self) -> None:
		if self.is_active:
			setup_custom_fields()

	@frappe.whitelist()
	def test_connection(self) -> None:
		"""Verify stored credentials by authenticating and fetching the Shopware version."""
		if self.is_new():
			frappe.msgprint(_("Please save the account before testing the connection."), indicator="orange")
			return

		try:
			version = get_version(self.name, force_renew=True)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Connection Failed"), indicator="red")
			return

		frappe.msgprint(
			_("Connected successfully. Shopware version: {0}").format(version),
			title=_("Connection Successful"),
			indicator="green",
		)

	@frappe.whitelist()
	def import_categories(self) -> None:
		"""Import Shopware categories from this account as ERPNext Item Groups."""
		try:
			result = _import_categories(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Import Failed"), indicator="red")
			return

		frappe.msgprint(
			_("Imported {0} new Item Group(s), {1} already existed.").format(
				result["created"], result["skipped"]
			),
			title=_("Category Import Complete"),
			indicator="green",
		)


def setup_custom_fields() -> None:
	"""Create the shopware_category_id custom field on Item Group, if not already present."""
	create_custom_fields(
		{
			"Item Group": [
				dict(
					fieldname=SHOPWARE_CATEGORY_ID_FIELD,
					label="Shopware Category ID",
					fieldtype="Data",
					insert_after="item_group_name",
					read_only=1,
					print_hide=1,
				)
			]
		}
	)
