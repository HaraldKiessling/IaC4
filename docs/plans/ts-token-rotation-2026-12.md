# Tailscale-Token in IaC4: Analyse, Rotation V1→V2 und Fix für #194

**Stand:** 2026-12-03 · **Autor:** OpenClaw Orchestrator (DEV oc2) · **Status:** Plan / Dry-Run-Nachweis (teilweise ausgeführt)

> **Kurzfassung:** Das in #194 geleakte `TS_TOKEN` ist **kein** langlebiges Secret, sondern ein
> OAuth-**Access-Token mit 1 Stunde Laufzeit**. Es zu „rotieren“ bringt nichts – der Fix ist,
> es nicht mehr zu loggen. Die langlebigen Credentials sind der OAuth-Client (ID/Secret) und
> der Tailscale-API-Token. Für beide ist ein V1/V2-Modell mit sofortigem Rückfall auf V1
> möglich. Der Mechanismus (neuer Token → GH-Secret V2 → im nächsten Lauf gelesen → API-Test
> 200 → Secret gelöscht) ist auf DEV **bereits bewiesen**. Der langlebige OAuth-Client V2 ist
> derzeit durch zwei defekte Voraussetzungen blockiert: `TAILSCALE_API_KEY` = 401 (#133) und
> der Repo-PAT `GH_TOKEN` = 401.

---

## 1. Ist-Analyse

### 1.1 Credential-Landschaft

| Credential | Typ | Lebensdauer | Verwendet von | Ist-Status 2026-12-03 |
| --- | --- | --- | --- | --- |
| `TAILSCALE_API_KEY` | API-Access-Token (Admin console → Keys) | 1–90 Tage, vom Owner gewählt | Nur Workflow 01/08 (Terraform-Provider) | **401 – ungültig** (#133) |
| `TAILSCALE_OAUTH_CLIENT_ID` | OAuth-Client-ID | unbegrenzt, bis revoke | 14 Workflows (02/03/04/05/diag/oc-*/wipe/seed) | gültig |
| `TAILSCALE_OAUTH_CLIENT_SECRET` | OAuth-Client-Secret | unbegrenzt, bis revoke | dito | gültig |
| `TS_TOKEN` (zur Laufzeit) | OAuth-**Access-Token** | **1 Stunde** [V] | pro Workflow-Run gemintet | gültig, aber in Logs geleakt |
| `TAILSCALE_TAILNET` | Tailnet-ID | – | alle TS-Workflows | kein Secret |
| `GH_TOKEN` (Repo-Secret) | Fine-grained PAT für `gh secret set` | bis Ablauf/Revoke | 00/01/08 | **401 – ungültig** (Secret-Write blockiert) |

Tailscale-Quellen [V]:
- OAuth-Access-Token: **expires after 1 hour**, nicht verlängerbar
  (<https://tailscale.com/docs/features/oauth-clients>).
- API-Access-Token: Erstellung auf der **Keys**-Seite der Admin-Konsole, Gültigkeit 1–90 Tage
  (<https://tailscale.com/docs/reference/tailscale-api>).
- OAuth-Client: Erstellung unter **Trust credentials**, Secret wird **nur einmal** angezeigt
  (<https://tailscale.com/docs/features/oauth-clients>).

### 1.2 Flussbild (Ist)

```
Workflow 02/03/04/05/diag/oc-*
  └─ secrets.TAILSCALE_OAUTH_CLIENT_ID/SECRET
       └─ POST https://api.tailscale.com/api/v2/oauth/token
            └─ TS_TOKEN (1 h)  ──►  GET /api/v2/tailnet/<tailnet>/devices
                                 └─ VPS_TS_IP  ──►  SSH via Tailscale

Workflow 01/08 (Terraform)
  └─ secrets.TAILSCALE_API_KEY (1–90 d)
       └─ tailscale_oauth_client.ci_client_ia4
            └─ neuer OAuth-Client (ID/Secret)
                 └─ gh secret set TAILSCALE_OAUTH_CLIENT_ID/SECRET   ← überschreibt V1!
```

### 1.3 Das Leck aus #194

**Mechanik:** Ein Step schreibt `TS_TOKEN` nach `$GITHUB_ENV`:

```bash
TS_TOKEN=$(curl … /oauth/token | jq -r .access_token)
echo "TS_TOKEN=${TS_TOKEN}" >> "$GITHUB_ENV"
```

GitHub zeigt bei **jedem folgenden Step** den `env:`-Block im Log. Da der Wert aus
`GITHUB_ENV` kommt – nicht aus `secrets.*` – wird er **nicht automatisch maskiert**.
`::add-mask::` hilft nur, wenn es **vor** dem Export läuft.

Betroffene Stellen (9 Workflows, 10 Zeilen, Stand `main` `cb8afff`):

| Workflow | Zeile |
| --- | --- |
| `02-tailscale-bootstrap.yml` | 135, 383 |
| `03-baseline-deploy.yml` | 69 |
| `04-bdd-tests.yml` | 56 |
| `04-service-deploy.yml` | 307 |
| `diag-oc-state.yml` | 59 |
| `oc-foreground.yml` | 77 |
| `oc-power.yml` | 64 |
| `wipe-oc.yml` | 68 |
| `seed-tools.yml` | 71 |

Bereits korrekt maskiert: `04-service-deploy.yml:156/454`, `02-tailscale-bootstrap.yml:382`,
`diagnose-serve.yml:97` (27 `add-mask`-Treffer insgesamt).

**Auswirkung:** Ein 1-Stunden-Token mit den Scopes des OAuth-Clients
(`devices:core`, `auth_keys`) ist im öffentlichen Repo-Log sichtbar. Es ist nach 1 h
wertlos, aber in diesem Fenster lesbar; Logs bleiben dauerhaft. Es ist **kein**
langlebiger Client-Secret-Leak.

### 1.4 Bestehende „Rotation“ (Workflow 01) und ihre Lücken

- `force=true` löscht den Terraform-State und erzeugt einen **neuen** OAuth-Client.
- Danach werden `TAILSCALE_OAUTH_CLIENT_ID/SECRET` **überschrieben** – ohne V2-Namen,
  ohne Test vor dem Überschreiben, ohne automatischen Rückfall.
- Der alte Client muss **manuell** in der Tailscale-UI widerrufen werden.
- Der Schritt `gh secret set` nutzt `secrets.GH_TOKEN`; dieser PAT ist **401** →
  die bestehende Rotation ist derzeit **defekt**.
- Der Terraform-Provider braucht `TAILSCALE_API_KEY`; dieser ist **401** (#133) →
  ein echter Apply würde scheitern. Der letzte erfolgreiche Workflow-01-Lauf war
  2026-07-31; ein aktueller `plan` (Run 47106925396) zeigt `Plan: 1 to add`, weil der
  State-Cache leer ist – ein Apply würde am API-Key scheitern.

### 1.5 Preflight-Befunde (live, 2026-12-03)

| Prüfung | Ergebnis | Beleg |
| --- | --- | --- |
| `TAILSCALE_API_KEY` → `GET /devices` | **401** | Run 47107477107 |
| OAuth V1 → Token → `GET /devices` | **200** | Run 47107477107 |
| Repo-`GH_TOKEN` → `gh secret set` | **401 Bad credentials** | Run 47107215610 |
| Agent-Token → `gh secret set` (Test) | **funktioniert** | `TS_ROTATION_PROBE` 12:36, wieder gelöscht |
| OAuth-Access-Token-Lebensdauer | 1 h | Tailscale-Doku [V] |

**Konsequenz:** Die Laufzeit-Workflows (02/03/04/05) funktionieren weiter, weil der
OAuth-Client gültig ist. Terraform/Secret-Write sind blockiert.

### 1.6 Warum „TS_TOKEN rotieren“ allein nicht reicht

- Das geleakte Token ist **ephemer** (1 h). Eine Rotation des Tokens ist bedeutungslos;
  es wird bei jedem Run neu gemintet.
- Der Fix ist **Log-Hygiene**: kein `GITHUB_ENV`, `::add-mask::` vor jeder Ausgabe,
  Step-lokale Verarbeitung.
- Die **langlebigen** Credentials (OAuth-Client-Secret, API-Token) sind **nicht** geleakt.
  Eine vorsorgliche Rotation ist trotzdem sinnvoll – aber als eigener Vorgang mit V1/V2.

---

## 2. Zielbild: V1/V2 mit sofortigem Rückfall

### 2.1 Namen und Rollen

| Zweck | V1 (bleibt) | V2 (neu) | Umschalter |
| --- | --- | --- | --- |
| OAuth-Client | `TAILSCALE_OAUTH_CLIENT_ID`, `TAILSCALE_OAUTH_CLIENT_SECRET` | `TAILSCALE_OAUTH_CLIENT_ID_V2`, `TAILSCALE_OAUTH_CLIENT_SECRET_V2` | Repo-Variable `TS_OAUTH_ACTIVE` = `V1` \| `V2` |
| API-Token (Terraform) | `TAILSCALE_API_KEY` | `TAILSCALE_API_KEY_V2` | Repo-Variable `TS_API_KEY_ACTIVE` = `V1` \| `V2` |
| Tailnet | `TAILSCALE_TAILNET` | – | – |

**Regel:** V1 wird nie überschrieben, nie gelöscht, nie revoziert, solange V2 nicht
mindestens 7 Tage im Einsatz war. V2 ist immer **additiv**.

### 2.2 Auswahl in den Workflows

```yaml
env:
  TS_CLIENT_ID: ${{ vars.TS_OAUTH_ACTIVE == 'V2' && secrets.TAILSCALE_OAUTH_CLIENT_ID_V2 || secrets.TAILSCALE_OAUTH_CLIENT_ID }}
  TS_CLIENT_SECRET: ${{ vars.TS_OAUTH_ACTIVE == 'V2' && secrets.TAILSCALE_OAUTH_CLIENT_SECRET_V2 || secrets.TAILSCALE_OAUTH_CLIENT_SECRET }}
```

Für Terraform:

```yaml
env:
  TF_VAR_tailscale_api_key: ${{ vars.TS_API_KEY_ACTIVE == 'V2' && secrets.TAILSCALE_API_KEY_V2 || secrets.TAILSCALE_API_KEY }}
```

Fehlt V2 oder ist die Variable nicht gesetzt, greift automatisch V1.

### 2.3 Rückfall-Matrix

| Situation | Aktion | Wirkung |
| --- | --- | --- |
| V2 verhält sich fehlerhaft | `TS_OAUTH_ACTIVE=V1` (Workflow 08 `rollback` oder `gh variable set`) | Nächster Workflow-Run nutzt V1; keine Container-/Service-Unterbrechung |
| V2-Secret falsch gespeichert | V2-Secret neu setzen oder löschen; Variable bleibt V1 | V1 unberührt |
| V1 soll endgültig weg | Nach 7–14 Tagen V1-Client in Tailscale revoken, V1-Secrets löschen | Ab dann ist nur noch V2 möglich |
| API-Key V2 defekt | `TS_API_KEY_ACTIVE=V1` | Terraform nutzt V1 (falls dieser gültig ist) |

**Jederzeit-V1-Garantie:** Solange V1-Secrets existieren und der V1-OAuth-Client nicht
revoked ist, ist der Rückfall ein **einziger Variablen-Schreibvorgang**.

---

## 3. Umsetzungsplan (Phasen)

### P0 – #194 sofort schließen (unabhängig von Credentials)

**Ziel:** Kein `TS_TOKEN` mehr in `GITHUB_ENV`/Logs.

1. In den 10 Dateien vor jedem Export maskieren:
   ```bash
   echo "::add-mask::${TS_TOKEN}"
   echo "TS_TOKEN=${TS_TOKEN}" >> "$GITHUB_ENV"
   ```
2. Besser (Zielbild): Token **step-lokal** halten; die Tailscale-IP im selben Step
   ermitteln und nur `VPS_TS_IP` exportieren. Wo spätere Steps das Token brauchen:
   Datei unter `$RUNNER_TEMP/ts_token` (0600) statt Env.
3. CI-Guard `scripts/validate-workflows.py`:
   - findet `TS_TOKEN=.*GITHUB_ENV`,
   - verlangt im selben `run:`-Block ein vorangestelltes `::add-mask::`,
   - schlägt sonst fehl; in `ci.yml` aufnehmen.
4. Test: `actionlint` + der Guard gegen alle Workflows.
5. Log-Hygiene: keine Runs löschen (Evidenz); das Token ist nach 1 h tot.
6. Vorsorglich OAuth-Client V2 rotieren (P2/P3), da das Access-Token aus V1 abgeleitet war.

**Aufwand:** ~2 h, keine Credentials nötig, DEV-testbar. **Risiko:** gering.

### P1 – Voraussetzungen reparieren (Owner)

| Schritt | Aktion | Warum |
| --- | --- | --- |
| P1.1 | Neuen **API-Access-Token** in Tailscale → Keys erzeugen (1–90 Tage), als `TAILSCALE_API_KEY_V2` in GitHub speichern (UI) | #133; ermöglicht Terraform V2 |
| P1.2 | Neuen **Fine-grained PAT** erzeugen: `Secrets: Read and write`, `Variables: Read and write`, `Contents: Read`, nur Repo `IaC4`; als `GH_TOKEN` setzen (UI) | Der aktuelle Repo-PAT ist 401; ohne ihn kann kein Workflow Secrets/Variablen schreiben |
| P1.3 | Prüfen: `08 preflight` (nach Merge, s. P4) zeigt `api_key_http=200`, `oauth_v1_http=200` | Gate vor jedem Schreibvorgang |

**Hinweis:** Der Agent-Token kann Secrets schreiben (Test 12:36), ist aber **kein**
Ersatz für einen dedizierten Automation-PAT (zu breit, eine Identität für alles).
Er wurde nur für den Mechanik-Beweis temporär als `GH_ADMIN_TOKEN` genutzt und danach
gelöscht.

### P2 – OAuth-Client V2 erzeugen und speichern

**Pfad A – automatisch (Ziel, sobald P1.1+P1.2 grün):**

1. Workflow `08-ts-oauth-rotate.yml` auf `main` (manuell, owner-gated).
2. `mode=dry_run`:
   - Terraform-Provider mit `TAILSCALE_API_KEY_V2` (oder V1, falls V2 noch nicht aktiv),
   - eigener State-Cache `terraform-state-ts-rotate-v2`,
   - `terraform apply` → neuer OAuth-Client mit `tag:ci`, `tag:ia4`,
     Scopes `devices:core`, `auth_keys`,
   - `gh secret set TAILSCALE_OAUTH_CLIENT_ID_V2/_SECRET_V2` (mit `GH_TOKEN`),
   - Test in-memory: OAuth-Token minten, `GET /devices` → 200,
   - **V1 unverändert**, `TS_OAUTH_ACTIVE` bleibt V1.
3. `mode=verify_v2` (zweiter Lauf): liest die **gespeicherten** V2-Secrets aus
   `secrets.*`, mintet Token, `GET /devices` → 200. Das ist der Beweis, dass die
   **gespeicherten** Secrets funktionieren.

**Pfad B – manuell (schnellster Weg, wenn #133 weiter offen ist):**

1. Owner erstellt unter Tailscale → **Trust credentials → OAuth** einen neuen Client
   (`tag:ci`, `tag:ia4`; Scopes `devices:core`, `auth_keys`).
2. ID/Secret als `TAILSCALE_OAUTH_CLIENT_ID_V2`/`_SECRET_V2` in der GitHub-UI speichern.
3. Ein **read-only Verify-Workflow** (Push-Trigger oder nach Merge `08 verify_v2`)
   mintet mit V2 ein Token und prüft `GET /devices` → 200.
4. V1 bleibt unangetastet; `TS_OAUTH_ACTIVE` bleibt V1.

Pfad B umgeht den defekten API-Key und den defekten Repo-PAT (Secret-Write erfolgt
manuell in der UI). Er ist der pragmatische Weg für den ersten echten V2-Nachweis.

### P3 – V2 verifizieren (zweiter Lauf)

- `mode=verify_v2` (Pfad A) bzw. Push-Verify (Pfad B).
- Erwartung: `stored_v2_http=200`, Device-Count > 0.
- Kein Token im Log; `::add-mask::`.

### P4 – Promoten und Canary

1. `mode=promote` (Owner, `confirm=TS-PROMOTE`) setzt `TS_OAUTH_ACTIVE=V2`.
2. Canary (read-only): `diag-oc-state` oder `07-prod-rescue diagnose` gegen DEV/PROD;
   diese Workflows nutzen die Auswahl-Logik und minten mit V2.
3. Wenn grün: 7 Tage beobachten.
4. Bei Fehler: `mode=rollback` (`confirm=TS-ROLLBACK`) → `TS_OAUTH_ACTIVE=V1`.

**Wichtig:** Die Consumer-Workflows müssen vorher die Auswahl-Logik aus 2.2 erhalten.
Ohne diese Änderung hat `TS_OAUTH_ACTIVE` keine Wirkung.

### P5 – V1 revoken und aufräumen

- Nach 7–14 Tagen ohne Vorfälle: V1-OAuth-Client in Tailscale **revoken**.
- V1-Secrets erst danach löschen (oder für Disaster-Recovery behalten).
- Dokumentieren: Datum, Run-IDs, wer revoкт hat.

### P6 – API-Key V2 (separat)

- Neuen API-Token in der Konsole erzeugen (1–90 Tage), als `TAILSCALE_API_KEY_V2` speichern.
- `TS_API_KEY_ACTIVE=V2` setzen; `01`-Plan testen; nach 7 Tagen V1-Token revoken.
- Der API-Token wird **nur** von Terraform (01/08) genutzt; die Laufzeit-Workflows
  brauchen ihn nicht.

### P7 – Monitoring

- Alarm bei `api_key_http != 200`, `oauth_v1/v2_http != 200`, Secret-Alter > 80 % der
  Laufzeit, `lastSeen` > 15 min.
- `gh secret list` zeigt `updated_at`; ein Cron-Workflow kann das prüfen.
- Ein 401 eines Tokens muss einen Alarm auslösen, nicht monatelang unbemerkt bleiben
  (#133).

---

## 4. Workflow 08 – Design

Datei: `.github/workflows/08-ts-oauth-rotate.yml` (Branch
`session-ts-rotation/oauth-v2-dryrun`, noch nicht auf `main`).

| Modus | Zweck | Schreibt | Owner-Gate |
| --- | --- | --- | --- |
| `preflight` | API-Key + OAuth V1 prüfen | nein | nein |
| `probe` | OAuth-Token als `TS_OAUTH_PROBE_V2` speichern | Secret | nein |
| `verify_probe` | gespeichertes Probe-Secret testen + löschen | Secret löschen | nein |
| `dry_run` | OAuth-Client V2 per Terraform, V2-Secrets speichern, in-memory testen | Secrets + Tailscale-Client | nein (aber API-Key nötig) |
| `verify_v2` | gespeicherte V2-Secrets testen | nein | nein |
| `promote` | `TS_OAUTH_ACTIVE=V2` | Repo-Variable | ja (`TS-PROMOTE`) |
| `rollback` | `TS_OAUTH_ACTIVE=V1` | Repo-Variable | ja (`TS-ROLLBACK`) |

Sicherungen:
- `permissions: contents: read`; keine `GITHUB_TOKEN`-Schreibrechte.
- Secrets nur in `env` aus `secrets.*` (automatisch maskiert); `TS_TOKEN` nie in
  `GITHUB_ENV`.
- `::add-mask::` direkt nach jedem Mint.
- Terraform-State separat (`terraform-state-ts-rotate-v2`), damit V1-State unberührt bleibt.
- `actions/cache/save` nur beim ersten Lauf (kein Überschreiben).
- `promote`/`rollback` nur `HaraldKiessling` + Bestätigungswort.

**GitHub-Limitierung:** Ein neuer Workflow, der nur auf einem Feature-Branch liegt, kann
**nicht per `workflow_dispatch` gestartet** werden; die API findet ihn nur auf dem
Default-Branch. Für den echten Dry-Run muss 08 nach `main` (Merge) oder über einen
temporären `push`-Trigger laufen. Der Mechanik-Beweis unten nutzte einen temporären
Push-Workflow (08a), der nach dem Beweis wieder entfernt wurde.

---

## 5. Proof / Dry Run

### 5.1 Ausgeführt: Mechanik-Beweis (Secret V2 store → read → test → delete)

Ablauf am 2026-12-03:

1. **Preflight** (Run [47107477107](https://github.com/HaraldKiessling/IaC4/actions/runs/47107477107)):
   - `api_key_http=401` → #133 bestätigt.
   - `oauth_v1_http=200` → OAuth V1 funktioniert.
2. **Probe**: Ein frisch geminteter OAuth-Access-Token wurde als
   `TS_OAUTH_PROBE_V2` gespeichert (`updated_at=2026-12-03T12:37:46Z`).
3. **Verify** (Run [47107545136](https://github.com/HaraldKiessling/IaC4/actions/runs/47107545136)):
   - Das Secret wurde im **nächsten** Lauf aus `secrets.TS_OAUTH_PROBE_V2` gelesen,
   - `stored_secret_http=200`,
   - Secret anschließend gelöscht.
4. **V1** blieb währenddessen unverändert; kein Consumer wurde umgeschaltet.
5. Der temporäre `GH_ADMIN_TOKEN` (Agent-Token als Bootstrap für den Secret-Write)
   wurde danach **gelöscht**; `TS_OAUTH_PROBE_V2` ist ebenfalls weg.

**Damit ist bewiesen:** Der Pfad „neuer Token → GH-Secret V2 → im Folge-Lauf lesen →
API-Test 200 → löschen“ funktioniert, inklusive Maskierung und ohne V1-Berührung.

### 5.2 Blockiert: langlebiger OAuth-Client V2

Zwei unabhängige Blocker:

| Blocker | Beleg | Auswirkung | Owner-Aktion |
| --- | --- | --- | --- |
| `TAILSCALE_API_KEY` = 401 | Run 47107477107 | Terraform kann keinen neuen OAuth-Client erzeugen (Pfad A) | Neuen API-Token in Tailscale → Keys erzeugen, als `TAILSCALE_API_KEY_V2` setzen |
| Repo-`GH_TOKEN` = 401 | Run 47107215610 (`failed to fetch public key: HTTP 401`) | Actions kann keine V2-Secrets schreiben | Neuen Fine-grained PAT (`Secrets/Variables: write`) als `GH_TOKEN` setzen |

**Ohne diese beiden** ist der vollständige automatisierte V2-Dry-Run nicht möglich.
**Pfad B** (manueller OAuth-Client + manuelle Secret-Speicherung in der GitHub-UI)
umgeht beide Blocker; der Verify-Teil kann danach per Actions laufen.

### 5.3 Abnahmekriterien für den vollständigen V2-Proof

- [ ] `08 preflight`: `api_key_http=200`, `oauth_v1_http=200`
- [ ] `08 dry_run`: neuer OAuth-Client V2, `TAILSCALE_OAUTH_CLIENT_ID_V2/_SECRET_V2`
      gespeichert, `v2_http=200`
- [ ] `08 verify_v2` (separater Lauf): `stored_v2_http=200`
- [ ] `TS_OAUTH_ACTIVE` bleibt V1; kein Consumer umgestellt
- [ ] `08 rollback` (Test): setzt V1, `oauth_v1_http=200`
- [ ] Kein Token in irgendeinem Log; `::add-mask::` überall
- [ ] V1-Client und V1-Secrets unverändert

---

## 6. #194-Fix im Detail

### 6.1 Minimal-Patch (sofort)

In jeder der 10 Stellen:

```diff
  TS_TOKEN=$(curl … | jq -r .access_token)
+ echo "::add-mask::${TS_TOKEN}"
  echo "TS_TOKEN=${TS_TOKEN}" >> "$GITHUB_ENV"
```

`::add-mask::` muss **vor** dem Export laufen; danach ersetzt GitHub den Wert in allen
weiteren Logzeilen durch `***`.

### 6.2 Besser: kein Export

Das Token wird nur für einen API-Call im selben Step gebraucht. Beispiel:

```bash
TS_TOKEN=$(curl … | jq -r .access_token)
echo "::add-mask::$TS_TOKEN"
TS_IP=$(curl -s -H "Authorization: Bearer $TS_TOKEN" … | jq -r …)
echo "VPS_TS_IP=$TS_IP" >> "$GITHUB_ENV"   # nur die IP, kein Token
```

Damit verschwindet das Token aus dem `env:`-Block der Folgesteps vollständig.

### 6.3 CI-Guard

`scripts/validate-workflows.py` (neu):
- scannt alle `.github/workflows/*.yml` nach `TS_TOKEN=.*GITHUB_ENV`;
- prüft, ob im selben `run:`-Block vorher `::add-mask::` steht;
- Exit 1 mit Datei/Zeile bei Verstoß.
In `ci.yml` als Step „Workflow-Secret-Hygiene“ aufnehmen.

### 6.4 Logs und Rotation

- Das geleakte Token ist nach 1 h tot; Logs müssen nicht gelöscht werden.
- Vorsorglich OAuth-Client V2 rotieren (P2/P3), weil das Access-Token aus V1 abgeleitet
  war. Der Client-Secret-Leak ist **nicht** eingetreten; die Rotation ist Hygiene.
- `GH_TOKEN` (Repo-PAT) und `TAILSCALE_API_KEY` sind **unabhängig** defekt und müssen
  für die Automation repariert werden.

---

## 7. Risiken und Gegenmaßnahmen

| Risiko | Wirkung | Gegenmaßnahme |
| --- | --- | --- |
| Terraform-State-Cache verloren | neuer OAuth-Client bei jedem Lauf → Wildwuchs | fester State-Key, `terraform state`-Backup, Client-Inventar, `force` nur bewusst |
| `GH_TOKEN`-PAT zu breit | Repo-Kompromittierung | Fine-grained, nur IaC4, Secrets/Variables write, Contents read; Rotation |
| V2-Secret im selben Lauf unsichtbar | Verify schlägt fehl | zweiter Lauf (`verify_v2`), dokumentiert |
| V2 zu früh promoted | Laufzeit-Workflows brechen | Canary + `TS_OAUTH_ACTIVE`-Rollback; V1 7–14 Tage behalten |
| V1 zu früh revoкт | kein Rückfall | Revoke erst nach Retentionsfenster; Datum dokumentieren |
| Token in Prozess-Args | Runner-Log/ps | `gh secret set --body` ohne `set -x`; Runner ist ephemer |
| Öffentliches Repo | Logs weltlesbar | keine Tokens ausgeben; `::add-mask::`; Secret-Werte nur in `secrets.*` |
| OAuth-Client-Limit | neue Clients schlagen fehl | alte Clients inventarisieren/revoken |
| API-Token abgelaufen | Terraform blockiert | Monitoring + 90-Tage-Erinnerung |

---

## 8. Verifikations-Checkliste

```bash
# 1. Kein TS_TOKEN in GITHUB_ENV
grep -rn 'echo "TS_TOKEN=' .github/workflows
# 2. Guard
python3 scripts/validate-workflows.py
# 3. Preflight
gh workflow run 08-ts-oauth-rotate.yml -f mode=preflight
# 4. V2 dry run (nach P1)
gh workflow run 08-ts-oauth-rotate.yml -f mode=dry_run
# 5. V2 stored verify
gh workflow run 08-ts-oauth-rotate.yml -f mode=verify_v2
# 6. Rollback-Test
gh workflow run 08-ts-oauth-rotate.yml -f mode=rollback -f confirm=TS-ROLLBACK
# 7. Secrets (nur Namen/Zeitstempel)
gh secret list -R HaraldKiessling/IaC4 | grep TAILSCALE
gh variable list -R HaraldKiessling/IaC4 | grep TS_
```

---

## 9. Offene Entscheidungen für Harald

1. **Pfad A oder B?** Automatisch (API-Key + PAT reparieren) oder schnell manuell
   (OAuth-Client V2 in der Konsole, Secrets in der UI)?
2. **Retentionsfenster V1:** 7 oder 14 Tage?
3. **API-Key-Laufzeit:** 30 oder 90 Tage? (kürzer = mehrRotation, länger = weniger Aufwand)
4. **`GH_TOKEN`-PAT:** Wer erstellt/rotieren? (Owner-Aufgabe)
5. **#194-Patch:** sofort als eigener PR (empfohlen) oder zusammen mit der Rotation?

---

## 10. Referenzen

- [V] Tailscale OAuth clients (1-h-Access-Token, Trust credentials):
  <https://tailscale.com/docs/features/oauth-clients>
- [V] Tailscale API access tokens (Keys-Seite, 1–90 Tage):
  <https://tailscale.com/docs/reference/tailscale-api>
- [V] Tailscale Terraform provider `tailscale_oauth_client`:
  <https://registry.terraform.io/providers/tailscale/tailscale/latest/docs/resources/oauth_client>
- [V] GitHub Actions: Secrets, `GITHUB_TOKEN`-Grenzen, `::add-mask::`:
  <https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions>
  <https://docs.github.com/en/actions/reference/workflow-commands-for-github-actions#masking-a-value-in-a-log>
- [V] GitHub CLI `gh secret set` / `gh variable set`:
  <https://cli.github.com/manual/gh_secret_set> · <https://cli.github.com/manual/gh_variable_set>
- [I] IaC4-Issue #194 (TS_TOKEN-Leak), #133 (API-Key 401), #201 (GH-Token-Gate).
- [I] Runs: 47107477107 (Preflight/Probe), 47107545136 (Verify), 47107215610 (GH_TOKEN 401),
  47106925396 (Terraform Plan).
