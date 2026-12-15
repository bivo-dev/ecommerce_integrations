# Copyright (c) 2026, Frappe and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.model.document import Document

from ecommerce_integrations.shopware6.api.auth import ShopwareAuthError, get_version
from ecommerce_integrations.shopware6.api.category import import_categories as _import_categories
from ecommerce_integrations.shopware6.api.image import push_images as _push_images
from ecommerce_integrations.shopware6.api.order import import_orders as _import_orders
from ecommerce_integrations.shopware6.api.price import push_prices as _push_prices
from ecommerce_integrations.shopware6.api.product import import_products as _import_products
from ecommerce_integrations.shopware6.api.product import push_items as _push_items
from ecommerce_integrations.shopware6.api.product import push_variants as _push_variants
from ecommerce_integrations.shopware6.api.product_data import push_product_data as _push_product_data
from ecommerce_integrations.shopware6.api.reconcile import reconcile_items as _reconcile_items
from ecommerce_integrations.shopware6.api.stock import push_stock as _push_stock
from ecommerce_integrations.shopware6.api.translation import push_translations as _push_translations
from ecommerce_integrations.shopware6.constants import (
	CUSTOMER_ID_FIELD,
	META_DESCRIPTION_FIELD,
	META_TITLE_FIELD,
	SHOPWARE_CATEGORY_ID_FIELD,
	SHOPWARE_IMAGE_HASH_FIELD,
	SHOPWARE_ORDER_ID_FIELD,
	SHOPWARE_ORDER_NUMBER_FIELD,
	SHOPWARE_ORDER_STATUS_FIELD,
	SHOPWARE_PRODUCT_ID_FIELD,
	SHOPWARE_STOCK_SYNCED_AT_FIELD,
	SHOPWARE_STOCK_SYNCED_QTY_FIELD,
	SHOPWARE_VARIANT_ID_FIELD,
)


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

	@frappe.whitelist()
	def import_products(self) -> None:
		"""Import Shopware products from this account as ERPNext Items."""
		try:
			result = _import_products(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Import Failed"), indicator="red")
			return

		frappe.msgprint(
			_("Imported {0} new Item(s), {1} already existed.").format(result["created"], result["skipped"]),
			title=_("Product Import Complete"),
			indicator="green",
		)

	@frappe.whitelist()
	def import_orders(self) -> None:
		"""Import new Shopware orders from this account as ERPNext Sales Orders (#27)."""
		try:
			result = _import_orders(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Import Failed"), indicator="red")
			return

		message = _(
			"Imported {0} new Sales Order(s). Skipped: {1} already imported, {2} cancelled, "
			"{3} unknown storefront, {4} unknown customer, {5} unresolvable item, {6} unmapped tax rate."
		).format(
			result["created"],
			result["skipped_existing"],
			result["skipped_cancelled"],
			result["skipped_no_storefront"],
			result["skipped_no_customer"],
			result["skipped_item_not_found"],
			result["skipped_no_tax_mapping"],
		)
		if result["failed"]:
			message += " " + _("{0} order(s) failed - see Error Log for details.").format(result["failed"])

		frappe.msgprint(
			message,
			title=_("Order Import Complete"),
			indicator="orange" if result["failed"] else "green",
		)

	@frappe.whitelist()
	def reconcile_items(self) -> None:
		"""Link pre-existing ERPNext Items to Shopware products/variants by item_code."""
		try:
			result = _reconcile_items(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Reconciliation Failed"), indicator="red")
			return

		frappe.msgprint(
			_("Linked {0} Item(s). {1} already linked, {2} not found in Shopware.").format(
				result["linked"], result["already_linked"], result["not_found"]
			),
			title=_("Reconciliation Complete"),
			indicator="green",
		)

	@frappe.whitelist()
	def push_items(self) -> None:
		"""Push ERPNext Items (item_code, name, active status) to this account's Shopware shop."""
		try:
			result = _push_items(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Push Failed"), indicator="red")
			return

		message = _("Created {0} new product(s), updated {1}.").format(result["created"], result["updated"])
		if result["failed"]:
			message += " " + _("{0} item(s) failed - see Error Log for details.").format(result["failed"])

		frappe.msgprint(
			message,
			title=_("Push Complete"),
			indicator="orange" if result["failed"] else "green",
		)

	@frappe.whitelist()
	def push_translations(self) -> None:
		"""Push name/description/meta_title/meta_description per storefront language for Items already pushed to Shopware."""
		try:
			result = _push_translations(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Push Failed"), indicator="red")
			return

		message = _("Pushed {0} translation(s). {1} item(s) not yet pushed to Shopware, skipped.").format(
			result["pushed"], result["skipped_not_pushed"]
		)
		if result["failed"]:
			message += " " + _("{0} translation(s) failed - see Error Log for details.").format(
				result["failed"]
			)

		frappe.msgprint(
			message,
			title=_("Push Complete"),
			indicator="orange" if result["failed"] else "green",
		)

	@frappe.whitelist()
	def push_prices(self) -> None:
		"""Push real prices and tax id per storefront currency for Items already pushed to Shopware."""
		try:
			result = _push_prices(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Push Failed"), indicator="red")
			return

		message = _(
			"Pushed {0} price(s). {1} item(s) not yet pushed to Shopware, {2} without a price in any"
			" storefront's price list, {3} without an Item Tax Template - all skipped."
		).format(
			result["pushed"],
			result["skipped_not_pushed"],
			result["skipped_no_price"],
			result["skipped_no_tax_rate"],
		)
		if result["failed"]:
			message += " " + _("{0} price(s) failed - see Error Log for details.").format(result["failed"])

		frappe.msgprint(
			message,
			title=_("Push Complete"),
			indicator="orange" if result["failed"] else "green",
		)

	@frappe.whitelist()
	def push_variants(self) -> None:
		"""Push template Items and their variant children to Shopware as a parent product with configurator-linked variants."""
		try:
			result = _push_variants(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Push Failed"), indicator="red")
			return

		message = _(
			"Pushed {0} new template(s), updated {1}. Pushed {2} new variant(s), updated {3}."
		).format(
			result["templates_created"],
			result["templates_updated"],
			result["variants_created"],
			result["variants_updated"],
		)
		if result["failed"]:
			message += " " + _("{0} template(s)/variant(s) failed - see Error Log for details.").format(
				result["failed"]
			)

		frappe.msgprint(
			message,
			title=_("Push Complete"),
			indicator="orange" if result["failed"] else "green",
		)

	@frappe.whitelist()
	def push_stock(self) -> None:
		"""Push real stock levels for Items already pushed to Shopware, reading from each active Storefront's configured warehouse. Always a full sync (#22) - the hourly scheduled job (#21) is the delta-only path."""
		try:
			result = _push_stock(self.name, full_sync=True)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Push Failed"), indicator="red")
			return

		message = _(
			"Pushed {0} stock level(s). {1} item(s) not yet pushed to Shopware, {2} without a"
			" resolvable warehouse - all skipped."
		).format(result["pushed"], result["skipped_not_pushed"], result["skipped_no_warehouse"])
		if result["failed"]:
			message += " " + _("{0} item(s) failed - see Error Log for details.").format(result["failed"])

		frappe.msgprint(
			message,
			title=_("Push Complete"),
			indicator="orange" if result["failed"] else "green",
		)

	@frappe.whitelist()
	def push_images(self) -> None:
		"""Push Item.image (cover) plus any additional image File attachments as a
		gallery for Items already pushed to Shopware. Delta-detection skips an item
		whose combined image hash hasn't changed since the last successful push (#31)."""
		try:
			result = _push_images(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Push Failed"), indicator="red")
			return

		message = _(
			"Pushed {0} item(s)' images. {1} item(s) not yet pushed to Shopware, {2} without any"
			" image, {3} unchanged since last push - all skipped."
		).format(
			result["pushed"],
			result["skipped_not_pushed"],
			result["skipped_no_image"],
			result["skipped_unchanged"],
		)
		if result["failed"]:
			message += " " + _("{0} item(s) failed - see Error Log for details.").format(result["failed"])

		frappe.msgprint(
			message,
			title=_("Push Complete"),
			indicator="orange" if result["failed"] else "green",
		)

	@frappe.whitelist()
	def push_product_data(self) -> None:
		"""Push EAN, brand (as Shopware manufacturer), customs tariff number and
		weight for Items already pushed to Shopware. No delta-detection - always a
		full push of whichever of the four fields the Item currently has (#36)."""
		try:
			result = _push_product_data(self.name)
		except ShopwareAuthError as e:
			frappe.msgprint(str(e), title=_("Push Failed"), indicator="red")
			return

		message = _(
			"Pushed data for {0} item(s). {1} item(s) not yet pushed to Shopware, {2} without any"
			" of the four fields, {3} with a weight but no mappable weight UOM - all skipped."
		).format(
			result["pushed"],
			result["skipped_not_pushed"],
			result["skipped_no_data"],
			result["skipped_no_weight_uom"],
		)
		if result["failed"]:
			message += " " + _("{0} item(s) failed - see Error Log for details.").format(result["failed"])

		frappe.msgprint(
			message,
			title=_("Push Complete"),
			indicator="orange" if result["failed"] else "green",
		)


def setup_custom_fields() -> None:
	"""Create the Shopware ID custom fields on Item Group and Item, if not already present."""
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
			],
			"Item": [
				dict(
					fieldname=SHOPWARE_PRODUCT_ID_FIELD,
					label="Shopware Product ID",
					fieldtype="Data",
					insert_after="item_code",
					read_only=1,
					print_hide=1,
				),
				dict(
					fieldname=SHOPWARE_VARIANT_ID_FIELD,
					label="Shopware Variant ID",
					fieldtype="Data",
					insert_after=SHOPWARE_PRODUCT_ID_FIELD,
					read_only=1,
					print_hide=1,
				),
				dict(
					fieldname=META_TITLE_FIELD,
					label="Meta Title",
					fieldtype="Data",
					insert_after="description",
				),
				dict(
					fieldname=META_DESCRIPTION_FIELD,
					label="Meta Description",
					fieldtype="Small Text",
					insert_after=META_TITLE_FIELD,
				),
				dict(
					fieldname=SHOPWARE_STOCK_SYNCED_QTY_FIELD,
					label="Shopware Stock Synced Qty",
					fieldtype="Int",
					insert_after=META_DESCRIPTION_FIELD,
					read_only=1,
					print_hide=1,
				),
				dict(
					fieldname=SHOPWARE_STOCK_SYNCED_AT_FIELD,
					label="Shopware Stock Synced On",
					fieldtype="Datetime",
					insert_after=SHOPWARE_STOCK_SYNCED_QTY_FIELD,
					read_only=1,
					print_hide=1,
				),
				dict(
					fieldname=SHOPWARE_IMAGE_HASH_FIELD,
					label="Shopware Image Hash",
					fieldtype="Data",
					insert_after=SHOPWARE_STOCK_SYNCED_AT_FIELD,
					read_only=1,
					print_hide=1,
					hidden=1,
				),
			],
			"Sales Order": [
				dict(
					fieldname=SHOPWARE_ORDER_ID_FIELD,
					label="Shopware Order ID",
					fieldtype="Data",
					insert_after="title",
					read_only=1,
					print_hide=1,
				),
				dict(
					fieldname=SHOPWARE_ORDER_NUMBER_FIELD,
					label="Shopware Order Number",
					fieldtype="Data",
					insert_after=SHOPWARE_ORDER_ID_FIELD,
					read_only=1,
					print_hide=1,
				),
				dict(
					fieldname=SHOPWARE_ORDER_STATUS_FIELD,
					label="Shopware Order Status",
					fieldtype="Data",
					insert_after=SHOPWARE_ORDER_NUMBER_FIELD,
					read_only=1,
					print_hide=1,
				),
			],
			"Customer": [
				dict(
					fieldname=CUSTOMER_ID_FIELD,
					label="Shopware Customer ID",
					fieldtype="Data",
					insert_after="customer_name",
					read_only=1,
					print_hide=1,
				),
			],
		}
	)
