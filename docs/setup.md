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
