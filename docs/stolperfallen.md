# Shopware Admin API — Stolperfallen

Sammlung überraschender API-Verhaltensweisen, die beim Implementieren auffielen.
Wächst mit jedem neu entdeckten Fall — siehe auch `Projekt.md` → Architecture
Decisions für den fachlichen Kontext, in dem ein Punkt jeweils gefunden wurde.

- **Collection endpoints default to JSON:API format** (`GET /api/sales-channel`,
  `/api/sales-channel-domain`, and presumably any other DAL entity listing) — fields
  come back nested under `attributes`, not flat on the object, unless the request sets
  `Accept: application/json`. Discovered while building #8's `list_sales_channels()`/
  `list_sales_channel_domains()` (`shopware6/api/sales_channel.py`): without the
  header, every field read as `None` despite a 200 response with the right item count.
  `GET /api/_info/version` (used in #6) is unaffected — it's a special info endpoint,
  not a DAL entity collection, so it already returns flat JSON. **Always set
  `Accept: application/json` on new Admin API calls unless you specifically want
  JSON:API.**

- **`currency.isSystemDefault` is a runtime field and cannot be used as a search
  `filter`** — `POST /api/search/currency` with `{"filter": [{"type": "equals",
  "field": "isSystemDefault", "value": true}]}` returns `500
  FRAMEWORK__RUNTIME_FIELD_IN_CRITERIA`. The field is present on each returned
  entity, just not filterable server-side — fetch all currencies (`POST
  /api/search/currency`, no filter) and check `isSystemDefault` client-side instead.
  Discovered live while building #16's `_get_default_currency_id()`
  (`shopware6/api/product.py`).

- **`POST /api/product` requires `taxId`, `stock`, and a `price` array (with
  `currencyId`) to create a product** — not documented in every reference source,
  confirmed against the official `developer.shopware.com` admin-api-reference
  (Product Management Quick-Start) and live-verified against the real test instance
  (Shopware 6.7.13.0) while building #16. Returns `204 No Content` with no body on
  success — there is no way to read back the new product's id from the response; a
  client-generated UUID sent as `id` in the create payload is the only way to know
  it afterwards.
