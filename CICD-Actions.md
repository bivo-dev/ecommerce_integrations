<!-- CICD-Actions.md - ecommerce_integrations - START -->
# CI/CD – ecommerce_integrations (DACH-Fork)

Self-hosted Forgejo, möglichst ohne externe Actions (Runner-Abhängigkeiten gering halten).
Pipeline nur als echtes Gate – kein Job-Theater. Die Pipeline gilt nur für den Entwicklungs-Branch `shopware6-dach`
(dort liegt `.forgejo/workflows/ci.yml`). `main` und `develop` sind Kopien von `frappe/ecommerce_integrations` und werden nicht verändert.

## Pipeline (`.forgejo/workflows/ci.yml`)

Läuft bei jedem Push und bei Pull Requests auf `shopware6-dach`. Checkout per `git clone` (kein `uses:`).

- **`lint`:** Ruff (Linter und Formatter, Konfiguration in `pyproject.toml`) **nur für `ecommerce_integrations/shopware6`**, dazu Syntax von JSON, TOML und YAML. Die Upstream-Module (`shopify`, `unicommerce`, `amazon_sp_api`, …) werden bewusst nicht geprüft und nicht umformatiert, damit der Abgleich mit Frappe keine Konflikte erzeugt.
- **`abhaengigkeiten`:** `pip-audit` für die `dependencies` aus `pyproject.toml`. `frappe` und `erpnext` kommen vom Bench und stehen dort nicht drin.
- **`sicherheit`:** Gitleaks (komplette Historie des Branches), Trivy (Schwachstellen, Fehlkonfiguration, Secrets) und Semgrep mit festen Versionen und Prüfsummen.

Es gibt bewusst **keinen Test-Job**: Die Tests brauchen einen kompletten Frappe-Bench mit ERPNext und Datenbank. Sie laufen von Hand in der lokalen Testumgebung (siehe `docs/setup.md`).

### Ausnahmen bei den Sicherheits-Werkzeugen

- **Gitleaks:** Die Historie stammt zum Teil von Upstream. `.gitleaksignore` enthält 22 exakte Fingerprints (Feldnamen in DocType-JSONs und Dummy-Werte in Upstream-Tests), keine Regel und kein Verzeichnis ist abgeschaltet. Neue Funde in eigenen Commits lassen die Pipeline rot werden.
- **Semgrep:** `# nosemgrep: <Regel-ID>` mit Begründung direkt davor (aktuell eine Stelle: MD5 als reiner Änderungs-Fingerprint für Bilder in `shopware6/api/image.py`). `.semgrepignore` stammt von Upstream.

## GitHub (zweite Prüfstufe)

Auf `shopware6-dach` ersetzt `.github/workflows/release.yml` die Upstream-Workflows. Er läuft nur bei Release-Tags `vJJJJ-MM-X` (CodeQL für Actions, JavaScript/TypeScript und Python, nur bei öffentlichem Repo). `.github/dependabot.yml` meldet neue Versionen für pip und die Actions. Dependabot-PRs sind nur Hinweise, Updates setzt du auf Forgejo um (der Push-Mirror löscht GitHub-Branches).

Auf `main` und `develop` bleiben die Upstream-Workflows. Der Workflow „Generate Semantic Release“ läuft bei jedem Push auf `main` und ist nur für das Frappe-Repo gedacht: Im Fork unter *Actions* deaktivieren (*Disable workflow*).

## Secrets / Variablen

Keine eigenen nötig. `secrets.GITHUB_TOKEN` stellt Forgejo automatisch bereit (Checkout).

## Hinweis

Vor jedem Push die Jobs lokal 1:1 nachstellen (gleiches Image, feste Versionen, Klon nur mit dem Branch) – nicht „blind" pushen und testen. Gitleaks scannt alle Branches, die im Klon vorhanden sind. In der Pipeline wird nur `shopware6-dach` ausgecheckt, daher bei der lokalen Probe mit `git clone --single-branch` arbeiten. Scheitert im Job `sicherheit` der Download der Werkzeuge per `curl: (28)`, ist das ein Netzwerkproblem: Lauf neu starten, nichts am Code ändern.
<!-- CICD-Actions.md - ecommerce_integrations - ENDE -->
