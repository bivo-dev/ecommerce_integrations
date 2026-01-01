"""
Import missing EANs into ERPNext from Fetra, LISTA and Schulte data sources.

Usage:
    bench --site erp.kreckler.shop execute ecommerce_integrations.utils.import_eans.check_missing
    bench --site erp.kreckler.shop execute ecommerce_integrations.utils.import_eans.import_missing
    bench --site erp.kreckler.shop execute ecommerce_integrations.utils.import_eans.import_missing --kwargs '{"limit": 100}'
"""
import csv
import os
import re
from typing import Dict, Optional, Set

import frappe

# Try to import openpyxl
try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False
    print("Warning: openpyxl not installed. XLSX files cannot be read.")

# Try to import xlrd for .xls files
try:
    import xlrd
    HAS_XLRD = True
except ImportError:
    HAS_XLRD = False
    print("Warning: xlrd not installed. XLS files cannot be read.")


# File paths
FETRA_FILE = '/home/frappe/frappe-bench/sites/fetra-Artikeldaten_2025.xlsx'
LISTA_FILE = '/home/frappe/frappe-bench/sites/extracted_images/E-Katalog_01.01.2025_DE.xlsx'
SCHULTE_FILE = '/home/frappe/frappe-bench/sites/schulte_struck_de_2025-01-16_16-00-02_utf8.csv'
DJANGO_FILE = '/home/frappe/frappe-bench/sites/stocklist_2025-12-30.xls'

# Alternative paths
ALT_FETRA = '/srv/erpnextfrappe/produktdaten/Artikelstammdaten/fetra-Artikeldaten_2025.xlsx'
ALT_LISTA = '/srv/erpnextfrappe/produktdaten/Artikelstammdaten/extracted_images/E-Katalog_01.01.2025_DE.xlsx'
ALT_SCHULTE = '/srv/erpnextfrappe/produktdaten/Artikelstammdaten/schulte_struck_de_2025-01-16_16-00-02_utf8.csv'
ALT_DJANGO = '/srv/erpnextfrappe/produktdaten/Artikelstammdaten/DjangoDaten/stocklist_2025-12-30 (1).xls'


def get_file_path(primary: str, alt: str) -> Optional[str]:
    """Get the correct file path."""
    if os.path.exists(primary):
        return primary
    if os.path.exists(alt):
        return alt
    return None


def clean_ean(ean_value) -> Optional[str]:
    """
    Clean and validate EAN/GTIN value.
    """
    if not ean_value:
        return None

    ean = str(ean_value).strip()

    # Remove non-numeric
    ean = re.sub(r'[^0-9]', '', ean)

    # Validate length (EAN-8 to GTIN-14)
    if len(ean) < 8 or len(ean) > 14:
        return None

    # Skip placeholders
    if ean == '0' * len(ean) or ean.startswith('00000'):
        return None

    # Skip EANs ending with many zeros (likely placeholders)
    if ean.endswith('00000'):
        return None

    return ean


def get_barcode_type(ean: str) -> str:
    """Determine barcode type from length."""
    length = len(ean) if ean else 0
    # ERPNext only accepts: "", "EAN", "UPC-A", "CODE-39", "EAN-12"
    types = {12: "UPC-A"}
    return types.get(length, "EAN")


def load_fetra_eans() -> Dict[str, str]:
    """Load EANs from Fetra XLSX."""
    if not HAS_OPENPYXL:
        print("Fetra: openpyxl not available")
        return {}

    file_path = get_file_path(FETRA_FILE, ALT_FETRA)
    if not file_path:
        print(f"Fetra file not found")
        return {}

    eans = {}
    try:
        wb = openpyxl.load_workbook(file_path, read_only=True)
        ws = wb.active

        for row in ws.iter_rows(min_row=2, values_only=True):
            art_nr = row[0]   # Nr.
            gtin = row[10]    # GTIN

            if not art_nr:
                continue

            art_nr = str(art_nr).strip()
            ean = clean_ean(gtin)

            if ean:
                eans[art_nr] = ean

        wb.close()
    except Exception as e:
        print(f"Fetra: Error reading file: {e}")

    print(f"Fetra: Loaded {len(eans)} EANs")
    return eans


def load_lista_eans() -> Dict[str, str]:
    """Load EANs from LISTA E-Katalog XLSX."""
    if not HAS_OPENPYXL:
        print("LISTA: openpyxl not available")
        return {}

    file_path = get_file_path(LISTA_FILE, ALT_LISTA)
    if not file_path:
        print(f"LISTA file not found")
        return {}

    eans = {}
    try:
        wb = openpyxl.load_workbook(file_path, read_only=True)
        ws = wb.active

        for row in ws.iter_rows(min_row=2, values_only=True):
            art_nr = row[1]   # SUPPLIER_AID
            ean_val = row[3]  # EAN

            if not art_nr:
                continue

            art_nr = str(art_nr).strip()
            ean = clean_ean(ean_val)

            if ean:
                eans[art_nr] = ean

        wb.close()
    except Exception as e:
        print(f"LISTA: Error reading file: {e}")

    print(f"LISTA: Loaded {len(eans)} EANs")
    return eans


def load_schulte_eans() -> Dict[str, str]:
    """Load EANs from Schulte CSV."""
    file_path = get_file_path(SCHULTE_FILE, ALT_SCHULTE)
    if not file_path:
        print("Schulte file not found")
        return {}

    eans = {}
    try:
        with open(file_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f, delimiter=';')
            for row in reader:
                art_nr = row.get('SUPPLIER_AID', '').strip()
                ean_val = row.get('EAN', '')

                if not art_nr:
                    continue

                ean = clean_ean(ean_val)
                if ean:
                    eans[art_nr] = ean
    except Exception as e:
        print(f"Schulte: Error reading file: {e}")

    print(f"Schulte: Loaded {len(eans)} EANs")
    return eans


def load_django_eans() -> Dict[str, str]:
    """Load EANs from Django stocklist XLS."""
    if not HAS_XLRD:
        print("Django: xlrd not available")
        return {}

    file_path = get_file_path(DJANGO_FILE, ALT_DJANGO)
    if not file_path:
        print("Django stocklist file not found")
        return {}

    eans = {}
    try:
        wb = xlrd.open_workbook(file_path)
        ws = wb.sheet_by_index(0)

        for i in range(2, ws.nrows):  # Skip header rows
            row = ws.row_values(i)
            art_nr = str(row[4]).strip() if row[4] else ''  # article_number
            gtin_val = str(row[5]).strip() if row[5] else ''  # gtin

            if not art_nr:
                continue

            ean = clean_ean(gtin_val)
            if ean:
                eans[art_nr] = ean

    except Exception as e:
        print(f"Django: Error reading file: {e}")

    print(f"Django stocklist: Loaded {len(eans)} EANs")
    return eans


def load_all_eans() -> Dict[str, str]:
    """Load EANs from all sources (Fetra, LISTA, Schulte and Django)."""
    all_eans = {}

    fetra_eans = load_fetra_eans()
    lista_eans = load_lista_eans()
    schulte_eans = load_schulte_eans()
    django_eans = load_django_eans()

    all_eans.update(fetra_eans)
    all_eans.update(lista_eans)
    all_eans.update(schulte_eans)
    all_eans.update(django_eans)

    print(f"Total unique EANs from all sources: {len(all_eans)}")

    # Count unique EAN values
    unique_values = set(all_eans.values())
    print(f"Unique EAN values: {len(unique_values)}")

    return all_eans


def get_items_without_barcode() -> Set[str]:
    """Get all Item codes that don't have any barcode."""
    all_items = set(frappe.get_all('Item', filters={'disabled': 0}, pluck='name'))

    items_with_barcode = set(frappe.get_all(
        'Item Barcode',
        filters={'parenttype': 'Item'},
        pluck='parent',
        distinct=True
    ))

    return all_items - items_with_barcode


def check_missing():
    """
    Check what EANs would be imported (dry run).
    """
    print("\n" + "=" * 60)
    print("EAN Import - Dry Run Check (Fetra + LISTA)")
    print("=" * 60 + "\n")

    # Step 1: Find items without barcode
    items_without = get_items_without_barcode()
    print(f"Items in ERPNext without barcode: {len(items_without)}")

    # Show sample ERPNext items
    print("\nSample ERPNext items without barcode (first 15):")
    for item in list(items_without)[:15]:
        print(f"  {item}")

    # Step 2: Load EANs from sources
    all_eans = load_all_eans()

    # Show sample source items
    print("\nSample source items with EAN (first 15):")
    for item_code, ean in list(all_eans.items())[:15]:
        print(f"  {item_code}: {ean}")

    # Step 3: Find matches
    can_import = {k: v for k, v in all_eans.items() if k in items_without}
    print(f"\nItems that can receive EAN: {len(can_import)}")

    # Show sample matches
    if can_import:
        print("\nSample matches (first 20):")
        for item_code, ean in list(can_import.items())[:20]:
            print(f"  {item_code}: {ean} ({get_barcode_type(ean)})")

    # Items without EAN available
    no_ean_available = items_without - set(can_import.keys())
    print(f"\nItems without barcode and no EAN in source files: {len(no_ean_available)}")

    return {
        'items_without_barcode': len(items_without),
        'can_import': len(can_import),
        'no_ean_available': len(no_ean_available)
    }


def import_missing(limit: int = 0, batch_size: int = 500):
    """
    Import missing EANs into ERPNext.

    Args:
        limit: Max items to import (0 = all)
        batch_size: Commit every N items
    """
    print("\n" + "=" * 60)
    print("EAN Import - Importing Missing EANs (Fetra + LISTA)")
    print("=" * 60 + "\n")

    # Step 1: Find items without barcode
    items_without = get_items_without_barcode()
    print(f"Items in ERPNext without barcode: {len(items_without)}")

    # Step 2: Load EANs from sources
    all_eans = load_all_eans()

    # Step 3: Find matches
    to_import = {k: v for k, v in all_eans.items() if k in items_without}

    if limit > 0:
        to_import = dict(list(to_import.items())[:limit])

    print(f"\nWill import EANs for: {len(to_import)} items")

    if not to_import:
        print("Nothing to import.")
        return {'imported': 0, 'errors': 0}

    # Step 4: Import
    stats = {
        'imported': 0,
        'errors': 0
    }

    for item_code, ean in to_import.items():
        try:
            item = frappe.get_doc('Item', item_code)
            item.append('barcodes', {
                'barcode': ean,
                'barcode_type': get_barcode_type(ean)
            })
            item.flags.ignore_validate = True
            item.flags.ignore_permissions = True
            item.save()

            stats['imported'] += 1

            if stats['imported'] % batch_size == 0:
                frappe.db.commit()
                print(f"  Progress: {stats['imported']}/{len(to_import)}...")

        except Exception as e:
            stats['errors'] += 1
            if stats['errors'] <= 10:
                print(f"  Error {item_code}: {str(e)[:100]}")

    frappe.db.commit()

    print(f"\nImport complete!")
    print(f"  Imported: {stats['imported']}")
    print(f"  Errors: {stats['errors']}")

    return stats
