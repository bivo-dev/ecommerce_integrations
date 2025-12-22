"""
Script to find items with duplicate/similar images in ERPNext.

Run with:
bench --site erp.kreckler.shop execute ecommerce_integrations.shopware6.find_duplicate_images.find_duplicates
"""

import frappe
from typing import List, Dict, Tuple
import os
import hashlib


def get_image_extensions() -> tuple:
    return ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp')


def get_file_path(file_url: str) -> str:
    """Convert file URL to absolute path."""
    if not file_url:
        return ""

    site_path = frappe.get_site_path()

    if file_url.startswith('/private/files/'):
        return os.path.join(site_path, file_url.lstrip('/'))
    elif file_url.startswith('/files/'):
        return os.path.join(site_path, 'public', file_url.lstrip('/'))
    else:
        return os.path.join(site_path, 'public', 'files', file_url.lstrip('/'))


def get_file_size(file_url: str) -> int:
    """Get file size in bytes."""
    file_path = get_file_path(file_url)
    if os.path.exists(file_path):
        return os.path.getsize(file_path)
    return 0


def find_similar_sized_files(files: List[str], tolerance: int = 500) -> List[Tuple[str, str]]:
    """
    Find files with similar sizes (within tolerance bytes).
    Returns pairs of potentially duplicate files.
    """
    duplicates = []
    sizes = [(f, get_file_size(f)) for f in files]

    for i, (file1, size1) in enumerate(sizes):
        for file2, size2 in sizes[i+1:]:
            if size1 > 0 and size2 > 0 and abs(size1 - size2) <= tolerance:
                duplicates.append((file1, file2, size1, size2))

    return duplicates


def find_duplicates(limit: int = 0, item_group: str = None) -> Dict:
    """
    Find items with potential duplicate images.

    Args:
        limit: Max items to check (0 = all)
        item_group: Filter by item group (optional)

    Returns:
        Dict with statistics and list of items with duplicates
    """
    filters = {}
    if item_group:
        filters['item_group'] = ['like', f'%{item_group}%']

    items = frappe.get_all(
        'Item',
        filters=filters,
        fields=['name', 'item_code', 'image'],
        limit=limit or 0
    )

    results = {
        'total_checked': len(items),
        'items_with_duplicates': 0,
        'duplicates': []
    }

    for item in items:
        # Get all image attachments
        attachments = frappe.get_all(
            'File',
            filters={
                'attached_to_doctype': 'Item',
                'attached_to_name': item.name,
                'is_folder': 0
            },
            fields=['file_url', 'file_name'],
            order_by='creation asc'
        )

        # Filter to only images
        image_files = []
        if item.image:
            image_files.append(item.image)

        for att in attachments:
            if att.file_url and att.file_url.lower().endswith(get_image_extensions()):
                if att.file_url not in image_files:
                    image_files.append(att.file_url)

        # Skip items with 0 or 1 image
        if len(image_files) <= 1:
            continue

        # Find similar sized files (potential visual duplicates)
        similar = find_similar_sized_files(image_files)

        if similar:
            results['items_with_duplicates'] += 1
            results['duplicates'].append({
                'item_code': item.item_code,
                'main_image': item.image,
                'total_images': len(image_files),
                'similar_pairs': [
                    {
                        'file1': s[0],
                        'file2': s[1],
                        'size1': s[2],
                        'size2': s[3],
                        'size_diff': abs(s[2] - s[3])
                    }
                    for s in similar
                ]
            })

    # Print summary
    print(f"\n{'='*60}")
    print(f"DUPLICATE IMAGE SCAN RESULTS")
    print(f"{'='*60}")
    print(f"Total items checked: {results['total_checked']}")
    print(f"Items with potential duplicates: {results['items_with_duplicates']}")
    print(f"{'='*60}\n")

    if results['duplicates']:
        print("Items with similar-sized images (potential duplicates):\n")
        for dup in results['duplicates'][:50]:  # Show max 50
            print(f"Item: {dup['item_code']}")
            print(f"  Main image: {dup['main_image']}")
            print(f"  Total images: {dup['total_images']}")
            for pair in dup['similar_pairs']:
                print(f"  Similar pair (diff: {pair['size_diff']} bytes):")
                print(f"    - {pair['file1']} ({pair['size1']} bytes)")
                print(f"    - {pair['file2']} ({pair['size2']} bytes)")
            print()

    return results


def cleanup_duplicate_attachments(item_code: str, keep_main: bool = True, dry_run: bool = True) -> Dict:
    """
    Remove duplicate image attachments from an item.

    Args:
        item_code: The item to clean up
        keep_main: Keep the main image, remove similar attachments
        dry_run: If True, only report what would be deleted

    Returns:
        Dict with cleanup results
    """
    item = frappe.get_doc('Item', item_code)

    attachments = frappe.get_all(
        'File',
        filters={
            'attached_to_doctype': 'Item',
            'attached_to_name': item_code,
            'is_folder': 0
        },
        fields=['name', 'file_url', 'file_name'],
        order_by='creation asc'
    )

    # Filter images
    image_attachments = [
        a for a in attachments
        if a.file_url and a.file_url.lower().endswith(get_image_extensions())
    ]

    main_image = item.image
    main_size = get_file_size(main_image) if main_image else 0

    to_remove = []

    for att in image_attachments:
        if att.file_url == main_image:
            continue  # Keep main image attachment

        att_size = get_file_size(att.file_url)

        # Check if similar size to main image
        if main_size > 0 and att_size > 0 and abs(main_size - att_size) <= 500:
            to_remove.append({
                'name': att.name,
                'file_url': att.file_url,
                'size': att_size,
                'reason': f'Similar size to main image ({abs(main_size - att_size)} bytes diff)'
            })

    result = {
        'item_code': item_code,
        'main_image': main_image,
        'main_size': main_size,
        'attachments_found': len(image_attachments),
        'to_remove': to_remove,
        'dry_run': dry_run
    }

    if not dry_run and to_remove:
        for removal in to_remove:
            frappe.delete_doc('File', removal['name'])
            print(f"Deleted: {removal['file_url']}")
        frappe.db.commit()

    print(f"\nCleanup for {item_code}:")
    print(f"  Main image: {main_image} ({main_size} bytes)")
    print(f"  Total image attachments: {len(image_attachments)}")
    print(f"  To remove: {len(to_remove)}")
    if to_remove:
        for r in to_remove:
            action = "DELETED" if not dry_run else "WOULD DELETE"
            print(f"    {action}: {r['file_url']} - {r['reason']}")

    return result


def bulk_cleanup(limit: int = 100, dry_run: bool = True) -> Dict:
    """
    Find and optionally clean up all items with duplicate images.

    Args:
        limit: Max items to process
        dry_run: If True, only report what would be deleted
    """
    duplicates = find_duplicates(limit=limit)

    cleaned = 0
    for dup in duplicates['duplicates']:
        result = cleanup_duplicate_attachments(
            dup['item_code'],
            keep_main=True,
            dry_run=dry_run
        )
        if result['to_remove']:
            cleaned += 1

    print(f"\n{'='*60}")
    print(f"BULK CLEANUP {'DRY RUN ' if dry_run else ''}COMPLETE")
    print(f"{'='*60}")
    print(f"Items cleaned: {cleaned}")

    return {'cleaned': cleaned, 'dry_run': dry_run}
