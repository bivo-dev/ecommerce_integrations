# Contributors

This fork builds on prior work published in the Frappe forum thread that started
this effort: https://discuss.frappe.io/t/shopware-6-api-erpnext-api/85123/28

## Maintainer

- **Christian Säum** ([@csaeum](https://github.com/csaeum)) — DACH-focused rework and
  maintenance of this fork (`shopware6-dach` branch).

## Prior Work Referenced

Significant design decisions in this fork, and — where explicitly marked in code
comments (see `Projekt.md` → "Code Attribution") — ported code, draw on the
independent work of:

- **Julian ([@TubaApollo](https://github.com/TubaApollo))** — original
  `ecommerce_integrations` Shopware 6 fork (repository since deleted; preserved here
  in `reference/julian/*`) and the companion
  [`shopware6-erpnext-webhook`](https://github.com/TubaApollo/shopware6-erpnext-webhook)
  Shopware-side plugin (a separate, MIT-licensed project).
- **Marcel1 ([@DrdotHouse2106](https://github.com/DrdotHouse2106))** — an independent
  `ecommerce_integrations` Shopware 6 fork
  ([`feat/multi-channel-integrations`](https://github.com/DrdotHouse2106/ecommerce_integrations/tree/feat/multi-channel-integrations),
  preserved here in `reference/marcel/*`), currently the more extensive Shopware 6
  reference for product/variant/stock import.

Where code is ported verbatim or adapted from either fork, the specific origin commit
is cited inline (see `Projekt.md` → "Code Attribution") and, where possible, carried
over via `git cherry-pick -x` so the original commit hash stays in this repo's git
history.

## License

This project is a fork of
[`frappe/ecommerce_integrations`](https://github.com/frappe/ecommerce_integrations)
and is licensed under the **GNU General Public License v3.0** (see `LICENSE`) — the
same license as the upstream project, kept so this fork can eventually contribute
back upstream. GPLv3 is copyleft: anyone who redistributes or modifies this code must
keep copyright and license notices intact and clearly mark what they changed, and
cannot relicense it under different, more restrictive terms.
