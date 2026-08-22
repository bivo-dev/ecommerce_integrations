# Reference Code & Sync Policy

Full detail behind the short pointer in `Projekt.md` → "Reference Code & Sync
Policy": how code adapted from Julian's (TubaApollo) and Marcel1's
(DrdotHouse2106) forks is reviewed and attributed, and how this fork stays in
sync with `frappe/ecommerce_integrations` upstream.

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

## Reference Code

### Marcel1's Fork (DrdotHouse2106) — check this first for Shopware6 work

Branch: `reference/marcel/feat/multi-channel-integrations`

Marcel and Julian's branches share a common ancestor but then diverged independently — Marcel did **not** build on Julian's later work. For Shopware6-specific functionality, Marcel's branch is currently the more extensive reference: full product catalogue import, variant import, delta stock sync, custom-field mapping, category/SEO import, unified customer numbers, Grundpreis (unit price) handling.

```bash
git log reference/marcel/feat/multi-channel-integrations --oneline
```

### Julian's Fork (TubaApollo)

Branch: `reference/julian/feat/multi-channel-integrations` (also: `reference/julian/develop`, `reference/julian/main`, and several `reference/julian/feat/*` topic branches — see `Projekt.md` → Repository Structure)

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
whitelisted `webhook_handler()` function on our side. #27 ultimately chose pure
polling instead (see `docs/architecture.md#issue-27`) — kept here as the design
reference that decision was weighed against.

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
