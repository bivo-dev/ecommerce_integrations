<!-- Projekt.md | START -->
# Project: ecommerce_integrations — DACH Fork (Shopware 6)

## Project Overview

This is a fork of `frappe/ecommerce_integrations` focused on DACH (Germany, Austria, Switzerland) support for Shopware 6.

The goal is to build a robust ERPNext ↔ Shopware 6 integration, ideally as a contribution back to `frappe/ecommerce_integrations` once it is stable. It handles:
- 4 Shopware 6 storefronts on a single instance: `.de` (EUR/19%), `.at` (EUR/20%), `.ch` (CHF/7.7%), `.international`
- ERPNext as the leading system (Single Source of Truth)
- DACH-specific tax mapping, price lists, and currency handling
- Multi-sales-channel support within a single ERPNext instance

Origin story: https://discuss.frappe.io/t/shopware-6-api-erpnext-api/85123/28 — the forum thread where this whole effort started, and where TubaApollo (Julian) and Marcel1 also posted their work.

---

## Repository Structure

```
frappe/ecommerce_integrations (upstream, official)
        ↓ fork
csaeum/ecommerce_integrations (GitHub, public mirror)
        ↑ mirror (push manually/CI, never develop here)
Forgejo: Frappe-Projekte/ecommerce_integrations (primary workspace — git.web-seo-consulting.eu)
├── main                          ← clean, kept in sync with frappe upstream (main)
├── develop                       ← kept in sync with frappe upstream (develop)
├── shopware6-dach                ← active development branch (work here only)
├── julian-upstream                ← old squashed snapshot of TubaApollo's work (superseded, see below)
├── reference/julian/*             ← TubaApollo's full branch history, backed up 2026-08-21
│                                     (his GitHub repo was deleted — this is now the only copy)
└── reference/marcel/feat/multi-channel-integrations
                                  ← Marcel1's (DrdotHouse2106) branch, backed up 2026-08-21
```

**Rules:**
- All development happens on `shopware6-dach`
- Never commit directly to `main` or `develop`
- `reference/julian/*` and `reference/marcel/*` are read-only — cherry-pick only, never merge wholesale
- GitHub (`github` remote) is a mirror only — never push directly to GitHub

---

## Git Remotes (local clone: `~/Entwicklungsumgebung/Forgejo/Frappe-Projekte/ecommerce_integrations`)

| Name | URL | Purpose |
|---|---|---|
| `origin` | `ssh://git@forgejo.localdomain:2222/frappe-projekte/ecommerce_integrations.git` | Primary — push here daily. Web UI: https://git.web-seo-consulting.eu/Frappe-Projekte/ecommerce_integrations |
| `github` | `https://github.com/csaeum/ecommerce_integrations.git` | Public mirror |
| `upstream` | `https://github.com/frappe/ecommerce_integrations.git` | Fetch Frappe updates |
| `julian` | `https://github.com/TubaApollo/ecommerce_integrations.git` | **Dead — repo deleted by TubaApollo (verified 2026-08-21, HTTP 404).** Full history preserved as `reference/julian/*` on origin. Remove this remote from fresh clones. |
| `marcel` | `https://github.com/DrdotHouse2106/ecommerce_integrations.git` | Marcel1's fork, single branch `feat/multi-channel-integrations`. Backed up as `reference/marcel/feat/multi-channel-integrations` on origin. |

**Note on SSH:** the Forgejo git/SSH endpoint runs on `forgejo.localdomain:2222` (internal hostname, non-standard port — must be specified explicitly, e.g. `ssh://git@forgejo.localdomain:2222/...`, default port 22 hits a different service). The web/API endpoint is the public `git.web-seo-consulting.eu`.

---

## Shop Configuration

| Shop | Domain | Currency | VAT |
|---|---|---|---|
| DE | projektleder.de | EUR | 19% |
| AT | projektleder.at | EUR | 20% |
| CH | projektleder.ch | CHF | 7.7% |
| International | projektleder.com | EUR | varies |

All storefronts run on a **single Shopware 6 instance** (always latest version, see Local Environments) with separate Sales Channels per country. ERPNext connects to this one instance and handles each Sales Channel independently.

---

## Shopware Admin API Gotchas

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

---

## Architecture Decisions

- **ERPNext is the leading system** — product data, pricing, and stock are managed in ERPNext and pushed to Shopware. Never the other way around.
- **One-directional sync (for now)** — orders flow from Shopware into ERPNext as Sales Orders. Everything else is one-directional (ERPNext → Shopware). Two-way sync is a future goal once the core integration is stable.
- **ZUGFeRD/XRechnung** — handled by `alyf-de/eu_einvoice`. Do not build this yourself.
- **Multi-currency** — CHF price lists are managed separately in ERPNext. Do not mix EUR and CHF logic.
- **One storefront record per country per account, with a domains/languages child table** — `Shopware Storefront` (#7) models exactly one row per country (DE/AT/CH/INT), linked to one `Shopware Account`, plus a child table `Shopware Storefront Domain` (full URL + Language link, at least one row required). This mirrors Shopware's own model directly: one Sales Channel (≈ our Storefront, one country, one currency) can carry multiple Sales Channel Domains (≈ our child rows, one URL + language each). Covers both real-world patterns without special-casing: one dedicated domain per language (`https://shop.de`), or one domain with language-prefixed paths (`https://shop.com/de/`, `https://shop.com/fr/`). Checked both `reference/julian/*` and `reference/marcel/*` before deciding (see #7 plan) — neither has a real domain/language model (Marcel's `Shopware Sales Channel` child table just keeps the first domain it sees for a label). Currency stays on the Storefront, not per domain — one price list per country is enough for our ERPNext model; revisit only if that assumption breaks.
- **Currency propagation to Shopware is unsolved upstream too** — both reference forks hardcode `"EUR"` when pushing prices to Shopware's API, with no real link between a sales channel's currency and the `currencyId` sent. Relevant once #18 (push prices per storefront/price list) is tackled — do not assume the reference code has this solved.
- **Storefront/Price List currency consistency is validated, unlike either reference fork** — `Shopware Storefront.validate()` (#9) throws if `price_list.currency` doesn't match the storefront's own `currency`. Checked both `reference/julian/*` and `reference/marcel/*`: their shared `price_handler.py:get_channel_price()` resolves the price list purely by priority (channel price list → `default_selling_price_list` fallback), with no currency check at all. No prior art to attribute here — this is an original addition.
- **Warehouse is a direct per-storefront field, deliberately diverging from Julian's `Shopware Warehouse Mapping`** (#10) — Julian's child-table concept hangs off the single global `Shopware Setting` (not per-channel) and is dead code: `ShopwareSettingController` reads a misspelled attribute (`self.warehouse_mappings` vs. the real `shopware_warehouse_mapping` field), and `ShopwareSetting` never even inherits that controller. Both reference forks actually sync stock using a single global `warehouse` field instead. Our `Shopware Storefront.warehouse` (Link → `Warehouse`, validated against `company` — same pattern as `price_list`/`currency` in #9) is simpler, correctly scoped to our one-storefront-per-country model, and actually wired in. No prior art to attribute.
- **Shopware Language ID is stored per domain row, not per storefront** (#11) — `Shopware Storefront Domain.shopware_language_id` (read-only, filled by `fetch_shopware_mapping()`, formerly `fetch_sales_channel_id()` from #8, renamed since it now resolves both the sales channel and the per-domain language). Neither reference fork persists a Shopware-language-ID mapping anywhere; Marcel resolves it dynamically at push time instead (`product_sync/engine/payload.py:_all_shopware_languages()`, live `search/language` call, 1h Redis cache). Confirmed live that `GET /api/sales-channel-domain` does return `languageId` per domain (undocumented in our code until now) — used directly instead of a second API call.
- **Category import uses `POST /api/search/category` with pagination, `shopware_category_id` Custom Field on `Item Group` for dedup, and `rebuild_tree()` after bulk import** (#12) — Julian doesn't import categories at all (only the reverse Item Group → Shopware direction, on a different client stack). Marcel does, but through a heavy `catalog_mirror` adapter framework we deliberately did not adopt; we did take three concrete design facts from it (informed decision, not ported code, no attribution comment needed): the search-endpoint pagination shape, dedup via a dedicated ID field rather than name matching, and calling `frappe.utils.nestedset.rebuild_tree("Item Group")` once after bulk inserts. The Custom-Field-on-core-doctype mechanism itself (`create_custom_fields`, called from `Shopware Account.validate()` when active) is copied from this same repo's own `shopify_setting.py`/`amazon_sp_api_settings.py` pattern — Frappe's own convention, not a Julian/Marcel technique. Live-tested against Christian's real production category tree (115 categories, real names) — second import run correctly skipped all 115, nested-set `lft`/`rgt` verified consistent.
- **Product import dedups on `item_code == productNumber` directly, resolves category from #12's already-imported Item Groups, falls back to `"All Item Groups"`** (#13) — Julian only imports products one-at-a-time during order import (`create_items_if_not_exist`, via the `lib_shopware6_api_base` SDK, not our raw-`requests` pattern), takes only `categories[0]`, and creates the Item Group on the fly instead of reusing #12's import; dedup goes through an `Ecommerce Item` DocType. Marcel's `import_handlers/product_importer.py` is a real paginated bulk importer with the same `POST search/product` pagination shape we already use, and — same overreach problem already rejected in #12's `catalog_mirror` — also pulls in prices/stock/images/variants/brand/SEO, none of which are in scope here. Notably, Marcel's category-map builder filters on the exact same `Item Group.shopware_category_id` field name we chose independently in #12 — good confirmation it's a natural Frappe convention, not a coincidence worth attributing. Three informed (not ported) decisions taken: dedup via `item_code` directly rather than an `Ecommerce Item` indirection (simpler since `item_code` is already `Item`'s autoname field), first-category-with-an-existing-`Item Group`-mapping resolution with no additional-categories child table (out of scope), and `"All Item Groups"` as the fallback (guaranteed to exist, unlike Marcel's demo-data-only `"Products"`). Live-verified against the real catalog (2279 products): `POST /api/search/product` needs explicit `{"associations": {"categories": {}}}` to return the category m:n relation at all — confirmed the `id` key is present and matches `Item Group.shopware_category_id` values from #12. Full round-trip: 2279 created (87 resolved to a real category, 2192 fell back), second run skipped all 2279.
- **Variant import uses ERPNext's native `has_variants`/`variant_of`/`attributes` mechanism directly, fetches variant children embedded via the `children` association (never a separate `parentId`-filtered call), and dedups Item Attributes by name** (#14) — Julian and Marcel both already use ERPNext's native variant system (no custom parallel structure), good confirmation this is the right approach; both fetch children embedded on the same `POST search/product` call via a `children` association rather than a second request, which we adopted directly. Marcel's `product_importer.py:454` comment states — and we independently live-confirmed against the real catalog — that a Shopware parent's own `options` array is always empty; only variant children carry the group/value matrix, so `list_products()` requests `children.options.group` and reads attributes exclusively from there. Julian's `_create_attributes()` reads only the parent's (always-empty) `options`, a latent bug — ERPNext's own `item.py:validate_attributes()` throws `"Attribute table is mandatory"` on an empty `attributes` table for `has_variants=1`, so Julian's code would fail on any real variant product; not copied. Both forks dedup product/variant links via the base app's `Ecommerce Item` DocType; we again dedup on `item_code` directly plus a dedicated `shopware_variant_id` Custom Field (extending the `shopware_product_id` pattern from #13), consistent with the #13 decision and the issue's explicit requirement. Item Attribute dedup-by-name and `Item Attribute Value.abbr` generation follow Julian's/Marcel's shared, simple approach (`frappe.db.exists`, case-insensitive value append) — **with one deliberate improvement**: their `abbr = value[:10]` truncation is not collision-safe and broke on Christian's real catalog (two distinct property values sharing the same first 10 characters, e.g. two "Keralux® ..." variants, both truncating identically) — ERPNext's own `validate_duplication()` correctly rejected the resulting duplicate abbreviation. Fixed with a `_generate_abbr()` helper that appends a numeric suffix on collision, same disambiguation idea already used for Item Group names in `_unique_item_group_name()` (#12). No scope creep: no prices/stock/images, no Shopware `properties` relation (only the variant-driving `options` relation), no generic custom-field mapper (all present in Marcel's importer, explicitly rejected as in #12/#13). Live-verified against the real catalog: 72 templates + 2181 variants + 26 unchanged plain (non-variant) products = 2279 total, 72 Item Attributes created (each product's colour group has a per-product Shopware name like "Farben Mojave | Büffelleder", not a shared "Colour" group — real Shopware data, not a dedup bug), second run skipped all 2279 and left the attribute count unchanged.
- **Reconciling pre-existing ERPNext Items reuses #13/#14's `list_products()` for an in-memory SKU lookup instead of any batched API, links via the `shopware_product_id`/`shopware_variant_id` Custom Fields, and touches no other Item field** (#15) — the underlying "match by SKU, link, touch nothing else" pattern turned out to predate both forks entirely: it's copied near-verbatim in both from this repo's own pre-existing Shopify (`shopify/product.py:273`) and Unicommerce (`unicommerce/product.py:124`) connectors, not a Shopware-specific contribution from either. Julian's `shopware6/product.py:393` `_match_sku_and_link_item()` is a silent fallback baked into product import (no report, one `frappe.db.get_value()` call per Shopware product, no UI button found), and links via a new `Ecommerce Item` row rather than a Custom Field. Marcel's `product_sync/api.py:509` `auto_adopt_by_sku()` is a much closer match to this issue — its own whitelisted endpoint with a UI button and an `{adopted, skipped_already_mapped, no_match, ambiguous}` report — and avoids N+1 lookups by batching Shopware's `equalsAny` filter (500 SKUs/call). We didn't need to reproduce that batching: our own `list_products()` (built in #13, reused unchanged here) already fetches the entire catalog in one paginated sweep (live-tested at 2279 products), so building an in-memory `productNumber → (shopware_id, is_variant)` dict from it is sufficient to avoid N+1 on both sides without an API-side batching mechanism. Consistent with #13/#14: links via the existing Custom Field pair, not `Ecommerce Item`; only the ID field is set on a match, no other Item field is touched, and items retroactively matching a variant SKU are **not** restructured into ERPNext variants (out of scope, matches the issue text exactly — "Shopware Product ID in Custom Field eintragen", nothing more). Live-verified: two pre-existing test Items (one matching a real parent SKU, one matching a real variant SKU) were correctly linked via the respective field with `item_name`/other fields left untouched; a third Item with a non-existent SKU stayed unlinked; a second run reported both as `already_linked` and relinked nothing. **Milestone 4 is complete** with this issue — all 4 issues (#12-#15) closed.
- **Pushing ERPNext Items to Shopware uses the same `POST /api/product` / `PATCH /api/product/{id}` per-item calls named in the issue text, client-side-generated UUIDs for new product IDs, and reuses the `shopware_product_id` Custom Field for the create-vs-update decision** (#16, first issue of Milestone 5 — direction reverses to ERPNext → Shopware) — both reference forks' shared "legacy" exporter (`export/template_handler.py`/`product_uploader.py`, near-identical in both) matches this REST shape; Marcel's newer `product_sync/engine/adapters/shopware.py` instead uses Shopware's bulk `POST /_action/sync` upsert API, which doesn't match the issue text and was not adopted. Both forks generate the new product's UUID client-side (`generate_uuid(f"product_{item_code}")`) rather than reading it from the POST response — confirmed live this is actually required, not just a style choice: `POST /api/product` returns `204 No Content` with no body, so there is no other way to know the new ID. We use `uuid.uuid4().hex` (non-deterministic; no need for a repeatable derivation since the ID is persisted immediately). Both forks additionally do a defensive `GET /product/{id}` before every create to catch products that already exist in Shopware under a different ERPNext link — not needed here, since #15 (Reconcile Items) already covers that case before #16 ever runs; a leftover duplicate now surfaces as a per-item `failed` count instead of being silently skipped or overwritten. Both forks link via the `Ecommerce Item` DocType instead of a Custom Field — not adopted, consistent with the #13/#14/#15 decision to keep using `shopware_product_id`/`shopware_variant_id` directly on `Item`.
- **Shopware's product-create constraints go beyond what either fork's code comments make obvious, and beyond the issue's own field list** — checked the official docs directly this time (`developer.shopware.com` → [admin-api-reference, Product Management Quick-Start](https://github.com/shopware/admin-api-reference/blob/main/docs/guides/quick-start/02-product-management.md)) rather than trusting the forks' `product_mapper.py` comments alone: `POST /api/product` requires not only `taxId` and `stock` (both forks set these) but also a `price` array with a `currencyId` — undocumented in the issue text, which only lists item_code/name/active. Confirmed live against the real Shopware 6.7.13.0 instance before writing any code (per the established #13/#14 "live-check before finalizing" habit) — a bare create without `price` genuinely fails. Resolved without pulling #18's real price/tax logic forward: `taxId` and `price` are populated with placeholder values on create only (`stock: 0`, `price: [{gross: 0, net: 0, linked: false}]`, tax = any existing tax entity, currency = system default) — the same "zero out the price" pattern both forks already use for their own template/parent products, just applied here to every simple product's initial create. `PATCH` (update) never re-sends these three fields, so an existing product's real price/stock/tax (once #18 sets them) is never clobbered by a later #16 name/active sync. One genuinely new finding, not in either fork: Shopware's `currency.isSystemDefault` is a **runtime field** and cannot be used as a search `filter` (`POST /api/search/currency` with that filter returns `FRAMEWORK__RUNTIME_FIELD_IN_CRITERIA`) — the default currency must be found by fetching all currencies and checking `isSystemDefault` client-side instead.
- **Push targets only simple Items (`has_variants=0`, no `variant_of`)** — template/parent products and variant children need Shopware's `parentId`/`configuratorSettings` structure, which is explicitly #19's scope; pushing them via the plain `/api/product` shape used here would be wrong. Every run pushes **all** matching Items unconditionally (not just newly-changed ones) — create if unlinked, update (name + active only) if linked — matching the issue's "vorhandenen Artikel aktualisieren" requirement literally; a `disabled=1` Item maps to Shopware `active: false`. Trigger is a manual "Push Items" button on `Shopware Account`, consistent with the account-level button pattern from #12-#15; both forks' automatic `Item.on_update` → queue-job hook was deliberately not adopted — not required by the issue text and would be a bigger behavioral change (implicit background pushes on every Item save) than this issue's minimal scope. Live-verified: two test Items (new active, new disabled) both created correctly (`productNumber`/`name`/`active` all correct in Shopware); after editing `item_name` and toggling `disabled` in ERPNext, a second push updated both in place with `productNumber` unchanged and `created: 0` (fully idempotent); per-item failures don't abort the batch (`try`/`except` around each `_push_item()` call, counted separately).
- **Build the basis first** — the 30 tracked issues are ordered bottom-up (directory structure → DocTypes → auth → basic sync → tax/pricing/shipping). Do not skip ahead to tax mapping, shipping, or pricing before the foundational DocTypes and sync mechanics work end-to-end. See repo issues.
- **Target platform: Frappe / ERPNext v16.** `pyproject.toml` is pinned to `>=16.0.0,<17.0.0` for both `frappe` and `erpnext` (matches Frappe's own `version-16` branch), bumped 2026-08-22 as the first isolated commit on `shopware6-dach`.

---

## Code Attribution

When code is ported from `reference/julian/*` or `reference/marcel/*` into `shopware6-dach`, **always add a comment stating the origin** — this is not about claiming their work, credit stays with them:

```python
# Adapted from TubaApollo/ecommerce_integrations @ <commit-sha>
# https://github.com/TubaApollo/ecommerce_integrations (repo deleted, see reference/julian/* on this fork)
```

```python
# Adapted from DrdotHouse2106/ecommerce_integrations @ <commit-sha>
# https://github.com/DrdotHouse2106/ecommerce_integrations/tree/feat/multi-channel-integrations
```

Prefer `git cherry-pick -x` (keeps the origin commit hash in the message automatically) over manual copy-paste where possible.

See also `CONTRIBUTORS.md` (repo root) — a standalone, always-visible credits page for
Julian (TubaApollo) and Marcel1 (DrdotHouse2106), plus the license rationale. Under
GPLv3 (see `LICENSE`), copyright/license notices in this repo may not be stripped when
the code is redistributed or modified (GPLv3 §4/§5) — this attribution is legally
binding, not just a convention.

---

## Commit Messages

Follow Conventional Commits — required for clean Pull Requests to Frappe:

```
feat(shopware): add DE/AT/CH tax mapping
fix(shopware): correct CHF price list selection
refactor(shopware): extract auth logic into separate module
docs(shopware): update setup instructions
test(shopware): add unit tests for tax mapping
```

- Scope is always `shopware` for Shopware-related changes
- Keep subject line under 72 characters
- Write in English
- Reference issue numbers where applicable: `feat(shopware): add tax mapping (#42)`

---

## Reference Code

### Marcel1's Fork (DrdotHouse2106) — check this first for Shopware6 work

Branch: `reference/marcel/feat/multi-channel-integrations`

Marcel and Julian's branches share a common ancestor but then diverged independently — Marcel did **not** build on Julian's later work. For Shopware6-specific functionality, Marcel's branch is currently the more extensive reference: full product catalogue import, variant import, delta stock sync, custom-field mapping, category/SEO import, unified customer numbers, Grundpreis (unit price) handling.

```bash
git log reference/marcel/feat/multi-channel-integrations --oneline
```

### Julian's Fork (TubaApollo)

Branch: `reference/julian/feat/multi-channel-integrations` (also: `reference/julian/develop`, `reference/julian/main`, and several `reference/julian/feat/*` topic branches — see Repository Structure above)

Julian's work covers multi-channel branding/checkout fields and a separate Medusa v2 integration — less Shopware6-specific depth than Marcel's branch, but check before building anything new.

```bash
git log reference/julian/feat/multi-channel-integrations --oneline
```

### Julian's Webhook Plugin (separate project, not part of this fork)

[`TubaApollo/shopware6-erpnext-webhook`](https://github.com/TubaApollo/shopware6-erpnext-webhook)
— a standalone Shopware 6 PHP plugin (composer package
`tubaapollo/shopware-webhook-connector`, **MIT-licensed**, independent of this repo's
GPLv3). Not something to merge or cherry-pick — different language, different repo,
installed inside Shopware rather than ERPNext. Relevant as a **design reference for
Milestone 8** (order import, see #27): it sends signed (HMAC-SHA256) webhooks on
`order.placed`, `order.state.changed`, `order_transaction.state.changed`, and
`customer.written`, with a ready-made ERPNext preset that already targets
`https://your-erpnext.com/api/method/ecommerce_integrations.shopware6.connection.webhook_handler`
as the receiving endpoint — i.e. it anticipates a `shopware6/connection.py` with a
whitelisted `webhook_handler()` function on our side. Worth reviewing when #27 is
tackled, to decide whether order import should be poll-based (`GET /api/order`, as
currently scoped) or webhook-driven using this plugin's payload shape — see comment on
#27.

### Cherry-pick approach

Do not merge either reference branch wholesale — only take what is relevant and clean, and always add an attribution comment (see above):

```bash
git checkout shopware6-dach
git cherry-pick -x <commit-hash>
```

### Review Process for Reference Code (Marcel1 & Julian)

Before writing any code that overlaps with what Marcel1 or Julian already built, review their implementation **together** (Christian + Claude) and decide together whether:
- their approach is still the best available option, or
- Frappe's current framework/docs call for a different approach — Frappe keeps evolving, so a pattern that was correct when Marcel/Julian wrote it may no longer be idiomatic.

Not a one-time check — repeat it after every sync from `upstream` (see Daily Sync Policy below), since a Frappe update can make an older reference pattern outdated even if it still technically works.

**Security:** code adapted from `reference/marcel/*` or `reference/julian/*` must pass the same security bar as Frappe's own CI/CD for `ecommerce_integrations` — specifically the **Semgrep scan** in `.github/workflows/linters.yml` against [`frappe/semgrep-rules`](https://github.com/frappe/semgrep-rules) (ruleset `r/python.lang.correctness` + Frappe's custom rules), plus the pre-commit hooks in `.pre-commit-config.yaml` (`check-ast`, `debug-statements`, `ruff`). Applies equally to both forks — do not cherry-pick anything that would fail these checks, regardless of whether it worked in the original fork. In doubt, run `pre-commit run --all-files` and the Semgrep scan locally against the cherry-picked commit before merging it into `shopware6-dach`.

### Frappe Upstream

Pull updates regularly to keep `main`/`develop` in sync:

```bash
git checkout develop
git pull upstream develop
git checkout main
git pull upstream main
```
Rebasing `shopware6-dach` onto an updated `main`/`develop` is a deliberate, separate step — not done automatically, since it can conflict with in-progress work.

**Important: `upstream/develop` is not the right sync target for us.** Checked 2026-08-22:
`upstream/develop` and `upstream/version-16` have diverged from each other (neither is an
ancestor of the other). `develop` pins `frappe = ">=16.0.0-dev,<=17.0.0-dev"` — a
deliberately wide, bleeding-edge range reaching into v17-dev — while `version-16` pins
the exact stable `>=16.0.0,<17.0.0` we target. `develop` also carries unrelated
Unicommerce feature work not relevant to us. **Always sync `shopware6-dach` against
`upstream/version-16`, not `upstream/develop`.**

Given how merge-heavy `shopware6-dach`'s own history already is (many old
`Merge pull request ...`/`Merge branch 'develop'` commits from previous upstream
syncs), a linear `git rebase` was rejected in favor of a single
`git merge upstream/version-16` — one round of conflict resolution instead of one
per replayed commit, and no force-push needed. Last synced this way: 2026-08-22
(merge commit `84059ce`), resolving conflicts in `pyproject.toml` (kept our
`boto3~=1.34.143` pin, `[project.urls]`, and the `isort` config — none of which
existed at the fork point, so they're intentional additions, not upstream regressions)
and `.gitignore`; all other conflicting files (`amazon/`, `shopify/`, `unicommerce/`,
CI workflows, `.pre-commit-config.yaml`) were taken as-is from upstream, since our
side only had stale lint-fix commits there, never intentional changes.

### Purpose of local `main`/`develop` — and the path to a PR against Frappe

Technically, local `main`/`develop` are **redundant** with `remotes/upstream/main`/`remotes/upstream/develop` (already available after any `git fetch upstream`). We keep them anyway because they're cheap to maintain (fast-forward only, never diverges) and because they serve two real purposes:

1. **Make Frappe's upstream state available on Forgejo itself** — so the current state is visible in the Forgejo web UI and usable even from a machine/clone that only has the `origin` remote configured, without needing `upstream` added separately.
2. **Serve as the base for the eventual PR branch back to Frappe.** `main`/`develop` are *not* that PR branch themselves — they stay clean, untouched mirrors. The actual contribution workflow, once `shopware6-dach` is stable enough:
   - Cut a new branch from an up-to-date `develop` (e.g. `upstream-pr/shopware6`)
   - Cherry-pick only the clean, relevant commits from `shopware6-dach` — never the reference-code commits from `reference/julian/*` / `reference/marcel/*` as-is, and never work-in-progress/dead-end commits
   - Push that branch to the `github` mirror (`csaeum/ecommerce_integrations`) — the mirror stops being push-only-CI at that point and becomes the actual PR source, since Frappe's upstream lives on GitHub, not Forgejo
   - Open the PR from there against `frappe/ecommerce_integrations`

This PR branch does not exist yet — it gets created once there's something on `shopware6-dach` worth contributing back.

---

## Daily Sync Policy

On every day this project is actively worked on:
- **Sync all repos where it makes sense** before starting work — `git fetch` on `origin`, `upstream`, and (while still relevant) `marcel`, so we're never building on stale code. This does not mean auto-merging/rebasing `shopware6-dach` every time — just make sure the latest state is known and reviewed before deciding whether to pull it in.
- **After every `upstream` sync:** re-run the reference-code review (see "Review Process for Reference Code" above) for any area of `shopware6-dach` that overlaps with Marcel1's or Julian's work — a Frappe update can make an older reference pattern outdated even if it still passes.
- **Update the test environments to their latest version** before relying on them:
  - `ErpNext-Sync` (`~/Entwicklungsumgebung/docker/ERPNext/erpnext-sync/`) — pull the latest `frappe_docker` and re-pull the ERPNext image.
  - DDEV Shopware (`~/Entwicklungsumgebung/ddev/sw6-erpnext/`) — always run the latest available Shopware 6 version, no fixed pin.

---

## What NOT to Build

| Feature | Solution |
|---|---|
| ZUGFeRD / XRechnung | Install `alyf-de/eu_einvoice` — do not build |
| DATEV export | ERPNext Community Apps or a simple Server Script |
| Shopware webhook receiver | TubaApollo's plugin: https://github.com/TubaApollo/shopware6-erpnext-webhook (still online, unlike his ecommerce_integrations fork) |

---

## Local Environments

### Git repo (this repo)
`~/Entwicklungsumgebung/Forgejo/Frappe-Projekte/ecommerce_integrations` — see Git Remotes above.

### ErpNext-Sync (ERPNext development instance)
`~/Entwicklungsumgebung/docker/ERPNext/erpnext-sync/` — separate from the pre-existing `erpnext-dev1` (which stays untouched for other purposes).

- Based on `frappe/frappe_docker` (main branch), `pwd.yml` quick-start compose file, currently pinned to image `frappe/erpnext:v16.32.3`
- `docker compose up -d` / `docker compose down` from that directory
- Published port: **8081** (not 8080, to avoid clashing with `erpnext-dev1` if both run at once — note: `pwd.yml`'s frontend service hardcodes `8080:8080`; `compose.override.yaml` uses the `!override` YAML tag to replace rather than add to that, otherwise both ports end up published)
- Site name: `frontend`, default login `Administrator` / `admin`
- **`ecommerce_integrations` is deployed by hand, not via `bench get-app`/`install-app`** — every code change is pushed with `docker cp` into `apps/ecommerce_integrations` on all 5 containers (`backend`, `scheduler`, `queue-short`, `queue-long`, `websocket`), followed by a restart. This works because the app's `.pth` file/dist-info and the site's `installed_apps` entry were set up once early in the project and have persisted since. **Two related gotchas, both hit in practice:**
  - Only `sites` and `logs` are named Docker volumes (`erpnext-sync_sites`, `erpnext-sync_logs`) — `apps/` and the Python venv (`env/`) are **not** persisted. Recreating a container (`docker compose up -d <service>`, not a plain `docker restart`) wipes `apps/ecommerce_integrations` and its `.pth` registration entirely on that container; a plain `docker restart` is safe and keeps the writable layer intact. If a container ever needs recreating (e.g. after a `compose.override.yaml` change), restore `apps/ecommerce_integrations`, the matching `ecommerce_integrations.pth`, and the `ecommerce_integrations-<version>.dist-info` directory from another still-running container's `env/lib/python3.14/site-packages/` first.
  - `sites/apps.txt` (on the shared `sites` volume, so identical across all 5 containers) is the bench-level app list `frappe.get_all_apps()` reads — distinct from the site's own `installed_apps` list in `site_config.json`. If `ecommerce_integrations` is missing from `apps.txt` (as it was here — likely never added since the app was never `bench get-app`-installed), Frappe's `frappe.local.module_app` mapping silently drops the `shopware6` module, surfacing as `"Modul shopware6 nicht gefunden"` on any Shopware doctype page. Was masked for most of the project by a stale Redis `app_modules` cache entry; only surfaced after a `bench clear-cache`. Fix: append `ecommerce_integrations` to `sites/apps.txt`, then `bench clear-cache` + restart.
  - Restoring only the app's own directory/`.pth`/dist-info after a container recreation (previous bullet) is **not** enough — it does not reinstall the app's declared third-party pip dependencies (`ShopifyAPI`, `boto3`, etc., from `pyproject.toml`), since those live only in the venv (`env/`), also wiped on recreate. Manifested as `ModuleNotFoundError: No module named 'shopify'` on the ERPNext home page (Frappe's boot-time sidebar loader imports every installed doctype module, including `shopify_setting.py`, not just the one being viewed) — a `.pth`-only restore is invisible on narrower tests (e.g. loading a single Shopware doctype page) because it doesn't reach the code path that needs the missing dependency. Fix: `env/bin/pip install -e apps/ecommerce_integrations` (reads `pyproject.toml`, installs everything, cleanly reinstalls the app itself too), not just a file copy.
  - The **only** fully durable fix for all three gotchas above is to stop deploying by hand — a bind-mount of `apps/ecommerce_integrations` from this git repo, or a small redeploy script, would survive any container recreation. Raised with Christian twice (after the #14→#15 incidents); he deferred a decision both times without choosing an option — **do not assume anything was decided**, revisit only if he brings it up again.
- The `erpnext-sync` stack's `backend` service pins the Shopware DDEV network's colliding `db` hostname via `extra_hosts` in `compose.override.yaml` (`db:172.25.0.3`, the erpnext-sync `db` container's own bridge IP) — needed only while `backend` is temporarily joined to `ddev-sw6-erpnext_default` for live testing (see Shopware Admin API Gotchas). Durable across restarts, unlike the manual `/etc/hosts` pin used before this existed; update the IP if the stack is ever fully recreated (`docker compose down && up`), since it isn't pinned via Docker IPAM.

### Shopware 6 (DDEV)
`~/Entwicklungsumgebung/ddev/sw6-erpnext/` — **built 2026-08-21.** Shopware 6.7 via `composer create-project shopware/production .`, DDEV config: PHP 8.4, MariaDB 11.8, nginx-fpm (same conventions as `sw6-blanko`). Not a git repo — pure DDEV test instance, matches the rule that DDEV projects are for testing only, never edited/versioned directly.

- Always use the latest available Shopware 6 version (no fixed pin) — re-check on each fresh setup/update
- **Seed data: DB dump from Christian's own live Shopware shop** (already runs the same 4 DE/AT/CH/International storefront setup), imported as-is with real customer data — a decision he made explicitly, not to be revisited without asking again.
  - **Dump file location:** `~/Entwicklungsumgebung/ddev/sw6-erpnext/180500.tar.zst` (a `.tar` containing `SWDB.sql`, zstd-compressed). This is the canonical location for future re-imports.
  - **Import policy: one-time seed, refresh only on request.** Do not re-import automatically as part of the daily sync — local test progress (test orders, sync state, manual changes) must not be silently wiped. Re-import only when Christian explicitly asks for a fresh dump.
  - **Re-import procedure** (DDEV's `import-db` doesn't accept `.tar.zst` directly, must decompress first):
    ```bash
    cd ~/Entwicklungsumgebung/ddev/sw6-erpnext
    mkdir -p .ddev/.import-tmp && cd .ddev/.import-tmp
    zstd -d -c ../../180500.tar.zst | tar -x   # produces SWDB.sql
    cd ../..
    ddev import-db --file=.ddev/.import-tmp/SWDB.sql
    rm -rf .ddev/.import-tmp                    # don't leave decompressed personal data lying around
    ```
  - The dump file itself never goes into git — this DDEV project isn't version-controlled at all (see above).
  - Because the seed data is a real, non-anonymized dump: treat this DDEV instance as containing real personal data. Don't push it anywhere, don't expose it beyond localhost, don't use it as a source for demo/screenshot data outside this machine.
- **Storefront domains:** the dump's `sales_channel_domain` table originally pointed to the real live domains (`projektleder.de/.at/.ch`, `projectleather.international`). Rewritten to local DDEV subdomains so the storefronts are browsable locally without touching real production domains or /etc/hosts:

  | Storefront | Local URL |
  |---|---|
  | DE | https://de.sw6-erpnext.ddev.site |
  | AT | https://at.sw6-erpnext.ddev.site |
  | CH | https://ch.sw6-erpnext.ddev.site |
  | International | https://international.sw6-erpnext.ddev.site |
  | Admin | https://sw6-erpnext.ddev.site/admin |

  This rewrite is codified as a `post-import-db` hook in `.ddev/config.yaml` (`hooks.post-import-db`), so it re-applies automatically on every future re-import — no manual SQL needed after a refresh.

- **Post-import steps required** (DB dump predates this fresh `composer create-project` install):
  1. `touch install.lock` — dump already contains an installed shop, skip the installer redirect.
  2. `ddev exec bin/console database:migrate --all` — imported schema is older than the freshly installed core, migrations must be replayed (25 migrations needed on the 2026-08-21 import).
  3. `ddev exec bin/console cache:clear`
  - These three are one-time-per-fresh-DDEV-project steps, not needed again on a plain re-import into an already-migrated project.
- **Known limitation:** the shop's real custom theme plugins (`WSC_SWTheme_Main`, `WSC_ThemeSWProjektleder` — Christian's own plugins, source in `SW-Themes/` on Forgejo) are not installed here, only bare `shopware/production`. AT/CH/International storefronts 500 on their theme runtime config as a result; DE currently renders (200) because a theme cache happened to be warm — not reliable long-term. **This does not block sync work** — the ERPNext integration talks to the Shopware **Admin API**, not storefront rendering, and the Admin API / `/admin` panel work fine against the imported data (verified via `bin/console user:list`, real accounts incl. `wsc-csaeum` / Christian.Saeum@Web-SEO-Consulting.eu present). Only revisit installing the theme plugins if we actually need to browse/test the visual storefront.

---

## Key Links

| Description | URL |
|---|---|
| Origin forum thread | https://discuss.frappe.io/t/shopware-6-api-erpnext-api/85123/28 |
| Forgejo (primary, web UI) | https://git.web-seo-consulting.eu/Frappe-Projekte/ecommerce_integrations |
| GitHub (mirror) | https://github.com/csaeum/ecommerce_integrations |
| Frappe upstream | https://github.com/frappe/ecommerce_integrations |
| Frappe e-commerce integration docs | https://docs.frappe.io/erpnext/erpnext_integration#e-commerce-integration |
| Julian's fork (deleted, reference only via `reference/julian/*`) | https://github.com/TubaApollo/ecommerce_integrations |
| Julian's webhook plugin | https://github.com/TubaApollo/shopware6-erpnext-webhook |
| Marcel1's fork | https://github.com/DrdotHouse2106/ecommerce_integrations/tree/feat/multi-channel-integrations |
| Shopware Webhook Docs | https://developer.shopware.com/docs/guides/plugins/apps/webhook.html |
| ERPNext Multi-Currency | https://docs.frappe.io/erpnext/multi-currency-accounting |
| ERPNext Price Lists | https://docs.frappe.io/erpnext/price-lists |
| Frappe Semgrep Rules (security lint) | https://github.com/frappe/semgrep-rules |
<!-- Projekt.md | ENDE -->
