"""Resolve or create the ERPNext Customer for a Shopware order (#28).

Follows this repo's own established `EcommerceCustomer` pattern
(`ecommerce_integrations/controllers/customer.py`), already used by
`shopify/customer.py:ShopifyCustomer` - not something specific to Shopware.
Placed at `shopware6/customer.py` (top-level, next to `shopware6/utils/`),
mirroring `shopify/customer.py`'s placement, rather than under `api/` -
`ShopwareCustomer` is a reusable class wrapping ERPNext-side Customer/
Address/Contact creation, not a Shopware Admin API call wrapper like the
modules under `api/`.
"""

from typing import Any

import frappe
from frappe.utils.nestedset import get_root_of

from ecommerce_integrations.controllers.customer import EcommerceCustomer
from ecommerce_integrations.shopware6.constants import CUSTOMER_ID_FIELD
from ecommerce_integrations.shopware6.utils.tax import determine_customer_tax_treatment

MODULE_NAME = "shopware6"


class ShopwareCustomer(EcommerceCustomer):
	def __init__(self, customer_id: str):
		super().__init__(customer_id, CUSTOMER_ID_FIELD, MODULE_NAME)

	def sync_customer(self, customer_name: str, customer_group: str) -> None:
		"""Temporary override of `EcommerceCustomer.sync_customer()` (upstream bug, see #34 /
		frappe/ecommerce_integrations#465): the base implementation stores `_("Individual")` -
		on a non-English site this saves the *translated* string (e.g. "Einzelperson" on a
		German site) instead of the literal Select option, which ERPNext core then rejects.

		Identical to the base implementation except for the literal `"Individual"` value.
		Remove this override once the upstream fix lands and this bench has resynced."""
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"name": self.customer_id,
				self.customer_id_field: self.customer_id,
				"customer_name": customer_name,
				"customer_group": customer_group,
				"territory": get_root_of("Territory"),
				"customer_type": "Individual",
			}
		)

		customer.flags.ignore_mandatory = True
		customer.insert(ignore_permissions=True)


def get_or_create_customer(order_data: dict[str, Any], storefront) -> str | None:
	"""Return the ERPNext Customer name for this order's `orderCustomer`,
	creating one (with a Billing/Shipping Address and a Contact) if none
	exists yet. Never updates an already-existing Customer's address/contact
	on a repeat order - out of #28's scope, only new-customer creation was
	asked for.

	Resolution order: Shopware `customerId` (stable, primary) - falls back to
	an e-mail match against an existing ERPNext `Customer` (for a customer
	that already existed in ERPNext before this integration), backfilling
	`shopware_customer_id` onto it rather than creating a duplicate.

	Returns `None` for the genuine edge case of an order with neither a
	`customerId` nor an e-mail (should never happen in practice - Shopware
	requires an e-mail even for guest checkout) - the caller decides how to
	treat an unresolvable order, this module never guesses a customer."""
	order_customer = order_data.get("orderCustomer") or {}
	shopware_customer_id = order_customer.get("customerId")
	email = order_customer.get("email")

	if shopware_customer_id:
		sw_customer = ShopwareCustomer(shopware_customer_id)
		if sw_customer.is_synced():
			return sw_customer.get_customer_doc().name

	if email:
		existing = _find_customer_by_email(email)
		if existing:
			if shopware_customer_id:
				frappe.db.set_value("Customer", existing, CUSTOMER_ID_FIELD, shopware_customer_id)
			return existing

	if not shopware_customer_id:
		return None

	return _create_customer(order_data, shopware_customer_id, storefront)


def _resolve_customer_group() -> str:
	"""Return the Customer Group configured as `Selling Settings.customer_group`.

	`frappe.utils.nestedset.get_root_of("Customer Group")` always returns the
	*root* node, which is by nested-set definition a group-type node - ERPNext
	core's `Customer.validate_customer_group()` always rejects that, so it can
	never be used as a fallback. Rather than guessing which of the site's
	other Customer Groups might be the "right" default, this fails loud and
	asks for explicit configuration - same principle as the missing
	street/city check below."""
	customer_group = frappe.db.get_single_value("Selling Settings", "customer_group")
	if not customer_group or frappe.db.get_value("Customer Group", customer_group, "is_group"):
		frappe.throw(
			"Selling Settings.customer_group is not set to a valid (non-group) Customer Group. "
			"Please configure a default Customer Group before importing Shopware orders."
		)
	return customer_group


def _find_customer_by_email(email: str) -> str | None:
	contact = frappe.db.get_value("Contact Email", {"email_id": email}, "parent")
	if not contact:
		return None
	return frappe.db.get_value(
		"Dynamic Link", {"parent": contact, "parenttype": "Contact", "link_doctype": "Customer"}, "link_name"
	)


def _create_customer(order_data: dict[str, Any], shopware_customer_id: str, storefront) -> str:
	order_customer = order_data.get("orderCustomer") or {}
	billing_address = order_data.get("billingAddress") or {}
	email = order_customer.get("email")

	company = order_customer.get("company")
	first_name = order_customer.get("firstName") or ""
	last_name = order_customer.get("lastName") or ""
	customer_name = (
		company
		or f"{first_name} {last_name}".strip()
		or email
		or f"Shopware Customer {shopware_customer_id[:8]}"
	)

	customer_group = _resolve_customer_group()

	sw_customer = ShopwareCustomer(shopware_customer_id)
	sw_customer.sync_customer(customer_name, customer_group)
	customer_doc = sw_customer.get_customer_doc()

	tax_treatment = determine_customer_tax_treatment(order_data, storefront.name)
	customer_doc.customer_type = "Company" if tax_treatment["customer_type"] == "B2B" else "Individual"

	vat_ids = order_customer.get("vatIds") or []
	tax_id = vat_ids[0] if vat_ids else billing_address.get("vatId")
	if tax_id:
		customer_doc.tax_id = tax_id

	# Deliberately NOT setting customer_doc.email_id here: ERPNext core's
	# `Customer.on_update() -> create_primary_contact()` auto-creates a Contact
	# whenever email_id/mobile_no/first_name/last_name is set on the Customer,
	# which would duplicate the explicit create_customer_contact() call below.
	# Our own `_find_customer_by_email()` dedup already reads the Contact's
	# `Contact Email` child table, not `Customer.email_id`, so this field isn't
	# needed for that lookup to work.
	customer_doc.save(ignore_permissions=True)

	if billing_address:
		sw_customer.create_customer_address(
			_map_address_fields(billing_address, "Billing", customer_doc.name, email)
		)

	shipping_address = ((order_data.get("deliveries") or [{}])[0]).get("shippingOrderAddress") or {}
	if shipping_address and shipping_address.get("id") != billing_address.get("id"):
		sw_customer.create_customer_address(
			_map_address_fields(shipping_address, "Shipping", customer_doc.name, email)
		)

	sw_customer.create_customer_contact(
		{
			"first_name": first_name or customer_name,
			"last_name": last_name,
			"email_ids": [{"email_id": email, "is_primary": 1}] if email else [],
		}
	)

	return customer_doc.name


def _map_address_fields(
	shopware_address: dict[str, Any], address_type: str, customer_name: str, email: str | None
) -> dict[str, Any]:
	"""Map a Shopware order address (`billingAddress`/`shippingOrderAddress`) to
	ERPNext `Address` fields. `address_title` is the customer name, matching
	`shopify/customer.py`'s convention - Frappe auto-appends `address_type` to
	form the document name (`<title>-<type>`), so passing anything but the
	customer's own name here would either collide across customers or double
	the type in the resulting name."""
	street = shopware_address.get("street")
	city = shopware_address.get("city")
	if not street or not city:
		frappe.throw(
			f"Shopware address payload is missing street/city ({address_type}) for customer "
			f"{customer_name}; refusing to create an Address with invented placeholders."
		)

	country_iso = ((shopware_address.get("country") or {}).get("iso") or "").lower()
	country = frappe.db.get_value("Country", {"code": country_iso}, "name") if country_iso else None
	if not country:
		frappe.throw(f"No ERPNext Country found for ISO code {country_iso!r} ({address_type} address).")

	country_state = shopware_address.get("countryState") or {}

	address_fields = {
		"address_title": customer_name,
		"address_type": address_type,
		"address_line1": street,
		"address_line2": shopware_address.get("additionalAddressLine1") or "",
		"city": city,
		"state": country_state.get("name") or "",
		"pincode": shopware_address.get("zipcode") or "",
		"country": country,
		"is_primary_address": 1 if address_type == "Billing" else 0,
		"is_shipping_address": 1 if address_type == "Shipping" else 0,
	}
	if email:
		address_fields["email_id"] = email
	phone = shopware_address.get("phoneNumber")
	if phone:
		address_fields["phone"] = phone

	return address_fields
