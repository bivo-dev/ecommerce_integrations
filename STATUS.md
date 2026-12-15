---
name: ecommerce_integrations-status
description: "Repo ist auf das neue Forgejo umgezogen, CI nach Standard auf shopware6-dach; offen sind fünf Issues und die Frage nach dem Release-Tag-Schema"
updated: 2026-12-15
---

## Aktueller Stand — 2026-12-15

**Aktives Issue:** keines festgelegt. Offen sind #33 (Musterbestellungen), #34 (Upstream-Bug `_("Individual")`), #35 (E-Mail bei fehlgeschlagenem Bestellimport), #37 (Technische Eigenschaften) und #38 (`boto3`-Pin, extern gemeldet).
**Nächster Schritt:** Christian wählt das nächste Issue. Davor die Tests des Moduls `shopware6` einmal in der lokalen Testumgebung laufen lassen, weil die Pipeline sie nicht ausführt.
**Blocker / Offene Fragen:** Release-Tag-Schema für diesen Fork (siehe unten).
**Stolperfallen:** Der Mirror nach GitHub überträgt alle Branches, auch `reference/*`. Auf `main` und `develop` darf nie committet werden.

## Offene Themen

### Release-Tag-Schema

Die Tags aus `git.md` (`vJJJJ-MM-X`) sollen „nur auf `main`" gesetzt werden. Hier ist `main` aber eine Kopie von Frappe, entwickelt wird auf `shopware6-dach`. Die 66 vorhandenen Tags sind Upstream-Tags (`v1.x`, `v16.0.0`).

**Warum:** Ein Tag auf Frappes `main` wäre falsch, ein eigenes Schema neben den Upstream-Tags muss bewusst gewählt werden.
**Anwenden:** Bis zur Entscheidung keinen Tag setzen. Der GitHub-Workflow `release.yml` läuft erst bei einem solchen Tag.

### Beitrag an frappe/ecommerce_integrations

Ziel laut `Projekt.md` ist ein späterer Pull Request an Frappe, sobald der Stand stabil ist.

**Warum:** Die Historie der 105 eigenen Commits wurde deshalb vollständig erhalten (keine frische Historie).
**Anwenden:** Die CI-Dateien (`.forgejo/`, `.github/`, `.gitleaksignore`, `CICD-Actions.md`, `STATUS.md`) gehören nicht in einen PR an Frappe. Eigene Änderungen als kleine, atomare Commits mit Conventional Commits halten.

### Upstream-Workflows im Fork

`release.yml` („Generate Semantic Release") bleibt auf `main` und `develop` erhalten und läuft dort bei jedem Push auf `main`.

**Warum:** `main` und `develop` sollen unverändert Frappes Stand spiegeln.
**Anwenden:** Den Workflow im GitHub-Fork unter *Actions* deaktivieren (nur Christian kann das).

## Streng beachten (prüft kein Test)

- Entwickelt wird nur auf `shopware6-dach`. Nie direkt auf `main` oder `develop`.
- `reference/julian/*` und `reference/marcel/*` sind nur lesbar, nur Cherry-Pick mit Herkunftskommentar (GPL v3), nie komplett mergen.
- Lint und Formatierung gelten nur für `ecommerce_integrations/shopware6`. Upstream-Module nicht umformatieren.
- Ändert sich der Code, die Tests von Hand in der lokalen Testumgebung laufen lassen: Die Pipeline hat keinen Test-Job.
- Keine Zugangsdaten, Hostnamen oder Server-Zugangswege in dieses Repo schreiben. Es ist öffentlich.
