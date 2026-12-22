# Copyright (c) 2026, Frappe and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from ecommerce_integrations.shopware6.api.auth import ShopwareAuthError
from ecommerce_integrations.shopware6.api.sales_channel import list_sales_channel_domains


class ShopwareStorefront(Document):
	def validate(self) -> None:
		self._validate_unique_sales_channel_per_account()
		self._validate_unique_domain_languages()
		self._validate_price_list_currency()
		self._validate_warehouse_company()
		self._validate_eu_b2b_tax_template_company()

	@frappe.whitelist()
	def fetch_shopware_mapping(self) -> None:
		"""Match this storefront's domains against Shopware; fill sales_channel_id and
		per-domain shopware_language_id."""
		own_domains = {_normalize_url(row.domain): row for row in self.domains}

		try:
			domains = list_sales_channel_domains(self.shopware_account)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Fetch Failed"), indicator="red")
			return

		matching_channel_ids = set()
		for d in domains:
			row = own_domains.get(_normalize_url(d.get("url", "")))
			if not row:
				continue
			matching_channel_ids.add(d["salesChannelId"])
			row.shopware_language_id = d.get("languageId")

		if not matching_channel_ids:
			frappe.msgprint(
				_("No Shopware Sales Channel Domain matches any domain configured on this storefront."),
				title=_("No Match Found"),
				indicator="orange",
			)
		elif len(matching_channel_ids) > 1:
			frappe.msgprint(
				_(
					"Multiple Sales Channels match this storefront's domains, please set the ID manually: {0}"
				).format(", ".join(matching_channel_ids)),
				title=_("Ambiguous Match"),
				indicator="orange",
			)
		else:
			self.sales_channel_id = matching_channel_ids.pop()
			frappe.msgprint(
				_("Matched Shopware Sales Channel ID: {0}").format(self.sales_channel_id),
				title=_("Match Found"),
				indicator="green",
			)

	def _validate_unique_sales_channel_per_account(self) -> None:
		"""Orders find their storefront by Sales Channel ID, so two active storefronts
		of one account must not share it. They may share a country."""
		if not (self.is_active and self.sales_channel_id):
			return
		duplicate = frappe.db.get_value(
			"Shopware Storefront",
			{
				"shopware_account": self.shopware_account,
				"sales_channel_id": self.sales_channel_id,
				"is_active": 1,
				"name": ["!=", self.name],
			},
		)
		if duplicate:
			frappe.throw(
				_("Active storefront {0} already uses Shopware Sales Channel {1}.").format(
					duplicate, self.sales_channel_id
				)
			)

	def _validate_unique_domain_languages(self) -> None:
		seen_languages = set()
		for row in self.domains:
			if row.language in seen_languages:
				frappe.throw(_("Language {0} is assigned to more than one domain.").format(row.language))
			seen_languages.add(row.language)

	def _validate_price_list_currency(self) -> None:
		if not self.price_list:
			return
		price_list_currency = frappe.db.get_value("Price List", self.price_list, "currency")
		if price_list_currency and price_list_currency != self.currency:
			frappe.throw(
				_(
					"Price List {0} uses currency {1}, which does not match this storefront's currency {2}."
				).format(self.price_list, price_list_currency, self.currency)
			)

	def _validate_warehouse_company(self) -> None:
		if not self.warehouse:
			return
		warehouse_company = frappe.db.get_value("Warehouse", self.warehouse, "company")
		if warehouse_company and warehouse_company != self.company:
			frappe.throw(
				_(
					"Warehouse {0} belongs to company {1}, which does not match this storefront's company {2}."
				).format(self.warehouse, warehouse_company, self.company)
			)

	def _validate_eu_b2b_tax_template_company(self) -> None:
		if not self.eu_b2b_tax_template:
			return
		template_company = frappe.db.get_value(
			"Sales Taxes and Charges Template", self.eu_b2b_tax_template, "company"
		)
		if template_company and template_company != self.company:
			frappe.throw(
				_(
					"EU B2B Tax Template {0} belongs to company {1}, which does not match this storefront's company {2}."
				).format(self.eu_b2b_tax_template, template_company, self.company)
			)


def _normalize_url(url: str) -> str:
	"""Lowercase and strip a trailing slash so URL comparisons ignore that noise."""
	return url.strip().lower().rstrip("/")
