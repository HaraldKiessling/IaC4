# Konzept: #194 – TS-Token in Workflow-Logs korrekt maskieren

**Stand:** 2026-12-03 · **Status:** Konzept zur Review/Freigabe · **Scope:** #194 (Log-Maskierung)
**Nicht Scope:** Rotation von OAuth-Client/API-Key, Reparatur von `TAILSCALE_API_KEY` (#133) und `GH_TOKEN`

---

## 1. Bestätigung der Annahme

**Ja, für #194 ist keine Rotation erforderlich.**

- Das in den Logs sichtbare `TS_TOKEN` ist ein **OAuth-Access-Token** aus dem
  Client-Credentials-Flow. Tailscale-Doku [V]: Es läuft **nach 1 Stunde** ab
  (<https://tailscale.com/docs/features/oauth-clients>, Abschnitt „Limitations“).
- Die Leaks stammen aus Runs bis 2026-12-03 07:37 UTC; alle diese Tokens sind
  **längst abgelaufen**.
- Der **OAuth-Client selbst** (ID/Secret) ist **nicht** geleakt; er ist gültig
  (Preflight 2026-12-03: `oauth_v1_http=200`).
- Der **Tailscale-API-Key** ist 401 – das ist **#133**, ein separater Defekt, keine
  Folge von #194. Er muss für Terraform repariert werden, aber nicht „rotiert“,
  um #194 zu schließen.
- Der Repo-PAT `GH_TOKEN` ist 401 – ebenfalls separat; betrifft `gh secret set`,
  nicht die Laufzeit-Workflows.

**Fazit:** #194 ist ein **Logging-/Maskierungsfehler**, kein Rotationsfall.
Die vergangenen Tokens sind tot; für die Zukunft muss der Wert vor dem Export
maskiert werden.

**Kleine Präzisierung:** „Bereits ungültig“ gilt für die **geleakten Access-Tokens**.
Die langlebigen Credentials (OAuth-Client, API-Key) sind davon getrennt zu betrachten.

---

## 2. Ist-Zustand (belegt)

`TS_TOKEN` wird in 10 Stellen nach `$GITHUB_ENV` geschrieben. Davon sind **2 bereits
maskiert** (Workflow 02), **8 nicht**:

| # | Workflow | Zeile | Status |
| --- | --- | --- | --- |
| 1 | `03-baseline-deploy.yml` | 69 | **unmaskiert** |
| 2 | `04-bdd-tests.yml` | 56 | **unmaskiert** |
| 3 | `04-service-deploy.yml` | 307 | **unmaskiert** |
| 4 | `diag-oc-state.yml` | 59 | **unmaskiert** |
| 5 | `oc-foreground.yml` | 77 | **unmaskiert** |
| 6 | `oc-power.yml` | 64 | **unmaskiert** |
| 7 | `seed-tools.yml` | 71 | **unmaskiert** |
| 8 | `wipe-oc.yml` | 68 | **unmaskiert** |
| – | `02-tailscale-bootstrap.yml` | 135, 383 | bereits maskiert (`::add-mask::` davor) |

**Mechanik:** GitHub zeigt bei jedem Folge-Step den `env:`-Block. Ein Wert aus
`GITHUB_ENV` wird – anders als `secrets.*` – **nicht automatisch maskiert**.
`::add-mask::` wirkt nur, wenn es **vor** dem Export läuft.

**Bereits korrekt (zur Abgrenzung):** `04-service-deploy.yml:156/454`,
`02-tailscale-bootstrap.yml:135/383`, `diagnose-serve.yml:97`.

---

## 3. Lösung

### 3.1 Empfohlener Minimal-Fix (8 Zeilen)

Vor jedem der 8 Exporte eine Maskierung einfügen:

```diff
  TS_TOKEN=$(curl -s --max-time 30 --data-urlencode "client_id=$TS_CLIENT_ID" \
    --data-urlencode "client_secret=$TS_CLIENT_SECRET" \
    "https://api.tailscale.com/api/v2/oauth/token" | jq -r '.access_token')
+ echo "::add-mask::${TS_TOKEN}"
  echo "TS_TOKEN=${TS_TOKEN}" >> "$GITHUB_ENV"
```

Damit ersetzt GitHub den Wert in allen folgenden Logzeilen durch `***`.
Der `env:`-Block der Folgesteps zeigt `TS_TOKEN: ***`.

**Warum nicht mehr?** Der Fix ist minimal, lokal, ohne Verhaltensänderung und
ohne Credential-Rotation. Er entspricht exakt dem Vorschlag aus #194.

### 3.2 Optionales Zielbild (Folge-PR, nicht #194)

Token **gar nicht exportieren**: Die Tailscale-IP im selben Step ermitteln und nur
`VPS_TS_IP` nach `GITHUB_ENV` schreiben. Wo spätere Steps das Token brauchen, eine
Datei unter `$RUNNER_TEMP/ts_token` (0600) nutzen. Das entfernt das Token
vollständig aus dem Env-Kontext.

Dies ist eine größere Refaktorierung (mehrere Steps pro Workflow) und **nicht
erforderlich**, um #194 zu schließen. Empfehlung: separat, nach dem Minimal-Fix.

### 3.3 Regressionsschutz (CI-Guard)

Neues Skript `scripts/validate-workflows.py`:
- scannt alle `.github/workflows/*.yml` nach `echo "TS_TOKEN=.*GITHUB_ENV`,
- prüft, ob im selben `run:`-Block **vor** der Zeile ein `::add-mask::` steht,
- Exit 1 mit Datei/Zeile bei Verstoß.

Einbindung in `.github/workflows/ci.yml` als Step „Workflow-Secret-Hygiene“.
Damit kann die Lücke nicht zurückkommen.

### 3.4 Keine Log-Löschung nötig

- Die betroffenen Tokens sind nach 1 h tot; ein Löschen der Runs würde nur Evidenz
  vernichten.
- Die Logs bleiben als Nachweis, dass keine langlebigen Secrets sichtbar waren.
- Empfehlung: keine Rotation wegen #194; optionale Hygiene-Rotation des OAuth-Clients
  ist ein separater Vorgang (nicht Teil dieses Konzepts).

---

## 4. Umsetzungsschritte

1. Branch `session-194/mask-ts-token` von `main`.
2. Acht Ein-Zeilen-Änderungen (Liste in §2) + ggf. Kommentar
   `# #194: vor Export maskieren`.
3. `scripts/validate-workflows.py` + CI-Step.
4. Lokal: `yamllint`, `js-yaml`/`bash -n` der geänderten Blöcke, Guard-Lauf.
5. PR mit 5W, Rollback, Testnachweis.
6. Nach Merge: Canary-Lauf `diag-oc-state` (dev/oc1) und Log-Prüfung:
   - `grep -c "tskey-"` im Run-Log = **0**,
   - `TS_TOKEN` im Env-Block = `***`.

**Aufwand:** ~1–2 h inkl. Review/CI. **Risiko:** gering; keine Laufzeitänderung.

---

## 5. Test- und Abnahmekriterien

- [ ] Alle 8 Stellen haben `::add-mask::` vor dem Export.
- [ ] `scripts/validate-workflows.py` findet 0 Verstöße auf `main`.
- [ ] CI grün.
- [ ] Canary `diag-oc-state` dev/oc1: Log enthält kein `tskey-`, Env zeigt `***`.
- [ ] Kein Workflow-Verhalten geändert (gleiche Steps, gleiche API-Calls).
- [ ] #194 kann geschlossen werden; #133 und der `GH_TOKEN`-401 bleiben separat offen.

---

## 6. Rollback

- Revert des PRs; die eine Zeile pro Workflow entfernen.
- Keine Secrets, keine Infrastruktur, keine Container betroffen.
- Kein Datenverlust; keine Migration.

---

## 7. Risiken und Gegenmaßnahmen

| Risiko | Wirkung | Gegenmaßnahme |
| --- | --- | --- |
| Maske zu spät | Wert erscheint im selben Step-Log | `::add-mask::` **direkt nach** dem Mint, vor jedem `echo`/Export |
| Weitere Token-Variablen (`ACCESS_TOKEN`) | neuer Leak | Guard prüft auch `ACCESS_TOKEN`/`TOKEN=`-Exporte; 02:135 ist bereits maskiert |
| Guard zu strikt | CI-Fehler bei legitimen Mustern | nur `TS_TOKEN`/`ACCESS_TOKEN` + `GITHUB_ENV` prüfen; Kommentare ignorieren |
| Logs alter Runs | Tokens sichtbar, aber tot | keine Löschung nötig; 1-h-TTL dokumentiert |
| Verwechslung mit #133 | unnötige Rotation | Scope in PR/Issue klar trennen |

---

## 8. Abgrenzung (bewusst nicht enthalten)

- **#133**: `TAILSCALE_API_KEY` = 401 → neuer API-Token in der Tailscale-Konsole,
  separat.
- **Repo-PAT `GH_TOKEN`** = 401 → neuer Fine-grained PAT für `gh secret set`,
  separat.
- **OAuth-Client V2 / V1-Fallback**: nur nötig, wenn eine echte Rotation gewünscht
  ist; nicht erforderlich für #194.

---

## 9. Referenzen

- [V] Tailscale OAuth-Clients, 1-h-Access-Token:
  <https://tailscale.com/docs/features/oauth-clients>
- [V] Tailscale API-Tokens (Keys-Seite, 1–90 Tage):
  <https://tailscale.com/docs/reference/tailscale-api>
- [V] GitHub Actions: `::add-mask::`:
  <https://docs.github.com/en/actions/reference/workflow-commands-for-github-actions#masking-a-value-in-a-log>
- [V] GitHub Actions: Secrets und `GITHUB_TOKEN`-Grenzen:
  <https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions>
- [I] Issue #194, Preflight 2026-12-03 (`oauth_v1_http=200`, `api_key_http=401`).
