# Konzept: #194 – TS-Token in Workflow-Logs korrekt maskieren

**Stand:** 2026-12-03 · **Status:** Konzept zur Review/Freigabe · **Scope:** #194 (Log-Maskierung)
**Nicht Scope:** Rotation von OAuth-Client/API-Key, Reparatur von `TAILSCALE_API_KEY` (#133) und `GH_TOKEN`

---

## 1. Bestätigung der Annahme

**Ja, für #194 ist keine Rotation erforderlich.**

- Das in den Logs sichtbare `TS_TOKEN` ist ein **OAuth-Access-Token** aus dem
  Client-Credentials-Flow. Tailscale-Doku [V]: Es läuft **nach 1 Stunde** ab
  (<https://tailscale.com/docs/features/oauth-clients>, Abschnitt „Limitations“).
- Die Leaks stammen aus Runs bis 2026-12-03 **07:41 UTC** (Run `47059973078`, diag oc-state dev/oc3); alle diese Tokens sind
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

**Bereits korrekt (zur Abgrenzung):**
- Exporte mit Maske: `02-tailscale-bootstrap.yml:135/383`.
- Mint+Maske **ohne** `GITHUB_ENV`-Export: `04-service-deploy.yml:156/454`, `diagnose-serve.yml:97`.
- Empirischer Beleg: Run `46071991430` (Workflow 02) zeigt in den Folgesteps `TS_TOKEN: ***`;
  Gegenprobe Run `38069410630` zeigt `TS_TOKEN: tskey-token-…` im Klartext.

---

## 3. Lösung

### 3.1 Empfohlener Minimal-Fix (8 Exporte)

Vor jedem der 8 Exporte eine Maskierung einfügen, mit Null-/Fehler-Guard:

```diff
  TS_TOKEN=$(curl -s --max-time 30 --data-urlencode "client_id=$TS_CLIENT_ID" \
    --data-urlencode "client_secret=$TS_CLIENT_SECRET" \
    "https://api.tailscale.com/api/v2/oauth/token" | jq -r '.access_token')
+ [ -n "$TS_TOKEN" ] && [ "$TS_TOKEN" != "null" ] || { echo "::error::kein TS-Token"; exit 1; }
+ echo "::add-mask::${TS_TOKEN}"
  echo "TS_TOKEN=${TS_TOKEN}" >> "$GITHUB_ENV"
```

Damit ersetzt GitHub den Wert in allen folgenden Logzeilen durch `***`.
Der `env:`-Block der Folgesteps zeigt `TS_TOKEN: ***`.

**Zusätzlich zwei Mint-Stellen ohne Export** (kein heutiger Leak, aber Defense in Depth;
kein `set -x`, `curl -s`):

| Workflow | Zeile | Aktion |
| --- | --- | --- |
| `05-device-remove.yml` | 78 | `echo "::add-mask::${TS_TOKEN}"` direkt nach dem Mint |
| `05-device-approve.yml` | 303 | dito |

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

- Scannt alle `.github/workflows/*.yml` nach Schreibzugriffen auf `$GITHUB_ENV`
  für `TS_TOKEN` **oder** `ACCESS_TOKEN` (`echo`, `printf`; Heredoc bewusst
  nicht abgedeckt, siehe Folge-Issue #211).
- Verlangt **innerhalb der letzten 10 Zeilen vor** der Zeile ein `::add-mask::` für
  **denselben Variablennamen**; einzige erlaubte Ausnahme: `ACCESS_TOKEN` wird
  als `TS_TOKEN` exportiert (02:135), dafür ist die Maske auf `ACCESS_TOKEN` gültig.
- Meldet Datei/Zeile und schlägt fehl (Exit 1).

**Bewusst nicht im Guard:** `$GITHUB_OUTPUT` (kein Env-Block-Leak, aber Maskierung
bleibt empfehlenswert) und dynamisch zusammengesetzte Variablennamen. Diese Fälle
sind im Konzept dokumentiert; der Guard deckt die heutigen Muster vollständig ab.

**Grenzen (fail-safe dokumentiert):**
- Lookback 10 Zeilen; eine weiter oben stehende Maske wird als Verstoss gemeldet
  (False Positive, aber sicher).
- Kommentarzeilen werden beim Mask-Scan ignoriert (kein "Kommentar als Maske").
- Eine Maske mit Literalwert (`::add-mask::abc`) erfuellt den Guard nicht; verlangt
  wird die Variablen-Maske.
- Indirekte Wege (`env:`-Block, Datei-Write, `GITHUB_OUTPUT`) sind nicht abgedeckt;
  dafuer gilt die Agenten-Regel und das Review.
- Eine Inline-Kommentar-Maske (`echo … # ::add-mask::${TOKEN}`) kann als Maske
  zaehlen; als bekanntes Limit dokumentiert (Follow-up).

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
2. Acht Export-Fixes (Liste in §2) + zwei Mint-Masken (05-device-remove:78,
   05-device-approve:303) + ggf. Kommentar `# #194: vor Export maskieren`.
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
- [ ] `05-device-remove.yml:78` und `05-device-approve.yml:303` sind maskiert.
- [ ] `scripts/validate-workflows.py` findet auf `main` die 8 erwarteten Verstoesse
  (Pre-Fix) und auf dem PR-Head 0.
- [ ] CI grün.
- [ ] Canary `diag-oc-state` dev/oc1: Log enthält kein `tskey-`, Env zeigt `***`.
- [ ] Kein Workflow-Verhalten geändert (gleiche Steps, gleiche API-Calls).
- [ ] #194 kann geschlossen werden; #133 und der `GH_TOKEN`-401 bleiben separat offen.

---

## 6. Rollback

- Revert des PRs; die zwei Zeilen pro Workflow sowie CI-Step und Skript entfernen.
- Keine Secrets, keine Infrastruktur, keine Container betroffen.
- Kein Datenverlust; keine Migration.

---

## 7. Risiken und Gegenmaßnahmen

| Risiko | Wirkung | Gegenmaßnahme |
| --- | --- | --- |
| Maske zu spät | Wert erscheint im selben Step-Log | `::add-mask::` **direkt nach** dem Mint, vor jedem `echo`/Export |
| Weitere Token-Variablen (`ACCESS_TOKEN`) | neuer Leak | Guard prüft `TS_TOKEN` und `ACCESS_TOKEN` bei `GITHUB_ENV`; 02:135 ist bereits maskiert |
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
- **`PRIVATE_KEY` in `00-generate-ssh-key.yml:53-55`**: gleiche Fehlerklasse
  (unmaskierter Env-Export), aber deutlich sensitiver. **Follow-up-Issue #211**;
  nicht Teil von #194.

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

---

## 10. Unabhängiges Review

**Verdict:** **APPROVE** (keine Blocker), Reviewer ≠ Autor, 2026-12-03.
Geprüft gegen Issue #194, `main`-Workflows und Run-Logs; read-only.

**Verifiziert:**
- 8 unmaskierte Exporte bestätigt; `02:135/383` nachweislich maskiert
  (`02:134` maske `ACCESS_TOKEN`, `135` exportiert genau diesen Wert).
- Keine weiteren `ACCESS_TOKEN`/`TOKEN=`-Exporte nach `GITHUB_ENV`.
- Minimal-Fix empirisch belegt: Run `46071991430` zeigt `TS_TOKEN: ***` in den
  Folgesteps; Gegenprobe Run `38069410630` zeigt den Klartext-Leak.
- Kein Rotationsbedarf: 1-h-TTL, letzter Leak `47059973078` (07:41 UTC),
  seither kein gültiges geleaktes Token; OAuth-Client/Secret nicht in Logs.
- Scope-Trennung #133/`GH_TOKEN` korrekt.
- Guard erzeugt auf dem aktuellen Baum keine False Positives.

**Eingearbeitete Befunde:**
1. Letzter Leak-Zeitpunkt auf **07:41 UTC** (`47059973078`) korrigiert.
2. Guard-Scope vereinheitlicht: `TS_TOKEN` **und** `ACCESS_TOKEN` bei `GITHUB_ENV`.
3. Guard verlangt Maske für **denselben Variablennamen**; Ausnahme
   `ACCESS_TOKEN→TS_TOKEN` (02:135) dokumentiert.
4. Zwei weitere Mint-Stellen (`05-device-remove:78`, `05-device-approve:303`)
   werden mitmaskiert (Defense in Depth; heute kein Leak).
5. `PRIVATE_KEY` in `00-generate-ssh-key.yml:53-55` als separates
   Follow-up-Issue **#211** aufgenommen (nicht #194).
6. Nitpicks: „Bereits korrekt“ nach Export/Mint getrennt; Null-/`null`-Guard
   vor `::add-mask::` ergänzt.
7. Guard: Kommentarzeilen werden beim Mask-Scan ignoriert (verifizierter
   False Negative behoben); Grenzen (Lookback, Literalmaske, indirekte Pfade)
   in §3.3 dokumentiert.
8. Abnahmekriterium §5 (main=8 / PR-Head=0) und §6 (zwei Zeilen/Workflow)
   korrigiert.

**Review-Belege:** Run `46071991430` (`TS_TOKEN: ***`), Run `38069410630`
(Klartext-Leak), Runs `47056889294/47057663410/47058442249/47059973078`
(4 distinkte Token-Hashes, letzter Leak 07:41 UTC).
