"""Determine B2B/B2C customer type and EU cross-border reverse charge for a Shopware order."""

import frappe

EU_COUNTRY_CODES = frozenset(
    {
        "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
        "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
    }
)


class MissingReverseChargeTemplate(Exception):
    """Raised when an order needs EU reverse charge but its Storefront has no
    eu_b2b_tax_template configured - never guessed, must be fixed in the Storefront."""


def determine_customer_tax_treatment(order_data: dict, storefront: str) -> dict:
    """Decide B2C vs. B2B and whether EU cross-border reverse charge applies for a
    Shopware order, consumed by the future order-import logic (#30).

    Requires `order_data` fetched with `orderCustomer`, `billingAddress.country`, and
    `deliveries.shippingOrderAddress.country` associations (`Accept: application/json`,
    per docs/stolperfallen.md's JSON:API trap) - otherwise `company`/`vatIds`/`country`
    read back empty instead of raising, since Shopware simply omits unrequested
    associations rather than erroring.

    B2B detection matches Marcel's fork's existing signal
    (`_find_existing_customer_to_link()`): a non-empty `company` or `vatIds` on the
    order's customer snapshot. Reverse charge additionally requires a real VAT ID
    (a bare company name isn't enough), the storefront's own company to be in the EU,
    and a delivery country that's both in the EU and different from the storefront's
    own company's country - domestic B2B (same country) is taxed normally via #23's
    Storefront+Rate->Account mapping, same as B2C. The origin-country check (#26)
    matters for any non-EU-origin storefront (e.g. a Swiss company selling to a German
    business): reverse charge (Art. 138 MwStSystRL) only ever applies *between* two EU
    member states, never from a third country - without this check a valid EU VAT ID
    on the buyer's side alone would have incorrectly triggered it.

    Returns {"customer_type": "B2B"|"B2C", "reverse_charge": bool, "tax_template": str|None}.
    `tax_template` is only set when `reverse_charge` is True.
    """
    order_customer = order_data.get("orderCustomer") or {}
    company = order_customer.get("company")
    vat_ids = order_customer.get("vatIds") or []
    customer_type = "B2B" if (company or vat_ids) else "B2C"

    deliveries = order_data.get("deliveries") or []
    if deliveries:
        destination_country = ((deliveries[0].get("shippingOrderAddress") or {}).get("country") or {}).get("iso")
    else:
        destination_country = ((order_data.get("billingAddress") or {}).get("country") or {}).get("iso")

    storefront_company = frappe.db.get_value("Shopware Storefront", storefront, "company")
    origin_country_name = frappe.db.get_value("Company", storefront_company, "country")
    origin_country = frappe.db.get_value("Country", origin_country_name, "code")
    origin_country = origin_country.upper() if origin_country else None

    reverse_charge = bool(
        customer_type == "B2B"
        and vat_ids
        and origin_country
        and origin_country in EU_COUNTRY_CODES
        and destination_country
        and destination_country in EU_COUNTRY_CODES
        and destination_country != origin_country
    )

    tax_template = None
    if reverse_charge:
        tax_template = frappe.db.get_value("Shopware Storefront", storefront, "eu_b2b_tax_template")
        if not tax_template:
            frappe.throw(
                f"Storefront {storefront} has no eu_b2b_tax_template configured, "
                "but this order requires EU reverse charge.",
                exc=MissingReverseChargeTemplate,
            )

    return {
        "customer_type": customer_type,
        "reverse_charge": reverse_charge,
        "tax_template": tax_template,
    }
