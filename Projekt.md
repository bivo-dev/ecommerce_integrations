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

Full list (grows with every new API behavior that surprises us) in
[`docs/stolperfallen.md`](docs/stolperfallen.md) — e.g. the `Accept:
application/json` requirement on collection endpoints, `isSystemDefault` being
unfilterable, `POST /api/product`'s required-fields set.

---

## Architecture Decisions

- **ERPNext is the leading system** — product data, pricing, and stock are managed in ERPNext and pushed to Shopware. Never the other way around.
- **One-directional sync (for now)** — orders flow from Shopware into ERPNext as Sales Orders. Everything else is one-directional (ERPNext → Shopware). Two-way sync is a future goal once the core integration is stable.
- **ZUGFeRD/XRechnung** — handled by `alyf-de/eu_einvoice`. Do not build this yourself.
- **Multi-currency** — CHF price lists are managed separately in ERPNext. Do not mix EUR and CHF logic.
- **One storefront record per country per account, with a domains/languages child table** — `Shopware Storefront` + `Shopware Storefront Domain` (#7), mirroring Shopware's Sales Channel/Sales Channel Domain model directly; neither reference fork has a real domain/language model. Full reasoning: [docs/architecture.md#issue-7](docs/architecture.md#issue-7-storefront-and-domain-model).
- **Currency propagation to Shopware is unsolved upstream too** — both reference forks hardcode `"EUR"` when pushing prices to Shopware's API, with no real link between a sales channel's currency and the `currencyId` sent. Relevant once #18 (push prices per storefront/price list) is tackled — do not assume the reference code has this solved.
- **Storefront/Price List currency consistency is validated, unlike either reference fork** — `Shopware Storefront.validate()` (#9) throws if `price_list.currency` doesn't match the storefront's own `currency`; no prior art in either fork. Full reasoning: [docs/architecture.md#issue-9](docs/architecture.md#issue-9-storefront-and-price-list-currency-validation).
- **Warehouse is a direct per-storefront field, deliberately diverging from Julian's dead-code `Shopware Warehouse Mapping`** (#10). Full reasoning: [docs/architecture.md#issue-10](docs/architecture.md#issue-10-warehouse-per-storefront).
- **Shopware Language ID is stored per domain row, not per storefront** (#11) — `Shopware Storefront Domain.shopware_language_id`. Full reasoning: [docs/architecture.md#issue-11](docs/architecture.md#issue-11-shopware-language-id-per-domain).
- **Category import uses `POST /api/search/category` with pagination, `shopware_category_id` Custom Field on `Item Group` for dedup, and `rebuild_tree()` after bulk import** (#12). Full reasoning: [docs/architecture.md#issue-12](docs/architecture.md#issue-12-category-import).
- **Product import dedups on `item_code == productNumber` directly, resolves category from #12's already-imported Item Groups, falls back to `"All Item Groups"`** (#13). Full reasoning: [docs/architecture.md#issue-13](docs/architecture.md#issue-13-product-import).
- **Variant import uses ERPNext's native `has_variants`/`variant_of`/`attributes` mechanism directly, fetches variant children embedded via the `children` association, dedups Item Attributes by name with collision-safe abbreviation generation (`_generate_abbr()`)** (#14). Full reasoning: [docs/architecture.md#issue-14](docs/architecture.md#issue-14-variant-import).
- **Reconciling pre-existing ERPNext Items reuses #13/#14's `list_products()` for an in-memory SKU lookup, links via the `shopware_product_id`/`shopware_variant_id` Custom Fields, touches no other Item field** (#15). **Milestone 4 complete** (#12-#15 closed). Full reasoning: [docs/architecture.md#issue-15](docs/architecture.md#issue-15-reconcile-existing-items).
- **Pushing ERPNext Items to Shopware uses `POST`/`PATCH /api/product`, client-generated UUIDs for new IDs (Shopware returns `204 No Content` on create), create-vs-update via the `shopware_product_id` Custom Field, placeholder tax/price/stock on create only (real values are #18's scope), targets only simple Items — templates/variants are #19** (#16, first issue of Milestone 5, direction reverses to ERPNext → Shopware). Full reasoning: [docs/architecture.md#issue-16](docs/architecture.md#issue-16-push-items-to-shopware).
- **The issue-specified endpoint `PATCH /api/product/{id}/translations/{languageId}` doesn't work — its `languageId` is silently ignored on write — so translations are pushed via `PATCH /api/product/{id}` with a nested `translations` object keyed by all configured language UUIDs in one call per item; two new Custom Fields `meta_title`/`meta_description` on `Item`** (#17). Full reasoning: [docs/architecture.md#issue-17](docs/architecture.md#issue-17-push-item-translations-per-storefront-language).
- **Real prices and tax replace #16's placeholders: one `PATCH /api/product/{id}` per item with a `price` array (one entry per storefront currency) and the real `taxId` resolved from the item's Item Tax Template; `gross` is the ERPNext price list rate as-is (gross/B2C by user decision), `net` is computed unrounded (`gross / (1 + tax_rate/100)`, no 2-decimal rounding) — live-confirmed identical to what the Shopware Administration itself computes; `linked: true` does not trigger any server-side computation, both values are always mandatory** (#18). Known limitation: two same-currency storefronts with different prices for the same item can't be represented in a flat price array — detected and reported as `failed` instead of guessed. Full reasoning: [docs/architecture.md#issue-18](docs/architecture.md#issue-18-push-item-prices-and-tax-per-storefront).
- **Template Items and their variant children are pushed as a Shopware parent product (`configuratorSettings`) plus variant products (`parentId`/`options`), built directly in `shopware6/api/product.py`; property-group/option dedup is a pure live search, no new Custom Field/DocType; `price.py`/`translation.py`'s item filter is broadened so "Push Prices"/"Push Descriptions" cover variants too** (#19, closes Milestone 5). Two live-discovered fixes: a genuine Shopware bug where re-linking an already-linked configurator option on update fails with a `500` FK violation (fixed by deleting existing settings before re-PATCHing, parent-only — see [docs/stolperfallen.md](docs/stolperfallen.md)), and a bug in the filter-broadening itself where variant Items' Shopware id (stored under `shopware_variant_id`, not `shopware_product_id`) wasn't being resolved. Full reasoning: [docs/architecture.md#issue-19](docs/architecture.md#issue-19-push-variants).
- **Real stock replaces #16/#19's placeholder via a new `shopware6/api/stock.py`, one `PATCH /api/product/{id}` per item, `Bin.actual_qty` read from the item's active Storefronts' configured warehouse, negative stock clamped to 0** (#20, first issue of Milestone 6). Since Shopware only stores a single global `stock` value per product (confirmed against the official Stock-API ADR) but our `Shopware Storefront.warehouse` is per storefront (#10), an item whose active storefronts resolve to more than one distinct warehouse is reported as `failed` rather than guessed/summed — same principle as #18's price conflict; the issue's own title ("... (1 Warehouse) ...") confirms multi-warehouse aggregation is intentionally out of scope. Full reasoning: [docs/architecture.md#issue-20](docs/architecture.md#issue-20-push-item-stock).
- **Ein neuer `shopware6/sync/stock.py` wrappt #20s `push_stock()` in einen dünnen, pro-Account-Scheduler-Job (`scheduler_events["hourly"]` in `hooks.py`), iteriert alle aktiven `Shopware Account`-Dokumente statt einer globalen Setting, fängt nur `ShopwareAuthError` ab (die einzige Exception, die `push_stock()` je durchlässt)** (#21). Full reasoning: [docs/architecture.md#issue-21](docs/architecture.md#issue-21-hourly-scheduled-stock-sync).
- **Zwei neue Custom Fields (`shopware_stock_synced_qty`/`_on`) lassen `push_stock()` unveränderte Bestände überspringen, gesteuert über einen neuen Pflicht-Parameter `full_sync: bool` (kein Default) — der Scheduler-Job (#21) läuft delta, der manuelle "Push Stock"-Button bleibt Vollsync** (#22, schließt Milestone 6 ab). Live entdeckter Bug dabei: ein Int-Custom-Field defaultet in Frappe auf `0`, nicht `NULL` — als "nie synchronisiert"-Erkennung stattdessen das `Datetime`-Feld genutzt, das korrekt `None` bleibt. Full reasoning: [docs/architecture.md#issue-22](docs/architecture.md#issue-22-delta-stock-sync).
- **Neuer DocType `Shopware Tax Mapping` (Storefront + Steuersatz → ERPNext-Konto, kein Tax Template, kein Kundentyp-Feld)** (#23, erstes Issue von Milestone 7) — bewusst gegenüber dem ursprünglichen Issue-Text verschlankt: Shopware-Bestellungen liefern Steuerbetrag und B2B/B2C (`taxStatus`) bereits fertig, ERPNext muss nur noch wissen, auf welches Konto pro Storefront+Satz gebucht wird. Geprüft gegen `alyf-de/erpnext_germany`, `erpnext_datev`, `eu_einvoice` — keine der drei Apps deckt dieses Storefront-zu-Konto-Mapping ab, kein Duplikat. Full reasoning: [docs/architecture.md#issue-23](docs/architecture.md#issue-23-tax-mapping-doctype).
- **#24 ("DACH-Steuerregeln") ohne neuen Code geschlossen** — #23s freies `tax_rate`-Feld deckt jeden Satz bereits ab, kein hartcodiertes `utils/tax.py` nötig. DE ist bereits über ERPNext-Cores eigenes SKR04-Kontenrahmen-Template vollständig abgedeckt (nicht über ein ALYF-Bundle); für AT/CH existiert weder in ERPNext-Core noch bei ALYF ein brauchbares Kontenrahmen-Template — Konten müssen einmalig manuell in der jeweiligen Company angelegt werden (bewusst nicht von unserer App automatisiert, wie schon bei #16-#22). Der im Issue-Text genannte Schweizer Satz (7,7%) ist seit 1.1.2024 veraltet (aktuell 8,1%/2,6%) — bestätigt, dass hartcodierte Sätze grundsätzlich vermieden werden sollten. Full reasoning: [docs/architecture.md#issue-24](docs/architecture.md#issue-24-dach-tax-rules--closed-without-new-code).
- **`shopware6/utils/tax.py` (`determine_customer_tax_treatment()`) erkennt B2C/B2B und grenzüberschreitendes EU-Reverse-Charge aus dem Bestell-Snapshot (`orderCustomer.company`/`vatIds` + Liefer-/Herkunftsland), reines Entscheidungsmodul ohne Seiteneffekte, angewendet erst in #30** (#25). Neues optionales Feld `eu_b2b_tax_template` auf `Shopware Storefront` referenziert ein bestehendes Tax-Template statt selbst Text zu erzeugen — `erpnext_germany`s automatischer Hinweistext (aktuell nicht installiert) greift dadurch transparent, sobald die App später installiert wird, ohne Code-Änderung hier. Julians/Marcels eigene Reverse-Charge-Felder sind toter Code (angelegt, nirgends genutzt) — bewusst nicht übernommen. Nebenbei einen echten, unabhängigen Bug gefunden und behoben: das `warehouse`-Feld auf `Shopware Storefront` war in der DocType-Metadaten-DB verschwunden (Daten/Spalte unberührt) — siehe `docs/stolperfallen.md`. Full reasoning: [docs/architecture.md#issue-25](docs/architecture.md#issue-25-b2bb2c-detection-and-eu-cross-border-reverse-charge).
- **#26 (letztes Issue von Milestone 7, schließt es ab) behebt eine echte Bug-Lücke in #25**: `determine_customer_tax_treatment()` prüfte bisher nur das Lieferland gegen die EU-Liste, nicht das Herkunftsland (Company-Land des Storefronts) — ein Nicht-EU-Storefront (z. B. Schweiz) hätte bei einem deutschen B2B-Kunden mit gültiger USt-IdNr. fälschlich `reverse_charge=True` geliefert, obwohl Reverse Charge (Art. 138 MwStSystRL) nur zwischen zwei EU-Mitgliedstaaten gilt. Fix: zusätzliche Bedingung `origin_country in EU_COUNTRY_CODES`, bewusst generisch statt CH-spezifisch. Alles andere aus dem Issue-Text war bereits durch #23/#25 abgedeckt (CH-MWST unabhängig vom Kundentyp, keine OSS-Regelung implementiert). Zusätzlich ein Hinweistext (`description`) auf `Shopware Tax Mapping`, dass Nicht-EU-Storefronts nie Reverse-Charge/OSS auslösen. Live verifiziert: alle 4 #25-Testfälle unverändert, neuer CH-Herkunfts-Fall liefert jetzt korrekt `reverse_charge=False`. Full reasoning: [docs/architecture.md#issue-26](docs/architecture.md#issue-26-switzerland-as-a-third-country--closing-the-missing-origin-country-check).
- **#27 (erstes Issue von Milestone 8, legt die Sync-Architektur fest) importiert Shopware-Bestellungen per reinem Polling** — bewusste Nutzer-Entscheidung gegen Marcels bereits validiertes Hybrid-Muster (Webhook + Scheduler-Fallback) und gegen diesen Repos eigenen, rein webhook-getriebenen Shopify-Connector (eine Shopify-Plattform-Eigenheit, keine Frappe/ERPNext-Präferenz): Polling bleibt näher am Frappe/ERPNext-Standardmuster (`scheduler_events`, wie schon #21/#22), braucht keine zusätzliche Komponente (Julians separates Webhook-Plugin) und ist von den drei Optionen am robustesten (idempotent, selbstheilend). `Sales Order.customer`/`.company` sind Pflichtfelder, aber Kundenanlage ist #28s und Storefront-Härtung #29s Scope — gelöst über das etablierte "fail loud, nie raten"-Prinzip: #27 importiert nur Bestellungen mit eindeutig auflösbarer Storefront (über die bereits bestehende `Shopware Storefront`, #7) und eindeutig auflösbarem, bereits existierendem Kunden (E-Mail-Abgleich, keine Neuanlage) — alles andere wird übersprungen und geloggt. Neues `Shopware Account.auto_submit_orders`-Feld (Default aus, Nutzerentscheidung) steuert pro Account, ob importierte Sales Orders automatisch eingereicht werden oder als Entwurf stehen bleiben. Live-Fund dabei: Shopwares Musterbestellungs-Feature erzeugt Positionen mit `type: "product"` (nicht unterscheidbar über den Typ), aber `payload.isSample: true` und Preis 0 — als neues, noch nicht eingeplantes Issue #33 festgehalten statt inline entschieden. Full reasoning: [docs/architecture.md#issue-27](docs/architecture.md#issue-27-import-shopware-orders-as-sales-orders--pure-polling).
- **#28 (zweites Issue von Milestone 8) ersetzt #27s E-Mail-only-Lookup durch echte Kundenanlage über die bereits im Repo vorhandene geteilte Basisklasse `EcommerceCustomer` (`controllers/customer.py`), die auch der bestehende Shopify-Connector nutzt** — kein neuer Mechanismus, `shopware6/customer.py:ShopwareCustomer` ist nur eine dünne Unterklasse. Auflösung: `shopware_customer_id` (Custom Field) → E-Mail-Abgleich (mit Nachtragen der ID auf Treffer, keine Dublette) → Neuanlage inkl. Billing-/(bei Abweichung) Shipping-Address und Contact. `customer_type`/`tax_id` wiederverwendet #25s `determine_customer_tax_treatment()`. Zwei echte Bugs live gefunden und behoben: (1) `get_root_of("Customer Group")` liefert immer einen Gruppen-Knoten, den ERPNext-Core ablehnt — jetzt fail-loud, `Selling Settings.customer_group` muss auf eine echte Blattgruppe konfiguriert sein; (2) Upstream-Bug in `EcommerceCustomer.sync_customer()` (`_("Individual")` übersetzt den Wert vor dem Speichern, bricht auf deutschsprachigen Sites) — betrifft auch Shopify, daher **nicht** in der geteilten Basisklasse gefixt (kein PR an Frappe geplant, bis wir vollständig geprüft haben), stattdessen Issue [#34](https://git.web-seo-consulting.eu/Frappe-Projekte/ecommerce_integrations/issues/34) + Upstream-Issue [frappe/ecommerce_integrations#465](https://github.com/frappe/ecommerce_integrations/issues/465) und ein lokaler Override in `shopware6/customer.py`, bis der Fix übernommen ist. Zusätzlich ein eigener Bug gefunden: ERPNext legt beim Speichern eines Customers mit gesetzter `email_id` automatisch selbst einen Contact an (`Customer.on_update() → create_primary_contact()`) — führte zu doppelten Contacts, behoben durch bewusstes Nicht-Setzen von `Customer.email_id` (die eigene E-Mail-Dedup-Logik liest ohnehin die `Contact Email`-Tabelle). Full reasoning: [docs/architecture.md#issue-28](docs/architecture.md#issue-28-automatically-create-erpnext-customers-from-shopware-orders).
- **#29 ("Storefront-Zuordnung pro Bestellung") ohne neuen Code geschlossen** — wie schon #24: alle fünf Punkte aus dem Issue-Text waren bereits als notwendige Folge von #27 umgesetzt und in #28s Live-Test erneut mitgeprüft (Sales-Channel-ID auslesen, Storefront-Mapping, Company/Preisliste/Warehouse übernehmen, Sales Order dem richtigen Mandanten zuweisen, unbekanntes Storefront → Error Log + Skip — alles im Code von `order.py` bestätigt, nicht nur behauptet). Marcels Fork geprüft: sein `Shopware Setting.sales_channels` löst Multi-Channel-Branding bei einer Company, nicht unser Multi-Company-pro-Storefront-Modell (#7) — nichts zu übernehmen. Full reasoning: [docs/architecture.md#issue-29](docs/architecture.md#issue-29-per-order-storefront-assignment--closed-without-new-code).
- **#30 (letztes Issue von Milestone 8, schließt es ab) verdrahtet `Shopware Tax Mapping` (#23) und `determine_customer_tax_treatment()` (#25/#26) in `_create_sales_order()` (#27)** — bewusst abweichend vom Issue-Text kein drittes Kundentyp-Feld auf `Shopware Tax Mapping`: `reverse_charge=True` wendet das konfigurierte `eu_b2b_tax_template` an, sonst wird pro tatsächlich auf der Bestellung vorhandenem Steuersatz (`order.price.calculatedTaxes`, von Shopware bereits über alle Positionen+Versand aggregiert) gegen `Shopware Tax Mapping` nachgeschlagen — `charge_type="Actual"` mit Shopwares eigenem Betrag statt einer ERPNext-Neuberechnung, da ERPNexts eigene SKR04-Templates ohnehin auf Item Tax Templates angewiesen sind (nicht gebaut, nicht angefragt). Fehlendes Mapping für einen vorhandenen Satz überspringt die ganze Bestellung (`skipped_no_tax_mapping`), nie geraten. Dabei ein echter, bisher unentdeckter Bug in #23s eigenem DocType gefunden und behoben: `autoname: "format:..."` mit einem Float-Feld (`tax_rate`) wird von Frappes Naming-Engine stillschweigend verschluckt (Float fehlt in `NAMING_SERIES_PART_TYPES`) — auf `autoname: "hash"` umgestellt. Full reasoning: [docs/architecture.md#issue-30](docs/architecture.md#issue-30-apply-tax-mapping-during-order-import).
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
`~/Entwicklungsumgebung/docker/ERPNext/erpnext-sync/` — separate from the pre-existing `erpnext-dev1` (which stays untouched for other purposes). `frappe/frappe_docker` (`pwd.yml`), currently pinned to `frappe/erpnext:v16.32.3`, port **8081**, site `frontend` / `Administrator` / `admin`. `docker compose up -d` / `down` from that directory.

`ecommerce_integrations` is deployed by hand (`docker cp` into all 5 containers + restart), not via `bench get-app` — three related deployment gotchas (apps.txt, lost pip deps on recreate, `extra_hosts` db-hostname pin) and the still-open "should this be made durable" question: see [docs/setup.md](docs/setup.md).

### Shopware 6 (DDEV)
`~/Entwicklungsumgebung/ddev/sw6-erpnext/` — built 2026-08-21, Shopware 6.7 (always latest, no fixed pin), PHP 8.4/MariaDB 11.8. Not a git repo — pure DDEV test instance. Seeded from a real (non-anonymized) dump of Christian's own live shop — dump-import procedure, storefront-domain-rewrite table, post-import steps, and the known AT/CH/International storefront-theme limitation: see [docs/setup.md](docs/setup.md).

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
