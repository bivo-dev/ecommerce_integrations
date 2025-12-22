"""
Migration script for Shopware Field Mappings

Migrates hardcoded field mappings from constants.py to the configurable
Shopware Field Mapping table in Shopware Settings.

Run this script once after upgrading to populate default mappings.

Usage:
    bench execute ecommerce_integrations.shopware6.migrate_field_mappings.migrate_legacy_mappings
"""

import frappe
from frappe import _

from ecommerce_integrations.shopware6.constants import (
    SETTING_DOCTYPE,
    PRODUCT_CUSTOM_FIELDS_MAP,
    ITEM_ZUBEHOER_FIELD,
    ITEM_SICHERHEITSBLAETTER_FIELD,
    ITEM_PRODUKTBLAETTER_FIELD,
    SHOPWARE_CUSTOM_FIELD_ZUBEHOER,
    SHOPWARE_CUSTOM_FIELD_SICHERHEITSBLAETTER,
    SHOPWARE_CUSTOM_FIELD_PRODUKTBLAETTER,
)


# Default mappings to migrate from hardcoded constants
DEFAULT_FIELD_MAPPINGS = [
    {
        "erpnext_field": ITEM_ZUBEHOER_FIELD,
        "shopware_field": SHOPWARE_CUSTOM_FIELD_ZUBEHOER,
        "mapping_type": "Custom Field",
        "shopware_field_type": "html",
        "label_de": "Zubehoer",
        "label_en": "Accessories",
        "filterable": 0,
        "enabled": 1
    },
    {
        "erpnext_field": ITEM_SICHERHEITSBLAETTER_FIELD,
        "shopware_field": SHOPWARE_CUSTOM_FIELD_SICHERHEITSBLAETTER,
        "mapping_type": "Custom Field",
        "shopware_field_type": "html",
        "label_de": "Sicherheitsblaetter",
        "label_en": "Safety Data Sheets",
        "filterable": 0,
        "enabled": 1
    },
    {
        "erpnext_field": ITEM_PRODUKTBLAETTER_FIELD,
        "shopware_field": SHOPWARE_CUSTOM_FIELD_PRODUKTBLAETTER,
        "mapping_type": "Custom Field",
        "shopware_field_type": "html",
        "label_de": "Produktblaetter",
        "label_en": "Product Data Sheets",
        "filterable": 0,
        "enabled": 1
    }
]


def migrate_legacy_mappings():
    """
    Migrate hardcoded field mappings to configurable table.

    This function:
    1. Checks if Shopware Settings exist
    2. Checks if mappings already exist (to avoid duplicates)
    3. Adds default mappings from constants.py
    4. Sets auto_detect_jattr to True

    Returns:
        dict: Migration results
    """
    if not frappe.db.exists("DocType", SETTING_DOCTYPE):
        return {"success": False, "message": "Shopware Setting DocType does not exist"}

    try:
        setting = frappe.get_doc(SETTING_DOCTYPE)
    except frappe.DoesNotExistError:
        return {"success": False, "message": "Shopware Settings not configured yet"}

    # Check existing mappings
    existing_fields = set()
    for row in setting.get('product_field_mappings', []):
        existing_fields.add(row.erpnext_field)

    added = 0
    skipped = 0

    for mapping in DEFAULT_FIELD_MAPPINGS:
        if mapping['erpnext_field'] in existing_fields:
            skipped += 1
            continue

        setting.append('product_field_mappings', mapping)
        added += 1

    # Enable auto-detect jattr if not already set
    if not hasattr(setting, 'auto_detect_jattr') or setting.auto_detect_jattr is None:
        setting.auto_detect_jattr = 1

    if added > 0:
        setting.save(ignore_permissions=True)
        frappe.db.commit()

    return {
        "success": True,
        "added": added,
        "skipped": skipped,
        "message": f"Added {added} mappings, skipped {skipped} existing"
    }


def create_jattr_fields_from_attributes(attribute_names: list):
    """
    Create jattr_* custom fields for imported JTL/external attributes.

    Use this when importing products from JTL or other systems
    that have custom attributes you want to sync to Shopware.

    Args:
        attribute_names: List of attribute names (e.g., ["Farbe", "Material", "Gewicht"])

    Returns:
        dict: Creation results
    """
    from frappe.custom.doctype.custom_field.custom_field import create_custom_field

    created = 0
    skipped = 0

    for attr_name in attribute_names:
        # Sanitize fieldname: lowercase, replace spaces/special chars with underscore
        safe_name = attr_name.lower()
        safe_name = ''.join(c if c.isalnum() else '_' for c in safe_name)
        safe_name = '_'.join(filter(None, safe_name.split('_')))  # Remove multiple underscores

        fieldname = f"jattr_{safe_name}"

        if frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": fieldname}):
            skipped += 1
            continue

        create_custom_field("Item", {
            "fieldname": fieldname,
            "label": attr_name,
            "fieldtype": "Data",
            "insert_after": "description"
        })
        created += 1

    frappe.db.commit()

    return {
        "success": True,
        "created": created,
        "skipped": skipped,
        "message": f"Created {created} jattr_* fields, skipped {skipped} existing"
    }


def get_migration_status():
    """
    Check current migration status.

    Returns:
        dict: Status information
    """
    try:
        setting = frappe.get_doc(SETTING_DOCTYPE)
    except frappe.DoesNotExistError:
        return {"configured": False, "message": "Shopware Settings not configured"}

    mappings = setting.get('product_field_mappings', [])
    auto_detect = getattr(setting, 'auto_detect_jattr', True)

    # Check for jattr_* custom fields
    jattr_count = frappe.db.count("Custom Field", {
        "dt": "Item",
        "fieldname": ["like", "jattr_%"]
    })

    return {
        "configured": True,
        "explicit_mappings": len(mappings),
        "auto_detect_jattr": auto_detect,
        "jattr_fields_count": jattr_count,
        "legacy_mappings_count": len(PRODUCT_CUSTOM_FIELDS_MAP)
    }


@frappe.whitelist()
def run_migration():
    """
    Whitelist function to run migration from UI.
    """
    frappe.only_for("System Manager")
    return migrate_legacy_mappings()


@frappe.whitelist()
def run_full_migration():
    """
    Run complete migration: settings + sync existing products.

    This performs:
    1. Migrate field mappings configuration
    2. Re-sync all existing products to update custom fields

    Returns:
        dict: Full migration results
    """
    frappe.only_for("System Manager")

    results = {
        "settings_migration": None,
        "product_sync": None
    }

    # Step 1: Migrate settings
    results["settings_migration"] = migrate_legacy_mappings()

    # Step 2: Trigger reconciliation for existing products
    from ecommerce_integrations.shopware6.product_export import (
        enqueue_full_reconciliation,
        invalidate_field_mappings_cache
    )

    # Clear cache to ensure new mappings are used
    invalidate_field_mappings_cache()

    # Enqueue full reconciliation with sync
    results["product_sync"] = enqueue_full_reconciliation(
        limit=10000,  # High limit to process all
        dry_run=False,
        sync_images=False,  # Don't re-sync images
        include_unlinked=False
    )

    return results


@frappe.whitelist()
def check_image_duplicates():
    """
    Check for duplicate images in ERPNext items.

    Returns list of items with potentially duplicate images.
    """
    frappe.only_for("System Manager")

    # Find items with the same image path
    duplicates = frappe.db.sql("""
        SELECT
            image,
            COUNT(*) as count,
            GROUP_CONCAT(name) as items
        FROM `tabItem`
        WHERE image IS NOT NULL AND image != ''
        GROUP BY image
        HAVING COUNT(*) > 1
        ORDER BY count DESC
        LIMIT 100
    """, as_dict=True)

    # Also check File doctype for duplicate files
    file_duplicates = frappe.db.sql("""
        SELECT
            file_url,
            COUNT(*) as count,
            GROUP_CONCAT(name) as file_names
        FROM `tabFile`
        WHERE attached_to_doctype = 'Item'
          AND file_url IS NOT NULL
        GROUP BY file_url
        HAVING COUNT(*) > 1
        ORDER BY count DESC
        LIMIT 100
    """, as_dict=True)

    return {
        "item_image_duplicates": duplicates,
        "file_duplicates": file_duplicates,
        "total_image_duplicates": len(duplicates),
        "total_file_duplicates": len(file_duplicates)
    }


@frappe.whitelist()
def analyze_shopware_image_sync_status():
    """
    Analyze image sync status between ERPNext and Shopware.

    Returns statistics about synced images and potential issues.
    """
    frappe.only_for("System Manager")

    from ecommerce_integrations.shopware6.product_export import (
        REDIS_IMAGE_HASH_PREFIX,
        get_shopware_document_id
    )

    # Get all synced items
    ecom_items = frappe.get_all(
        "Ecommerce Item",
        filters={"integration": "shopware6"},
        fields=["erpnext_item_code", "integration_item_code"]
    )

    cache = frappe.cache()
    stats = {
        "total_synced_items": len(ecom_items),
        "items_with_images": 0,
        "items_with_cached_hash": 0,
        "items_without_hash": [],
        "sample_items": []
    }

    for ecom in ecom_items[:100]:  # Check first 100
        item = frappe.db.get_value("Item", ecom.erpnext_item_code, ["image", "name"], as_dict=True)
        if not item:
            continue

        if item.image:
            stats["items_with_images"] += 1

            # Check if image hash is cached
            cache_key = f"{REDIS_IMAGE_HASH_PREFIX}{ecom.erpnext_item_code}:0"
            cached_hash = cache.get_value(cache_key)

            if cached_hash:
                stats["items_with_cached_hash"] += 1
            else:
                stats["items_without_hash"].append(ecom.erpnext_item_code)

            if len(stats["sample_items"]) < 10:
                stats["sample_items"].append({
                    "item_code": ecom.erpnext_item_code,
                    "shopware_id": ecom.integration_item_code,
                    "image": item.image,
                    "has_cached_hash": bool(cached_hash)
                })

    return stats


def import_products_from_csv(file_path: str, with_images: bool = False):
    """
    Import products from CSV file.

    CSV should have columns matching Item fields:
    - item_code (required)
    - item_name
    - description
    - item_group
    - image (URL or file path for images)
    - jattr_* columns for custom attributes

    Args:
        file_path: Path to CSV file
        with_images: If True, download and attach images

    Returns:
        dict: Import results
    """
    import csv
    import os
    import requests
    from frappe.utils.file_manager import save_file

    if not os.path.exists(file_path):
        return {"success": False, "message": f"File not found: {file_path}"}

    created = 0
    updated = 0
    errors = []
    images_imported = 0

    with open(file_path, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)

        for row_num, row in enumerate(reader, start=2):
            try:
                item_code = row.get('item_code', '').strip()
                if not item_code:
                    errors.append(f"Row {row_num}: Missing item_code")
                    continue

                # Check if item exists
                if frappe.db.exists("Item", item_code):
                    item = frappe.get_doc("Item", item_code)
                    is_new = False
                else:
                    item = frappe.new_doc("Item")
                    item.item_code = item_code
                    is_new = True

                # Map standard fields
                if row.get('item_name'):
                    item.item_name = row['item_name']
                if row.get('description'):
                    item.description = row['description']
                if row.get('item_group'):
                    if frappe.db.exists("Item Group", row['item_group']):
                        item.item_group = row['item_group']

                # Map jattr_* fields
                for col, value in row.items():
                    if col.startswith('jattr_') and value:
                        if hasattr(item, col):
                            setattr(item, col, value.strip())

                # Handle image
                if with_images and row.get('image'):
                    image_url = row['image'].strip()
                    if image_url.startswith('http'):
                        try:
                            # Download image
                            response = requests.get(image_url, timeout=30)
                            if response.status_code == 200:
                                filename = os.path.basename(image_url.split('?')[0])
                                if not filename:
                                    filename = f"{item_code}_image.jpg"

                                file_doc = save_file(
                                    filename,
                                    response.content,
                                    "Item",
                                    item_code,
                                    is_private=0
                                )
                                item.image = file_doc.file_url
                                images_imported += 1
                        except Exception as img_error:
                            errors.append(f"Row {row_num}: Image download failed - {img_error}")
                    elif os.path.exists(image_url):
                        # Local file path
                        item.image = image_url

                if is_new:
                    item.insert(ignore_permissions=True)
                    created += 1
                else:
                    item.save(ignore_permissions=True)
                    updated += 1

            except Exception as e:
                errors.append(f"Row {row_num}: {str(e)}")

    frappe.db.commit()

    return {
        "success": True,
        "created": created,
        "updated": updated,
        "images_imported": images_imported,
        "errors": errors[:50],  # Limit error list
        "total_errors": len(errors)
    }
