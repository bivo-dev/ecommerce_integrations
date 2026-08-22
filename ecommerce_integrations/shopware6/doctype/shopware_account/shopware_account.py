# Copyright (c) 2026, Frappe and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from ecommerce_integrations.shopware6.api.auth import ShopwareAuthError, get_version


class ShopwareAccount(Document):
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
