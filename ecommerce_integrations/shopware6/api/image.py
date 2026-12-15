"""Push Item images (cover + gallery) to Shopware (#31).

Design borrowed from the reference forks: Marcel's fork
(`reference/marcel/feat/multi-channel-integrations`,
`ecommerce_integrations/shopware6/export/image_handler.py`) already solves the
same problem the same way - main image first, additional images taken from
generic File attachments on the Item, filtered to image extensions, sorted by
filename for a stable order, deduplicated by content hash, delta-synced via a
hash comparison. This module follows that same shape but stays in this
project's own plain `requests` style (see product.py/stock.py): no separate
cache layer (the delta hash lives in a single Item custom field instead, like
#22's stock sync), and no S3/presigned-URL upload path (`dfp_external_storage`
is not installed on this project's ERPNext instance - confirmed via
`bench list-apps` against the live `erpnext-sync` site) - binary upload only.
"""

import hashlib
import mimetypes
import uuid

import requests

import frappe

from ecommerce_integrations.shopware6.api.auth import REQUEST_TIMEOUT, build_url, get_access_token
from ecommerce_integrations.shopware6.constants import (
	SHOPWARE_IMAGE_HASH_FIELD,
	SHOPWARE_PRODUCT_ID_FIELD,
	SHOPWARE_VARIANT_ID_FIELD,
)

PRODUCT_ENDPOINT = "/api/product"
MEDIA_ENDPOINT = "/api/media"
MEDIA_UPLOAD_ENDPOINT = "/api/_action/media/{media_id}/upload"
PRODUCT_MEDIA_SEARCH_ENDPOINT = "/api/search/product-media"

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif")


def get_item_images(item) -> list[dict]:
	"""Return this Item's images as a list of {"file_doc": File name|None,
	"external_url": str|None, "content_hash": str|None} (exactly one of "file_doc"/
	"external_url" is set), `item.image` first (becomes the Shopware cover), then
	any additional image File attachments on the Item, sorted by filename for a
	stable, predictable gallery order, deduplicated by content hash. Mirrors
	Marcel's `image_handler.py::get_item_images()`.

	`item.image` is usually a local upload (a `File` doc exists for its URL), but
	ERPNext's `image` field is a plain Data field - nothing stops it from holding a
	bare external URL instead (confirmed live: this project's own seeded test Items,
	SKU001-SKU010, do exactly that). Such an image has no local File doc to read
	content/content_hash from, so it's kept as "external_url" and fetched on demand
	by `_read_image_content()` at upload time.
	"""
	images: list[dict] = []
	seen_hashes: set[str] = set()

	if item.image:
		main = frappe.db.get_value("File", {"file_url": item.image}, ["name", "content_hash"], as_dict=True)
		if main:
			images.append({"file_doc": main.name, "external_url": None, "content_hash": main.content_hash})
			if main.content_hash:
				seen_hashes.add(main.content_hash)
		elif item.image.startswith(("http://", "https://")):
			images.append({"file_doc": None, "external_url": item.image, "content_hash": None})

	attachments = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "Item", "attached_to_name": item.name, "is_folder": 0},
		fields=["name", "file_url", "content_hash"],
		order_by="file_name asc",
	)
	for attachment in attachments:
		if not attachment.file_url or not attachment.file_url.lower().endswith(IMAGE_EXTENSIONS):
			continue
		if attachment.file_url == item.image:
			continue
		if attachment.content_hash and attachment.content_hash in seen_hashes:
			continue
		if attachment.content_hash:
			seen_hashes.add(attachment.content_hash)
		images.append(
			{"file_doc": attachment.name, "external_url": None, "content_hash": attachment.content_hash}
		)

	return images


def push_images(shopware_account: str) -> dict:
	"""Push `Item.image` (cover) plus any additional image File attachments (gallery)
	to Shopware, for every Item already pushed as a standalone product or a variant
	(#16/#19 - `has_variants=0` covers both). One item corresponds to one Shopware
	product; a changed image set triggers a full replace (existing product-media
	deleted, then all current images uploaded fresh) rather than an incremental
	diff, since Shopware doesn't expose a cheaper "reorder in place" primitive.

	Delta detection (#22's stock-sync approach, applied here): a combined hash of
	the item's image content hashes is stored in `SHOPWARE_IMAGE_HASH_FIELD`. An
	unchanged combined hash skips the item without any API call.

	Returns {"pushed": int, "skipped_not_pushed": int, "skipped_no_image": int,
	"skipped_unchanged": int, "failed": int}.
	"""
	access_token = get_access_token(shopware_account)
	account = frappe.get_doc("Shopware Account", shopware_account)
	headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}

	items = frappe.get_all(
		"Item",
		filters={"has_variants": 0},
		fields=[
			"name",
			"item_code",
			"image",
			SHOPWARE_PRODUCT_ID_FIELD,
			SHOPWARE_VARIANT_ID_FIELD,
			SHOPWARE_IMAGE_HASH_FIELD,
		],
	)

	counts = {
		"pushed": 0,
		"skipped_not_pushed": 0,
		"skipped_no_image": 0,
		"skipped_unchanged": 0,
		"failed": 0,
	}

	for item in items:
		# See price.py's push_prices() for why both fields are checked: a variant
		# Item (#19) stores its id under SHOPWARE_VARIANT_ID_FIELD, a standalone
		# Item (#16) only ever has SHOPWARE_PRODUCT_ID_FIELD set.
		product_id = item.get(SHOPWARE_VARIANT_ID_FIELD) or item.get(SHOPWARE_PRODUCT_ID_FIELD)
		if not product_id:
			counts["skipped_not_pushed"] += 1
			continue

		item_doc = frappe.get_doc("Item", item.name)
		images = get_item_images(item_doc)
		if not images:
			# Deliberately not clearing any existing Shopware images here - see #31
			# plan's "Out of Scope".
			counts["skipped_no_image"] += 1
			continue

		# MD5 is only a change fingerprint for the image list (skip the push when nothing
		# changed), never used for security. The stored value must stay stable across runs.
		# nosemgrep: python.lang.security.insecure-hash-algorithms-md5.insecure-hash-algorithm-md5
		combined_hash = hashlib.md5(
			"|".join(img["content_hash"] or img["external_url"] or img["file_doc"] for img in images).encode()
		).hexdigest()
		if combined_hash == item.get(SHOPWARE_IMAGE_HASH_FIELD):
			counts["skipped_unchanged"] += 1
			continue

		try:
			_replace_product_images(images, product_id, account, access_token, headers)
		except Exception as e:
			counts["failed"] += 1
			frappe.log_error(title="Shopware Images: Push Failed", message=f"Item: {item.name}\n{e}")
			continue

		frappe.db.set_value(
			"Item", item.name, SHOPWARE_IMAGE_HASH_FIELD, combined_hash, update_modified=False
		)
		counts["pushed"] += 1

	frappe.db.commit()
	return counts


def _replace_product_images(
	images: list[dict], product_id: str, account, access_token: str, headers: dict
) -> None:
	"""Delete this product's existing media associations, then upload and attach the
	given images fresh, in order, with position 0 as the cover."""
	search_response = requests.post(
		build_url(account, PRODUCT_MEDIA_SEARCH_ENDPOINT),
		json={"filter": [{"type": "equals", "field": "productId", "value": product_id}]},
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	search_response.raise_for_status()
	for existing in search_response.json().get("data", []):
		media_id = existing.get("mediaId")
		if not media_id:
			continue
		# Deleting the media entity cascades to its product-media association.
		delete_response = requests.delete(
			build_url(account, f"{MEDIA_ENDPOINT}/{media_id}"), headers=headers, timeout=REQUEST_TIMEOUT
		)
		if delete_response.status_code not in (204, 404):
			delete_response.raise_for_status()

	product_media = []
	for position, image in enumerate(images):
		media_id = _upload_image(image, account, access_token, headers)
		product_media.append({"id": uuid.uuid4().hex, "mediaId": media_id, "position": position})

	update_payload = {"media": product_media, "coverId": product_media[0]["id"]}
	patch_response = requests.patch(
		build_url(account, f"{PRODUCT_ENDPOINT}/{product_id}"),
		json=update_payload,
		headers=headers,
		timeout=REQUEST_TIMEOUT,
	)
	patch_response.raise_for_status()


def _upload_image(image: dict, account, access_token: str, headers: dict) -> str:
	"""Create a Shopware media entity and upload this image's binary content into it
	- read from a local File attachment, or downloaded on the fly if the Item's
	image is a plain external URL (see get_item_images()). Returns the new media ID.
	"""
	content, file_name = _read_image_content(image)
	mime_type, _encoding = mimetypes.guess_type(file_name)
	mime_type = mime_type or "application/octet-stream"
	extension = (file_name.rsplit(".", 1)[-1] if "." in file_name else "jpg").lower()
	filename_without_ext = file_name.rsplit(".", 1)[0] if "." in file_name else file_name

	media_id = uuid.uuid4().hex
	create_response = requests.post(
		build_url(account, MEDIA_ENDPOINT), json={"id": media_id}, headers=headers, timeout=REQUEST_TIMEOUT
	)
	create_response.raise_for_status()

	upload_headers = {"Authorization": f"Bearer {access_token}", "Content-Type": mime_type}
	upload_response = requests.post(
		build_url(account, MEDIA_UPLOAD_ENDPOINT.format(media_id=media_id)),
		params={"extension": extension, "fileName": filename_without_ext},
		data=content,
		headers=upload_headers,
		timeout=REQUEST_TIMEOUT,
	)
	upload_response.raise_for_status()

	return media_id


def _read_image_content(image: dict) -> tuple[bytes, str]:
	"""Return (binary content, filename with extension) for a local File attachment,
	or by fetching a plain external image URL (SSRF-guarded via `_is_safe_url()`,
	same protection as Marcel's reference fork's `image_handler.py`)."""
	if image["file_doc"]:
		file_doc = frappe.get_doc("File", image["file_doc"])
		return file_doc.get_content(), file_doc.file_name

	url = image["external_url"]
	if not _is_safe_url(url):
		raise ValueError(f"Refusing to fetch image from unsafe URL: {url}")
	response = requests.get(url, timeout=REQUEST_TIMEOUT)
	response.raise_for_status()
	file_name = url.rsplit("/", 1)[-1].split("?", 1)[0] or "image.jpg"
	return response.content, file_name


def _is_safe_url(url: str) -> bool:
	"""Block requests to internal/private networks (SSRF protection) before fetching
	an Item's external image URL."""
	import ipaddress
	import socket
	from urllib.parse import urlparse

	try:
		hostname = urlparse(url).hostname
		if not hostname:
			return False
		ip = ipaddress.ip_address(socket.gethostbyname(hostname))
		return not (ip.is_private or ip.is_loopback or ip.is_link_local)
	except (ValueError, OSError):
		return False
