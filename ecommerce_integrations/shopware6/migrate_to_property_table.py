"""
Migration Script: Migrate jattr_* and shopware_* fields to shopware_properties table.

This script migrates existing Item custom fields to the new flexible Key-Value table.

Usage:
    # Preview only (no changes)
    bench execute ecommerce_integrations.shopware6.migrate_to_property_table.migrate_item_properties --kwargs '{"dry_run": true}'

    # Actually migrate
    bench execute ecommerce_integrations.shopware6.migrate_to_property_table.migrate_item_properties

    # Check migration status
    bench execute ecommerce_integrations.shopware6.migrate_to_property_table.check_migration_status
"""

import frappe
from frappe.utils import cstr

# Prefixes for field detection
JATTR_PREFIX = "jattr_"

# Shopware custom fields (HTML content for product detail page)
SHOPWARE_CUSTOM_FIELDS = [
    "shopware_zubehoer",
    "shopware_sicherheitsblaetter",
    "shopware_produktblaetter",
]


def sanitize_field_to_label(fieldname: str) -> str:
    """
    Convert a fieldname like 'jattr_farbe_gestell' to a readable label.
    """
    if fieldname.startswith(JATTR_PREFIX):
        fieldname = fieldname[len(JATTR_PREFIX):]

    # Replace underscores with spaces and title case
    label = fieldname.replace('_', ' ').title()
    return label


def get_all_jattr_fields():
    """Get all jattr_* custom fields from database."""
    return frappe.get_all(
        "Custom Field",
        filters={
            "dt": "Item",
            "fieldname": ["like", f"{JATTR_PREFIX}%"]
        },
        fields=["fieldname", "label"]
    )


def get_shopware_custom_field_labels():
    """Get labels for shopware_* custom fields."""
    labels = {}
    for fieldname in SHOPWARE_CUSTOM_FIELDS:
        field = frappe.db.get_value(
            "Custom Field",
            {"dt": "Item", "fieldname": fieldname},
            ["label"],
            as_dict=True
        )
        if field:
            labels[fieldname] = field.label or fieldname.replace("shopware_", "").replace("_", " ").title()
        else:
            labels[fieldname] = fieldname.replace("shopware_", "").replace("_", " ").title()
    return labels


def migrate_item_properties(dry_run=True, batch_size=100, limit=None):
    """
    Migrate jattr_* and shopware_* fields to the new shopware_properties table.

    Args:
        dry_run: If True, only report what would be done (no changes)
        batch_size: Number of items to process at a time
        limit: Maximum number of items to process (for testing)

    Returns:
        Dict with migration statistics
    """
    stats = {
        "items_processed": 0,
        "items_with_properties": 0,
        "properties_migrated": 0,
        "custom_fields_migrated": 0,
        "skipped_already_migrated": 0,
        "errors": [],
        "dry_run": dry_run
    }

    # Get all jattr_* fields
    jattr_fields = get_all_jattr_fields()
    jattr_fieldnames = [f["fieldname"] for f in jattr_fields]
    jattr_labels = {f["fieldname"]: f.get("label") or sanitize_field_to_label(f["fieldname"]) for f in jattr_fields}

    # Get shopware_* field labels
    shopware_labels = get_shopware_custom_field_labels()

    print(f"\n{'='*60}")
    print(f"Migration: Item Custom Fields -> shopware_properties Table")
    print(f"{'='*60}")
    print(f"Mode: {'DRY RUN (no changes)' if dry_run else 'LIVE MIGRATION'}")
    print(f"Found {len(jattr_fields)} jattr_* fields")
    print(f"Found {len(SHOPWARE_CUSTOM_FIELDS)} shopware_* fields")
    print(f"{'='*60}\n")

    # Build dynamic field list for SQL
    all_fields = ["name"] + jattr_fieldnames + [f for f in SHOPWARE_CUSTOM_FIELDS if frappe.db.has_column("Item", f)]

    # Get items in batches
    offset = 0
    while True:
        items = frappe.get_all(
            "Item",
            fields=all_fields,
            limit_page_length=batch_size,
            limit_start=offset
        )

        if not items:
            break

        for item in items:
            if limit and stats["items_processed"] >= limit:
                break

            stats["items_processed"] += 1

            try:
                migrate_single_item(
                    item,
                    jattr_fieldnames,
                    jattr_labels,
                    shopware_labels,
                    stats,
                    dry_run
                )
            except Exception as e:
                stats["errors"].append(f"{item.name}: {str(e)}")
                frappe.log_error(f"Migration error for {item.name}: {e}")

        if limit and stats["items_processed"] >= limit:
            break

        offset += batch_size
        if not dry_run:
            frappe.db.commit()

    # Final commit
    if not dry_run:
        frappe.db.commit()

    # Print summary
    print(f"\n{'='*60}")
    print("MIGRATION SUMMARY")
    print(f"{'='*60}")
    print(f"Items processed:        {stats['items_processed']}")
    print(f"Items with properties:  {stats['items_with_properties']}")
    print(f"Properties migrated:    {stats['properties_migrated']}")
    print(f"Custom fields migrated: {stats['custom_fields_migrated']}")
    print(f"Skipped (already done): {stats['skipped_already_migrated']}")
    print(f"Errors:                 {len(stats['errors'])}")

    if stats["errors"]:
        print(f"\nErrors (first 10):")
        for err in stats["errors"][:10]:
            print(f"  - {err}")

    if dry_run:
        print(f"\n>>> This was a DRY RUN. No changes were made.")
        print(f">>> Run with dry_run=False to apply changes.")

    print(f"{'='*60}\n")

    return stats


def migrate_single_item(item, jattr_fieldnames, jattr_labels, shopware_labels, stats, dry_run):
    """Migrate a single item's properties to the new table."""
    item_code = item.name

    # Check if item already has migrated properties
    existing_count = frappe.db.count(
        "Item Shopware Property",
        {"parent": item_code, "parenttype": "Item"}
    )

    if existing_count > 0:
        stats["skipped_already_migrated"] += 1
        return

    properties_to_add = []

    # Process jattr_* fields (-> Property type)
    for fieldname in jattr_fieldnames:
        value = item.get(fieldname)
        if value and cstr(value).strip():
            label = jattr_labels.get(fieldname, sanitize_field_to_label(fieldname))
            properties_to_add.append({
                "property_name": label,
                "property_value": cstr(value).strip(),
                "property_type": "Property",
                "filterable": 1
            })

    # Process shopware_* fields (-> Custom Field type)
    for fieldname in SHOPWARE_CUSTOM_FIELDS:
        value = item.get(fieldname)
        if value and cstr(value).strip():
            label = shopware_labels.get(fieldname, fieldname.replace("shopware_", "").replace("_", " ").title())
            properties_to_add.append({
                "property_name": label,
                "property_value": cstr(value).strip(),
                "property_type": "Custom Field",
                "shopware_field_type": "html",  # These are HTML content fields
                "filterable": 0
            })

    if not properties_to_add:
        return

    stats["items_with_properties"] += 1

    for prop in properties_to_add:
        if prop["property_type"] == "Property":
            stats["properties_migrated"] += 1
        else:
            stats["custom_fields_migrated"] += 1

        if not dry_run:
            # Insert into child table
            frappe.get_doc({
                "doctype": "Item Shopware Property",
                "parent": item_code,
                "parenttype": "Item",
                "parentfield": "shopware_properties",
                "property_name": prop["property_name"],
                "property_value": prop["property_value"],
                "property_type": prop["property_type"],
                "shopware_field_type": prop.get("shopware_field_type", "text"),
                "filterable": prop.get("filterable", 1)
            }).insert(ignore_permissions=True)


def create_shopware_properties_field():
    """
    Create the shopware_properties custom field on Item using Frappe's API.
    This ensures proper meta caching and field recognition.
    """
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    custom_fields = {
        "Item": [
            {
                "fieldname": "shopware_properties_section",
                "label": "Shopware Properties",
                "fieldtype": "Section Break",
                "insert_after": "shopware_custom_fields_cb",
                "collapsible": 0,
                "description": "Flexible key-value table for Shopware properties and custom fields",
            },
            {
                "fieldname": "shopware_properties",
                "label": "Properties",
                "fieldtype": "Table",
                "options": "Item Shopware Property",
                "insert_after": "shopware_properties_section",
                "description": "Add properties here. Type 'Property' = filterable in shop, 'Custom Field' = product detail page only",
            },
        ]
    }

    create_custom_fields(custom_fields, update=True)
    frappe.db.commit()
    print("Created shopware_properties custom field on Item")

    # Clear cache to ensure meta is reloaded
    frappe.clear_cache(doctype="Item")

    return {"success": True}


def check_migration_status():
    """
    Check the current status of the migration.

    Returns summary of migrated vs unmigrated items.
    """
    # Count items with old fields
    jattr_fields = get_all_jattr_fields()

    # Count items with new table entries
    items_with_new_table = frappe.db.sql("""
        SELECT COUNT(DISTINCT parent) as count
        FROM `tabItem Shopware Property`
        WHERE parenttype = 'Item'
    """, as_dict=True)[0].count

    # Count total items with any jattr_* or shopware_* values
    all_fields = [f["fieldname"] for f in jattr_fields] + SHOPWARE_CUSTOM_FIELDS
    existing_fields = [f for f in all_fields if frappe.db.has_column("Item", f)]

    if existing_fields:
        conditions = " OR ".join([f"`{f}` IS NOT NULL AND `{f}` != ''" for f in existing_fields])
        items_with_old_fields = frappe.db.sql(f"""
            SELECT COUNT(*) as count
            FROM `tabItem`
            WHERE {conditions}
        """, as_dict=True)[0].count
    else:
        items_with_old_fields = 0

    print(f"\n{'='*60}")
    print("MIGRATION STATUS")
    print(f"{'='*60}")
    print(f"jattr_* custom fields found:        {len(jattr_fields)}")
    print(f"shopware_* custom fields found:     {len(SHOPWARE_CUSTOM_FIELDS)}")
    print(f"Items with old field values:        {items_with_old_fields}")
    print(f"Items with new table entries:       {items_with_new_table}")
    print(f"{'='*60}\n")

    return {
        "jattr_fields_count": len(jattr_fields),
        "shopware_fields_count": len(SHOPWARE_CUSTOM_FIELDS),
        "items_with_old_fields": items_with_old_fields,
        "items_with_new_table": items_with_new_table
    }


def delete_old_custom_fields(confirm=False):
    """
    Delete the old jattr_* and shopware_* custom fields from Item.

    This should be run AFTER migration to the new shopware_properties table is verified.

    Args:
        confirm: Must be True to actually delete fields

    Returns:
        Dict with deletion statistics
    """
    # Fields to keep
    KEEP_FIELDS = [
        "shopware_properties",
        "shopware_properties_section",
        "shopware_selling_rate",
    ]

    # Find all jattr_* fields
    jattr_fields = frappe.get_all(
        "Custom Field",
        filters={
            "dt": "Item",
            "fieldname": ["like", "jattr_%"]
        },
        fields=["name", "fieldname"]
    )

    # Find shopware_* fields to delete (only from Item doctype)
    shopware_fields = frappe.get_all(
        "Custom Field",
        filters={
            "dt": "Item",
            "fieldname": ["like", "shopware_%"]
        },
        fields=["name", "fieldname"]
    )

    # Filter out fields we need to keep
    shopware_fields = [f for f in shopware_fields if f.fieldname not in KEEP_FIELDS]

    all_fields_to_delete = jattr_fields + shopware_fields

    print(f"\n{'='*60}")
    print("DELETE OLD CUSTOM FIELDS")
    print(f"{'='*60}")
    print(f"jattr_* fields to delete: {len(jattr_fields)}")
    print(f"shopware_* fields to delete: {len(shopware_fields)}")
    print(f"Total fields to delete: {len(all_fields_to_delete)}")

    if not confirm:
        print(f"\nDRY RUN - No changes made.")
        print(f"Run with confirm=True to delete fields.")
        print(f"{'='*60}")
        return {
            "dry_run": True,
            "jattr_count": len(jattr_fields),
            "shopware_count": len(shopware_fields),
            "total": len(all_fields_to_delete)
        }

    # Delete the fields
    deleted = 0
    errors = []

    for field in all_fields_to_delete:
        try:
            frappe.delete_doc("Custom Field", field.name, force=True)
            deleted += 1
            if deleted % 10 == 0:
                print(f"  Deleted {deleted}/{len(all_fields_to_delete)} fields...")
                frappe.db.commit()
        except Exception as e:
            errors.append(f"{field.name}: {e}")

    frappe.db.commit()

    # Clear cache
    frappe.clear_cache(doctype="Item")

    print(f"\n{'='*60}")
    print(f"DELETION COMPLETE")
    print(f"Fields deleted: {deleted}")
    print(f"Errors: {len(errors)}")
    if errors:
        for err in errors[:5]:
            print(f"  - {err}")
    print(f"{'='*60}")

    return {
        "deleted": deleted,
        "errors": errors
    }


def rollback_migration(confirm=False):
    """
    Rollback the migration by deleting all entries in the new table.

    WARNING: This will delete all data in the shopware_properties table!

    Args:
        confirm: Must be True to actually delete data
    """
    if not confirm:
        print("\nWARNING: This will delete all entries in the shopware_properties table!")
        print("Run with confirm=True to proceed.")
        return {"deleted": 0}

    count = frappe.db.count("Item Shopware Property")

    frappe.db.sql("DELETE FROM `tabItem Shopware Property`")
    frappe.db.commit()

    print(f"\nDeleted {count} entries from Item Shopware Property table.")

    return {"deleted": count}


def list_remaining_shopware_fields():
    """List all remaining shopware_* and jattr_* fields on Item."""
    shopware_fields = frappe.get_all(
        "Custom Field",
        filters={"dt": "Item", "fieldname": ["like", "shopware%"]},
        fields=["fieldname", "label"]
    )
    jattr_fields = frappe.get_all(
        "Custom Field",
        filters={"dt": "Item", "fieldname": ["like", "jattr%"]},
        fields=["fieldname", "label"]
    )

    print("\n" + "="*60)
    print("REMAINING SHOPWARE FIELDS ON ITEM")
    print("="*60)

    print(f"\nshopware_* fields ({len(shopware_fields)}):")
    for f in shopware_fields:
        print(f"  - {f.fieldname}: {f.label}")

    print(f"\njattr_* fields ({len(jattr_fields)}):")
    for f in jattr_fields:
        print(f"  - {f.fieldname}: {f.label}")

    print("="*60)

    return {
        "shopware_fields": [f.fieldname for f in shopware_fields],
        "jattr_fields": [f.fieldname for f in jattr_fields]
    }
