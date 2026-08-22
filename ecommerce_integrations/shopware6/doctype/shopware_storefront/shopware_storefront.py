# Copyright (c) 2026, Frappe and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ShopwareStorefront(Document):
	def validate(self) -> None:
		self._validate_unique_country_per_account()
		self._validate_unique_domain_languages()

	def _validate_unique_country_per_account(self) -> None:
		duplicate = frappe.db.exists(
			"Shopware Storefront",
			{
				"shopware_account": self.shopware_account,
				"country": self.country,
				"name": ["!=", self.name],
			},
		)
		if duplicate:
			frappe.throw(
				_("Shopware Account {0} already has a storefront for country {1}.").format(
					self.shopware_account, self.country
				)
			)

	def _validate_unique_domain_languages(self) -> None:
		seen_languages = set()
		for row in self.domains:
			if row.language in seen_languages:
				frappe.throw(_("Language {0} is assigned to more than one domain.").format(row.language))
			seen_languages.add(row.language)
