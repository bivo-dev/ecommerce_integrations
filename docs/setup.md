## Local Environments

### Git repo (this repo)
`~/Entwicklungsumgebung/Forgejo/Frappe-Projekte/ecommerce_integrations` — see
`Projekt.md` → Git Remotes.

### ErpNext-Sync (ERPNext development instance)
`~/Entwicklungsumgebung/docker/ERPNext/erpnext-sync/` — separate from the pre-existing `erpnext-dev1` (which stays untouched for other purposes).

- Based on `frappe/frappe_docker` (main branch), `pwd.yml` quick-start compose file, currently pinned to image `frappe/erpnext:v16.32.3`
- `docker compose up -d` / `docker compose down` from that directory
- Published port: **8081** (not 8080, to avoid clashing with `erpnext-dev1` if both run at once — note: `pwd.yml`'s frontend service hardcodes `8080:8080`; `compose.override.yaml` uses the `!override` YAML tag to replace rather than add to that, otherwise both ports end up published)
- Site name: `frontend`, default login `Administrator` / `admin`
- **`ecommerce_integrations` is deployed by hand, not via `bench get-app`/`install-app`** — every code change is pushed with `docker cp` into `apps/ecommerce_integrations` on all 5 containers (`backend`, `scheduler`, `queue-short`, `queue-long`, `websocket`), followed by a restart. This works because the app's `.pth` file/dist-info and the site's `installed_apps` entry were set up once early in the project and have persisted since. **Three related gotchas, all hit in practice:**
  - Only `sites` and `logs` are named Docker volumes (`erpnext-sync_sites`, `erpnext-sync_logs`) — `apps/` and the Python venv (`env/`) are **not** persisted. Recreating a container (`docker compose up -d <service>`, not a plain `docker restart`) wipes `apps/ecommerce_integrations` and its `.pth` registration entirely on that container; a plain `docker restart` is safe and keeps the writable layer intact. If a container ever needs recreating (e.g. after a `compose.override.yaml` change), restore `apps/ecommerce_integrations`, the matching `ecommerce_integrations.pth`, and the `ecommerce_integrations-<version>.dist-info` directory from another still-running container's `env/lib/python3.14/site-packages/` first.
  - `sites/apps.txt` (on the shared `sites` volume, so identical across all 5 containers) is the bench-level app list `frappe.get_all_apps()` reads — distinct from the site's own `installed_apps` list in `site_config.json`. If `ecommerce_integrations` is missing from `apps.txt` (as it was here — likely never added since the app was never `bench get-app`-installed), Frappe's `frappe.local.module_app` mapping silently drops the `shopware6` module, surfacing as `"Modul shopware6 nicht gefunden"` on any Shopware doctype page. Was masked for most of the project by a stale Redis `app_modules` cache entry; only surfaced after a `bench clear-cache`. Fix: append `ecommerce_integrations` to `sites/apps.txt`, then `bench clear-cache` + restart.
  - Restoring only the app's own directory/`.pth`/dist-info after a container recreation (previous bullet) is **not** enough — it does not reinstall the app's declared third-party pip dependencies (`ShopifyAPI`, `boto3`, etc., from `pyproject.toml`), since those live only in the venv (`env/`), also wiped on recreate. Manifested as `ModuleNotFoundError: No module named 'shopify'` on the ERPNext home page (Frappe's boot-time sidebar loader imports every installed doctype module, including `shopify_setting.py`, not just the one being viewed) — a `.pth`-only restore is invisible on narrower tests (e.g. loading a single Shopware doctype page) because it doesn't reach the code path that needs the missing dependency. Fix: `env/bin/pip install -e apps/ecommerce_integrations` (reads `pyproject.toml`, installs everything, cleanly reinstalls the app itself too), not just a file copy.
  - The **only** fully durable fix for all three gotchas above is to stop deploying by hand — a bind-mount of `apps/ecommerce_integrations` from this git repo, or a small redeploy script, would survive any container recreation. Raised with Christian twice (after the #14→#15 incidents); he deferred a decision both times without choosing an option — **do not assume anything was decided**, revisit only if he brings it up again.
- The `erpnext-sync` stack's `backend` service pins the Shopware DDEV network's colliding `db` hostname via `extra_hosts` in `compose.override.yaml` (`db:172.25.0.3`, the erpnext-sync `db` container's own bridge IP) — needed only while `backend` is temporarily joined to `ddev-sw6-erpnext_default` for live testing (see `docs/stolperfallen.md`). Durable across restarts, unlike the manual `/etc/hosts` pin used before this existed; update the IP if the stack is ever fully recreated (`docker compose down && up`), since it isn't pinned via Docker IPAM.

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

# First `bench install-app` test (2026-08-22)

Documents the first successful install of `ecommerce_integrations` (`shopware6-dach`
branch) into a real Frappe/ERPNext v16 bench, per issue #3. Two real errors were hit
along the way — both are documented below since they'll resurface for anyone else
installing this app on a current Frappe v16 image.

## Environment

- **Bench:** `ErpNext-Sync` (`~/Entwicklungsumgebung/docker/ERPNext/erpnext-sync/`),
  `frappe_docker` (`pwd.yml`), image `frappe/erpnext:v16.32.3`, bench version 5.31.0,
  Python 3.14.2.
- **Site:** `frontend` (default site created by the stack's `create-site` service).
- **App source:** local `shopware6-dach` checkout, commit `90cada6`, copied into the
  running `erpnext-sync-backend-1` container (see "How the app got into the bench"
  below) — not pulled from a git remote inside the container.

## How the app got into the bench

The bench's `apps/` directory is baked into the `frappe/erpnext` image itself, not a
volume — there's no way to reach it from the host except through the container. Since
this app isn't published anywhere the container can freely clone from, the local
checkout was copied in and registered via `bench get-app`'s local-filesystem support:

```bash
docker cp ~/Entwicklungsumgebung/Forgejo/Frappe-Projekte/ecommerce_integrations \
  erpnext-sync-backend-1:/tmp/ecommerce_integrations_src

docker exec erpnext-sync-backend-1 bash -c "
  cd /home/frappe/frappe-bench &&
  bench get-app --branch shopware6-dach --skip-assets /tmp/ecommerce_integrations_src
"
```

`bench get-app` explicitly supports a filesystem path instead of a git URL ("Clone an
app from the internet or filesystem" per `--help`), does a local `git clone` from that
path into `apps/ecommerce_integrations`, and pip-installs it (`uv pip install -e ...`).
`--skip-assets` because `shopware6` has no JS/CSS assets yet.

This installation lives entirely in the container's writable layer. It is **not
persistent** — a `docker compose down`/`up` after pulling a fresh `frappe/erpnext`
image (per the Daily Sync Policy in `Projekt.md`) recreates the container from the
image and loses everything under `apps/`, since only `sites/` and `logs/` are real
volumes (see `pwd.yml`). Re-running the steps in this doc reproduces it; a genuinely
persistent setup would mean building a custom image with `apps.json` — out of scope
here, tracked as a future decision, not part of issue #2/#3.

### Pitfall discovered 2026-08-22: every Python container needs this, not just `backend`

`pwd.yml` runs **five separate containers** from the same `frappe/erpnext` image, each
with its own independent writable layer: `backend`, `scheduler`, `queue-short`,
`queue-long`, `websocket`. `sites/` is a shared volume (so `sites/apps.txt` correctly
lists `ecommerce_integrations` everywhere), but `apps/` and the Python venv
(`env/lib/.../site-packages`) are **not** — they only exist in whichever container
actually ran `bench get-app` / `pip install -e`.

Symptom: after installing (or updating) the app only in `backend`, the other four
containers crash-loop on every restart with:

```
ModuleNotFoundError: No module named 'ecommerce_integrations'
```

`scheduler` is the most visible victim (it restarts every minute trying to enqueue
scheduled jobs), but `queue-short`/`queue-long`/`websocket` are silently broken too —
background jobs and realtime updates just don't run, with no obvious error until you
check `docker ps` restart counts or `docker logs`. `frontend` is unaffected (nginx,
doesn't import Python app code).

**Fix — repeat for all four worker containers whenever `apps/ecommerce_integrations`
changes** (new files, or a `pyproject.toml` dependency change):

```bash
for c in erpnext-sync-scheduler-1 erpnext-sync-queue-short-1 \
         erpnext-sync-queue-long-1 erpnext-sync-websocket-1; do
  docker cp erpnext-sync-backend-1:/home/frappe/frappe-bench/apps/ecommerce_integrations - \
    | docker cp - "$c":/home/frappe/frappe-bench/apps/
  docker exec "$c" bash -c "cd /home/frappe/frappe-bench && env/bin/pip install -e apps/ecommerce_integrations"
  docker restart "$c"
done
```

Verify with `docker inspect <container> --format '{{.RestartCount}}'` staying at `0`
after the restart, and `docker exec <container> env/bin/python -c "import
ecommerce_integrations"` succeeding.

## The actual install — two errors along the way

### Attempt 1: `Error: No module named 'cgi'`

```bash
docker exec -it erpnext-sync-backend-1 bash -c "
  cd /home/frappe/frappe-bench && bench --site frontend install-app ecommerce_integrations
"
```

Failed partway through DocType sync:

```
Updating DocTypes for ecommerce_integrations: [=====                                   ] 13%
An error occurred while installing ecommerce_integrations: Module import failed for
Shopify Setting, the DocType you're trying to open might be deleted.
Error: No module named 'cgi'
```

**Root cause:** the `cgi` module was removed from the Python standard library in
3.13. The image runs Python 3.14.2, and our pinned `ShopifyAPI==12.4.0` still imports
`cgi` internally (`shopify/collection.py`). Not a shopware6 problem — it hits any
install of this app on a current Python.

**Fix:** Frappe's own upstream already solved this — commit `feb5d76` ("build: support
Python 3.14", on `upstream/version-16` and `upstream/develop`) bumps the pin to
`ShopifyAPI==12.7.0`. Cherry-picked onto `shopware6-dach` as `90cada6` (kept our own
newer `boto3~=1.34.143` pin, which that commit doesn't touch). Then, inside the
container:

```bash
# refresh the copied source, pull the fix into the already-cloned app dir
docker cp ~/Entwicklungsumgebung/Forgejo/Frappe-Projekte/ecommerce_integrations \
  erpnext-sync-backend-1:/tmp/ecommerce_integrations_src
docker exec erpnext-sync-backend-1 bash -c "
  cd /home/frappe/frappe-bench/apps/ecommerce_integrations &&
  git pull upstream shopware6-dach
"

# actually install the fixed ShopifyAPI version
docker exec erpnext-sync-backend-1 bash -c "
  uv pip install --quiet -e /home/frappe/frappe-bench/apps/ecommerce_integrations \
    --python /home/frappe/frappe-bench/env/bin/python
"
```

Verified directly before retrying: `python -c \"import shopify.collection\"` — no error.

### Attempt 2: `Duplicate entry 'Ecommerce Integrations' for key 'PRIMARY'`

Retried the same `bench --site frontend install-app ecommerce_integrations` command.
Got past DocType sync this time, but failed on the next step:

```
An error occurred while installing ecommerce_integrations: ('Module Def',
'Ecommerce Integrations', IntegrityError(1062, "Duplicate entry 'Ecommerce
Integrations' for key 'PRIMARY'"))
```

**Root cause:** Frappe's `install_app` creates all "Module Def" records
(`add_module_defs`) *before* syncing DocTypes. On attempt 1, that step had already
succeeded — all six Module Defs (`Ecommerce Integrations`, `shopify`, `Zenoti`,
`unicommerce`, `Amazon`, `shopware6`) were committed to the DB — and only the later
DocType sync failed on the `cgi` error. Since Frappe doesn't roll that back, attempt 2
tried to insert the same Module Defs again.

**Fix:** `bench install-app` has a `--force` flag that maps directly to
`ignore_if_duplicate` in `add_module_defs` — the built-in recovery path for exactly
this situation, not a workaround:

```bash
docker exec -it erpnext-sync-backend-1 bash -c "
  cd /home/frappe/frappe-bench && bench --site frontend install-app ecommerce_integrations --force
"
```

### Result

```
App erpnext already installed

Installing ecommerce_integrations...
Updating DocTypes for ecommerce_integrations: [========================================] 100%
Creating Workspace Sidebars
Creating Desktop Icons
Updating Dashboard for ecommerce_integrations
```

## Verification

```bash
$ bench --site frontend list-apps
frappe                 16.31.0 UNVERSIONED
erpnext                16.32.3 UNVERSIONED
ecommerce_integrations 1.20.3  shopware6-dach

$ bench --site frontend mariadb -e "SELECT name, app_name FROM \`tabModule Def\` WHERE app_name='ecommerce_integrations';"
name                     app_name
Amazon                   ecommerce_integrations
Ecommerce Integrations   ecommerce_integrations
shopify                  ecommerce_integrations
shopware6                ecommerce_integrations
unicommerce              ecommerce_integrations
Zenoti                   ecommerce_integrations
```

`shopware6` Module Def exists — the app installs cleanly on Frappe/ERPNext v16 with
the two fixes above applied.
