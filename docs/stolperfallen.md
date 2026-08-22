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

- **`PATCH /api/product/{id}/translations/{languageId}` silently ignores the
  `languageId` in the URL on write** — every call, regardless of which language id is
  given, writes to the same (apparently default) translation slot instead of the
  addressed one. PATCHing two different languages against the same product left only
  one `product-translation` row afterward, containing the *second* call's content;
  confirmed with a targeted retest (distinctive content PATCHed to the English
  `languageId` turned up in the German row via `POST /api/search/product-translation`
  filtered by `productId`). Discovered live while building #17
  (`shopware6/api/translation.py`) — this is the endpoint named in the issue text
  itself, so the bug wasn't caught by the doc check, only by a live round-trip test
  with two distinct languages against the same product (a single-language spot-check
  looks like success). **Working alternative**: `PATCH /api/product/{id}` (the main
  product endpoint, no `/translations/{id}` sub-path) with a nested `translations`
  object keyed by language UUID, all target languages in one call — matches the
  official "Product Translator" app tutorial's shape (which uses locale codes rather
  than UUIDs) and Marcel's fork's bulk `_action/sync` API (which does document UUID
  keys as valid). Live-verified this produces one correct, distinct
  `product-translation` row per language.

- **`price.linked: true` does not make the Admin API compute the missing
  gross/net value** — `gross` and `net` are always both mandatory on `POST`/`PATCH`,
  regardless of `linked`; omitting `net` (with only `gross` + `linked: true` set)
  returns `400 "This field is missing."`, pointer `/0/price/0/net`. `linked` is
  purely a UI hint for the Shopware Administration's price editor (its client-side
  JS recalculates the other field when a human edits gross or net there) — it has no
  effect on what the Admin API accepts or stores. Discovered live while building #18
  (`shopware6/api/price.py`): both values must always be computed and sent
  explicitly. Related: the Administration's own gross→net calculation is **not**
  rounded to 2 decimals — watched live (49.99 gross at 19% tax → `42.008403361345`
  in the price editor). A plain, unrounded Python float division
  (`gross / (1 + tax_rate / 100)`) reproduces this almost exactly
  (`42.00840336134454`) — rounding to 2 decimals here would introduce a real error
  Shopware itself avoids.

- **Re-`PATCH`ing a parent product's `configuratorSettings` with an `optionId`
  that's already linked from a prior write fails with a `500`** —
  `SQLSTATE[23000]: Integrity constraint violation: 1452 Cannot add or update a
  child row: a foreign key constraint fails (db.product_configurator_setting,
  CONSTRAINT fk.product_configurator_setting.property_group_option_id FOREIGN KEY
  (property_group_option_id) REFERENCES property_group_option (id) ON UPDATE
  CASCADE)`. Discovered live while building #19 (`shopware6/api/product.py`) on a
  second `push_variants()` run against a template product that already had
  `configuratorSettings` from the first run. **Fix**: before PATCHing the new
  `configuratorSettings` list, fetch the product's existing settings (`POST
  /api/search/product` with `associations: {configuratorSettings: {}}`) and
  `DELETE` each one individually via `/api/product/{productId}/configurator-
  settings/{settingId}` (`settingId` is the setting row's own id, not the
  `optionId`) — then the PATCH succeeds cleanly. **Scoped to the parent only**:
  the identical re-send pattern on a variant's own `options` field (re-PATCHing
  an already-linked option without clearing first) was live-tested separately and
  succeeds without error — so the delete-first step is only needed in
  `_push_template()`, not `_push_variant()`.

- **A Frappe `Int`/`Float` Custom Field defaults to `0` in the database, not
  `NULL`, for records that predate the field** — `frappe.get_all()`/`get_value()`
  return `0`, never `None`, making the field useless as a "has this ever been
  set" sentinel: an item whose real value genuinely is `0` becomes
  indistinguishable from one that was never touched. Discovered live while
  building #22's delta stock sync (`shopware6/api/stock.py`): the first-ever
  run after adding `shopware_stock_synced_qty` (Int) incorrectly treated 10 of
  11 test items as "already synced, unchanged" purely because their real stock
  happened to also be `0`. A `Datetime`/`Data` Custom Field does **not** have
  this problem — Frappe correctly leaves it unset/`None` rather than backfilling
  a default — so `shopware_stock_synced_on` (Datetime) is used as the actual
  "never synced" gate instead of the Int field. **When a Custom Field needs to
  distinguish "never set" from "set to the zero value", don't use an Int/Float
  field's `None`-ness for that — pair it with a Datetime/Data field instead, or
  check both together.**

- **A DocType's `DocField` DB rows can silently drift from the `.json` file committed
  to git, even with `developer_mode` correctly toggled off between sessions** —
  discovered while adding a field to `Shopware Storefront` for #25: loading the live
  DocType (`frappe.get_doc("DocType", "Shopware Storefront")`) showed the `warehouse`
  field (added in #10) was already missing from both the live meta *and* the DB's own
  `tabDocField` rows for that DocType, despite the git-committed JSON still listing it
  correctly and the underlying `warehouse` DB *column* on `tabShopware Storefront`
  still physically existing (`frappe.db.has_column()` returned `True` - only the field
  *metadata* was gone, not the data/column itself). Root cause not fully traced (most
  likely an earlier `bench migrate` run reconciling schema against a container whose
  on-disk JSON had drifted from git at that moment), but the fix was safe since the
  table had zero live rows at the time (test data is always cleaned up after each
  issue's verification) - no data was actually lost, just the field definition.
  **Fixed** by re-appending the field via the same `developer_mode`-toggle mechanism,
  manually reordering `doc.fields`/`idx` to restore its original position, saving, and
  redeploying the freshly-exported JSON to all 4 containers plus `bench migrate`.
  **Lesson**: after any `frappe.get_doc("DocType", ...).save()` field addition, diff
  the *entire* resulting field list against the previous git-committed JSON (not just
  confirm the new field exists) - a targeted check can miss an unrelated field having
  silently disappeared in the same save.
