# Tailscale-ACL — Single Source of Truth (IaC4)

Diese Verzeichnis enthält die **kanonische Tailscale-ACL** für das gesamte
Tailnet. Sie ist die **eine Regelquelle für beide Tag-Welten** (`tag:ia3` /
`tag:ia4` / `tag:ci` **und** `tag:ha` / `tag:ha-ci`).

> **Grundsatz (Owner-Entscheid 2026-09-11):** „Tailscale-ACL ist Infrastruktur
> und gehört zu IaC4." Siehe [ADR-026](../docs/adr/ADR-026-tailscale-acl-single-source-iac4.md)
> und das Migrations-Runbook [docs/workflows/acl-migration-runbook.md](../docs/workflows/acl-migration-runbook.md).

## Dateien

| Datei | Zweck |
|-------|-------|
| `tailscale-acl.hujson` | **SSoT**: kanonische Policy (tagOwners → acls → ssh) |
| `tolerated-foreign.json` | **Fremdbestand-Toleranzliste, positionsgenau** (Schema v2: geordnetes `layout`; nur IaC3 aktiv, 5 Einträge; Konsolen-Einträge sind seit 2026-09-11 19:52 UTC **ins Modell** übernommen) |
| `tests/fixtures/live-reconstructed.hujson` | Offline-Testfixture: **Soll-Live-Abbild** (Stand der SSoT nach erfolgreichem Apply, nur verwalteter Teil inkl. Konsolen-Einträge; kann vom tatsächlichen Live-Stand abweichen, z. B. #218) |
| `tests/fixtures/live-with-foreign.hujson` | Testfixture: Soll-Live-Abbild **+ dokumentierter (IaC3) Fremdbestand** (verschränkter Aufbau wie live) |
| `tests/fixtures/live-with-tolerated-foreign.hujson` | Testfixture: Soll-Live-Abbild **+ dokumentierter (IaC3) Fremdbestand** (verschränkter Aufbau wie live) |
| `tests/offline_tests.py` | Offline-Nachweise (kein Netz, kein POST) |

## Konventionen der SSoT-Datei

1. **Feste Block-Reihenfolge:** `tagOwners` → `acls` → `ssh`.
   `tagOwners` **vor** `acls`/`ssh` ist zwingend, da die Regeln auf die Tags
   verweisen (sonst Policy-invalid / Tag unbenannt).
2. **Marker-Zeile pro Eintrag** (huJSON-Kommentar unmittelbar darüber):
   - `// rule: <gruppe>` — Regel einer Teilmenge; bei selektivem Apply über
     `--rule <gruppe>` (bzw. Workflow-Input `rules`) einfügbar.
   - `// rule: <gruppe> pending` — Regel ist **deklariert**, aber **nicht Teil
     des aktuellen Live-Solls** (eigene, ausstehende Owner-Freigabe). Wird nur
     bei ausdrücklicher Selektion berücksichtigt.
   - `// base` — Bestands-Eintrag (pre-IaC4 / Owner-Konsole). Wird **nie**
     eingefügt, nur erwartet/verifiziert.
3. **huJSON-Kommentare** (`//`, `/* */`) und Trailing-Kommas sind erlaubt.
4. **Live-Zustand** wird an der Regel selbst kommentiert (Beleg: Run-ID,
   Zeitstempel; z. B. `mqtt-1883`, Widerspruch aufgelöst 2026-09-11).

## Gruppen (Workflow-Input `rules`)

| Gruppe | Herkunft | Status |
|--------|----------|--------|
| `iac4` | IaC4 (tag:ia4) | live (letzter IaC4-Lauf 31.07.2026) |
| `ha-tagowners` (= HA-Regel 1) | tag:ha + tag:ha-ci | live |
| `ha-acl` (= HA-Regel 2) | oc/ci/ia4 → ha1/ha3 (22+8123) | live |
| `ha-ssh` (= HA-Regel 3) | ssh-Spiegel → tag:ha | live |
| `ha-runner` (= HA-Regel 4) | ha-ci → ia4 (22+8123) | live |
| `owner-8123` (= HA-Regel 5) | admin/member → ia4:8123 | live |
| `console-owner` | Regel-1-Cluster aus der Owner-Konsole: `owner` ↔ `tag:ha` + `owner` → LAN (`192.168.0.0/24`, `192.168.2.0/24`) | **live** (Owner-Entscheid 2026-09-11 19:52 UTC: ins Modell übernommen) |
| `mqtt-1883` (= HA-Regel 6) | ia4 → ha:1883 | **live** (Run-Log-rekonstruiert; Apply 2026-09-09) |
| `energie-read` (= HA-Regel 7) | ia4 → 3 Energie-Ziele (lesend: KSEM + Kostal WR) | **live** (Owner-Go 2026-09-11 21:57 UTC) |
| `ksem-port-probe` | ia4 → KSEM `192.168.0.31` NUR LESEND auf `:80` + `:502` — **temporäre** Port-Diagnose | **2026-09-16 abgelöst** (Block aus dem Modell entfernt; 1:1 durch `ksem-read` substituiert; keine Live-Löschung) |
| `ksem-read` | ia4 → KSEM `192.168.0.31` NUR LESEND auf `:502` (Standard-Modbus) **+ `:80`** (Web/Diagnose) — **dauerhafte** Lese-Regel, löst `ksem-port-probe` (1:1, gleicher Portumfang) ab | **managed/live** (Owner-Go Inhalt 2026-09-15 21:27, Portumfang 2026-09-16 04:28; Substitution in EINEM Schritt 2026-09-16; kein Live-POST nötig) |
| `shelly-read` | ia4 → Shelly (gen2, nativ via LAN) `192.168.0.26`/`.27` NUR LESEND auf `:80` (lokale RPC-/HTTP-API) — 2× Gen2 (`.26` Plus1_01, `.27` Plus1_02); CoAP/UDP `:5683` = nur Gen1, hier nicht nötig | **managed**; live gilt noch die frühere Regel mit zusätzlich `.63`/`.67` (stillgelegte Geräte), Einengung offen: #218 |
| `goe-read` | ia4 → go-e Charger `192.168.0.56` auf **genau zwei** Ports: `:80` (HTTP API v2, GET `/api/status`) **+ `:502`** (Modbus TCP, Lese-/Statuswerte) — accept-only, kein Schreib-Block, keine Subnetz-Öffnung | **managed/live** (Owner-Go 2026-09-23; additiver IaC4-Apply Run 35847592020: `count==1`-Gate ✅, rein additiv, kein Rollback) |
| `upload-bridge` | `autogroup:owner` → `tag:ia4` (BEIDE VPS) auf **genau drei** Ports: `:8443` / `:8444` / `:8445` (Tailscale-Serve-HTTPS der Upload-Brücke, oc1/oc2/oc3; vgl. `ansible/group_vars/vps-prod.yml` `upload_bridge_https`) — accept-only, keine Subnetz-Öffnung, kein Schreib-Block | **pending** (Owner-Freigabe Grill 2026-10-03, bindend; **Apply aussteht** und läuft ausschließlich mit Owner-Wort `confirm`. Solange `pending` bricht `--rules all` im APPLY fail-closed ab (exit 2); nur explizit via `--rules upload-bridge` selektierbar. Nach Apply: Marker → `managed`, Live-Anker/Layout nachziehen.) |

Numerische Aliase `1`..`7` der HA-Regeln sind aus Kontinuität weiter erlaubt.
`shelly-read` wurde am
**2026-09-20** live angewendet (Owner-Go; Run 35519859126) und ist damit
**managed** (Live-Soll). **`upload-bridge` ist seit dem 2026-10-03 die (einzige)
`pending`-Gruppe** (Issue #167; Owner-Freigabe im Grill 2026-10-03, bindend): sie
ist **deklariert, aber noch nicht Teil des Live-Solls**, weil der additive Apply
noch aussteht und ausschließlich mit dem Owner-Wort `confirm` ausgeführt wird.
Solange `pending` bricht der APPLY mit `--rules all` fail-closed ab (exit 2); die
Gruppe ist nur explizit via `--rules upload-bridge` selektierbar. Nach dem Apply
wird der Marker auf `managed` gesetzt und Live-Anker + Toleranz-Layout
nachgezogen (Muster wie bei `goe-read`/`shelly-read`). `ksem-read` ist seit
**2026-09-16** **managed** (Live-Soll); der vormals temporäre
`ksem-port-probe`-Block wurde im **selben** Schritt aus dem Modell entfernt
(1:1-Substitution, **keine** Live-Löschung – der Applier ist rein additiv und die
Live-Zeile entspricht exakt `ksem-read`). Der Alias `ksem`/`probe` zeigt nicht
mehr auf die entfernte Diagnose-Gruppe; `ksem` → `ksem-read`.

**APPLY-Gate (fail-closed, Review-Auflage 2026-09-15):** Der Applier zieht eine
`pending`-Gruppe **niemals** implizit mit — `--rules all` bricht im APPLY mit
`exit 2` ab („pending-Regeln nur explizit via `--rules <name>`"). Die Dry-Run-
Anzeige warnt nur (exit 0). `pending`-Regeln sind damit ohne bewusste,
einzelne Selektion nicht live-fähig.

**`pending` → `managed` (Substitution in EINEM Schritt, 2026-09-16):** Weil der
durable Portumfang (`:502`+`:80`) **byte-semantisch identisch** zur bisherigen
LIVE-Gruppe `ksem-port-probe` ist, wurde `ksem-read` in **einem** Schritt
`managed` **und** der `ksem-port-probe`-Block **im selben Schritt** aus dem
Modell entfernt (Review-Empfehlung PR #153 – stellt die Invariante
„`pending` = nicht live“ wieder her und beseitigt den semantischen Doppelzustand):
1. `// rule: ksem-read pending` → `// rule: ksem-read` in
   `acl/tailscale-acl.hujson` (Marker entfernen);
2. `ksem-port-probe`-Block in `acl/tailscale-acl.hujson` **entfernen** (das
   positionsgenaue `layout` in `acl/tolerated-foreign.json` bleibt gültig – der
   letzte `managed`-Token an `acls`-Position 16 bildet nun `ksem-read` ab);
3. **kein Live-POST nötig:** die eine Live-Zeile(`tag:ia4 →` KSEM `:80`/`:502`)
   entspricht exakt dieser Regel; der Applier ist rein additiv und **löscht
   nicht** → die Live-Policy bleibt unverändert;
4. `--check-model` → **20** Einträge und
   `--verify <anker> --tolerated-foreign` → **exit 0**; idempotenter Dry-Run
   `--dry-run --rules ksem-read` → **0/0** (kein Live-POST).

## Verify mit Toleranz (Erfolgskriterium, Owner-Entscheide F4 + G1–G3 + 20:24 UTC)

`--verify <export> --tolerated-foreign <liste>` gilt als bestanden, wenn

- der **verwaltete Teil** (Modelleinträge, **inkl. der `base`-Einträge** — der
  IaC3-/pre-IaC4-Basis: `tagOwners` `tag:ia3`/`tag:ci` **und** die Basis-Regel
  `ci/member/admin → tag:ia3`) **exakt** matcht **inkl. Reihenfolge**
  (`acls`/`ssh`) — Zero-Delta **nur** des verwalteten Teils;
- der **dokumentierte Fremdbestand** (siehe `tolerated-foreign.json`)
  **positionsgenau** unverändert vorhanden ist — jeder Fremdbestand-Eintrag an
  **seiner** dokumentierten Position, in **genau der** dokumentierten Reihenfolge;
- **kein unerwarteter** Live-Eintrag existiert (Modell ∪ Toleranzliste).

**Verschränkung (Interleaving) ist zulässig:** Die Toleranzliste modelliert je
Abschnitt eine **geordnete Erwartung** (`layout`, Schema v2) aus `managed`- und
`foreign`-Positionen; verwaltete und fremde Einträge dürfen sich beliebig
abwechseln (Owner-Entscheid 2026-09-11, 20:24 UTC). Die Reihenfolge-Überwachung
bleibt **scharf**: Umsortierungen oder Einschübe rund um unsere Regeln fallen auf
(exit 1 mit Nennung des Eintrags + Position).

Tags (`tagOwners`) werden als **Zuordnung** verglichen (Reihenfolge irrelevant);
Formatierung, Kommentare und Trailing-Kommas bleiben unberücksichtigt. **Byte**-
Gleichheit ist **nicht** das Kriterium (die Tailscale-API reserialisiert die
Policy). Jede Abweichung → **exit 1** mit Benennung des Eintrags.

Der **strikte** Null-Diff (`--verify` **ohne** `--tolerated-foreign`, „Modell ≡
Live, kein Fremdbestand“) bleibt verfügbar.

### Positionsgenaue Modellierung (M2-Finding behoben, Owner-Entscheid 2026-09-11 20:24 UTC)

Der **reale** Live-Aufbau ist **verschränkt**: `acls` =
`[verwaltet 0–6] [IaC3-Selbstregel 7] [Konsolen-Block 8–11] [IaC3 12–14]
[energie-read 15] [ksem-read 16]` — die IaC3-Selbstregel steht **zwischen**
den verwalteten Einträgen; mit `energie-read` (Position 15) und `ksem-read`
(Position 16, Owner-Go-Portumfang 2026-09-16 04:28) stehen die
verwalteten Einträge am Ende, **nach** dem IaC3-Fremdbestand. Das frühere
Block-Positions-Modell (`position` `start`/`end`) konnte das nicht abbilden und
meldete fälschlich eine Reihenfolge-Abweichung (**M2-Finding**, 19:52 UTC).

Mit dem Owner-Entscheid **20:24 UTC („1“)** ist der Fremdbestand **positionsgenau**
modelliert (`acl/tolerated-foreign.json`, Schema v2, geordnetes `layout`).
Verschränkung ist damit erlaubt; das Werkzeug geht **nicht** mehr von einem Block
aus. Der `--verify` gegen den eingefrorenen **POST-APPLY**-Export
(`acl-live-export-20260912-post-ksem.json`, sha256 `b7c7b2d4…`) ist damit
**grün** (exit 0): verwalteter Teil exakt (inkl. `energie-read` + `ksem-read`),
Fremdbestand 5/5 positionsgenau vorhanden/unverändert, kein unerwarteter Eintrag,
Reihenfolge ok.

**POST-APPLY 2026-09-20 (`shelly-read`):** Der Anker wurde auf den neuen Export
`acl-live-export-20260920T153225Z.hujson` (sha256 `09a46eb6…e807`,
2026-09-20T15:32:26Z, Run 35519890380) nachgezogen; das positionsgenaue `layout`
wuchs um EIN `managed`-Token (acls 17 → 18). Der `--verify --tolerated-foreign`
gegen diesen Export ist **grün (exit 0)**: verwalteter Teil exakt (inkl.
`shelly-read`), IaC3-Fremdbestand **5/5** positionsgenau, Reihenfolge ok,
**Pending = 0**.

**POST-APPLY 2026-09-23 (`goe-read`):** Der Anker wurde auf den neuen Export
`acl-live-export-20260923T101428Z.hujson` (sha256 `31fb6d91…d8e6`,
2026-09-23T10:14:28Z, Run 35847628450) nachgezogen; das positionsgenaue `layout`
wuchs um EIN `managed`-Token (acls 18 → 19) — `goe-read` an Live-Position 17
(zwischen `ksem-read` und `shelly-read`). Der `--verify --tolerated-foreign`
gegen diesen Export ist **grün (exit 0)**: verwalteter Teil exakt (inkl.
`goe-read`), IaC3-Fremdbestand **5/5** positionsgenau, Reihenfolge ok,
**Pending = 0**.

## Fremdbestand (nicht von IaC4 verwaltet)

Owner-Entscheid 2026-09-11 (19:41 UTC): **„IaC3 nicht übernehmen“** — die
IaC3-Einträge (`tag:ia3`-Regeln + SSH admin/member/ci → `tag:ia3`) sind **eigene
Zuständigkeit** und werden **nicht** ins Modell aufgenommen; sie bleiben als
**dokumentierter Fremdbestand** in `tolerated-foreign.json` (Gruppe `iac3`,
aktiv toleriert, **5 Einträge**).

> **Abgrenzung (präzise):** **verwaltet** = IaC3-/pre-IaC4-`base` (`tagOwners`
> `tag:ia3`, `tag:ci` + Basis-`acl` `ci/member/admin → tag:ia3`) **+** IaC4 **+**
> HA-Regeln 1–7 **+** die Konsolen-Einträge **+** `ksem-read` (nach Ablösung der
> temporären `ksem-port-probe`); **toleriert** = die **5 übrigen
> IaC3-*Regeln*** (4 `acls` + 1 `ssh`). Es ist also **nicht** der *gesamte*
> IaC3-Altbestand toleriert: die `base`-Einträge sind verwaltet und werden
> **strenger** geprüft (als `missing`/`changed`, nicht „toleriert“).

Owner-Entscheid 2026-09-11 (19:52 UTC): **„Ja“** — die **vier Konsolen-Einträge**
(Regel-1-Cluster `owner` ↔ `tag:ha`, aus der Admin-Konsole) wurden **ins Modell
übernommen** (Gruppe `console-owner`, live) und sind damit **verwalteter Bestand**.
Der Eintrag `owner → 192.168.2.0/24:*` (zweites Heimnetz) bleibt **ausdrücklich
bestehen** und ist künftig modellverwaltet — eine spätere Entfernung wäre eine
eigene, bewusste Änderung. Der frühere Platzhalter `owner-decision-pending` ist
entfallen.

> **Sicherheits-Eigenschaft:** Der Applier liest die **Live-Policy**, fügt **rein
> additiv** ein und schreibt zurück. Er schreibt **nie** das Modell als
> Gesamtdatei über die Live-Policy — sonst würden die nicht übernommenen
> Einträge **gelöscht** (Pre-POST-Guard `semantic_additivity` + Post-POST-Verify).
> **Risiko:** `tag:ia3 → 192.168.0.0/24` gewährt Zugriff ins Heimnetz (siehe
> Backlog-Issue #141).

## IaC4-first (Übergang, Owner-Entscheid F3/F6)

Der Applier erzwingt für die HA-Gruppen die **IaC4-Baseline** (`tag:ia4`) als
semantische Vorbedingung (aus HA-PR #54 übernommen). Neue Einträge werden an
ihrer **Modell-Position** eingefügt (Regel-Reihenfolge bleibt erhalten). Der
HA-Apply-Weg bleibt bis zur **Sperre nach** dem IaC4-Apply offen und wird danach
deaktiviert (nicht gelöscht).

## Bedienung

```bash
# Modell-Gates prüfen (offline)
python3 scripts/ensure-acl.py --check-model

# Semantischer Soll/Ist-Diff (read-only, kein POST)
TS_TAILNET=… TS_API_KEY=… python3 scripts/ensure-acl.py --dry-run

# Null-Diff-Verifikation (exit != 0 bei Drift; semantisch inkl. Regel-Reihenfolge)
TS_TAILNET=… TS_API_KEY=… python3 scripts/ensure-acl.py --verify

# Null-Diff reproduzierbar gegen einen exportierten Live-Stand (Datei + SHA256)
python3 scripts/ensure-acl.py --verify acl/live-export-<sha8>.hujson

# Verify MIT Fremdbestand-Toleranz (M3-Gate, positionsgenau): verwalteter Teil exakt
# + dokumentierter Fremdbestand positionsgenau unverändert (Verschränkung zulässig)
python3 scripts/ensure-acl.py --verify acl/live-export-<sha8>.hujson \
    --tolerated-foreign acl/tolerated-foreign.json

# Inventar: rohe Live-huJSON + SHA256 (read-only GET, gewinnt den fehlenden
# versionierten Ist-Stand)
TS_TAILNET=… TS_API_KEY=… python3 scripts/ensure-acl.py --export --out acl/live.hujson

# Selektiver, additiver Apply (nur nach Dry-Run + Review + Owner-Go)
TS_TAILNET=… TS_API_KEY=… python3 scripts/ensure-acl.py --rules iac4 --confirm APPLY-ACL

# Offline-Tests (kein Netz, kein POST)
python3 acl/tests/offline_tests.py
```

> **Roh-Export wird nicht versioniert** (Owner-Entscheid 2026-09-11, Entscheid 3):
> Der rohe Live-Export ist **kein** Repo-Artefakt. Er wird per Workflow
> `00-acl-apply.yml` (`export=true`) als **Artefakt** erzeugt/abgerufen und als
> Kopie im Workspace eingefroren; `.gitignore` schließt `acl/live*.hujson` aus.
> Beleg sind SHA256 + Zeitstempel (Artefakt `acl-export-info.txt`).

## Governance

- Ein ACL-Apply läuft **nie automatisch** — manuell über
  `.github/workflows/00-acl-apply.yml` (`confirm=APPLY-ACL`, `dry_run`, `rules`).
  Der Legacy-Trigger in Workflow 01 (`01-tailscale-terraform.yml`) ist **entfernt**
  (Entscheid 1): Workflow 01 löst **keinen** `tag:ia4`-Apply mehr aus.
- Jeder Apply: Wirkungs-Analyse (`--dry-run`) + Review (Autor ≠ Reviewer) +
  ausdrückliche Owner-Zustimmung.
- Der Applier ist **rein additiv** (bestehende Zeilen werden nie verändert/entfernt)
  mit Backup + Auto-Rollback bei Verifikationsfehler.

## Bekannte Lücke (geschlossen 2026-09-11)

Ohne gültigen `TAILSCALE_API_KEY` (IaC4-Key seit 2026-07-31 **401**) und ohne
rohen Live-Export war die **Null-Diff-Verifikation** ([Runbook](../docs/workflows/acl-migration-runbook.md)
M3) nicht ausführbar. **Beide Voraussetzungen sind mit 2026-09-11 geschlossen:**
Key erneuert (V1) und roher Live-Export liegt vor (V2) — Anker
`acl-live-export-20260912-post-ksem.json` (sha256 `b7c7b2d4…`), s. o. Seit dem
POST-APPLY `shelly-read` (2026-09-20) ist der Anker
`acl-live-export-20260920T153225Z.hujson` (sha256 `09a46eb6…e807`), s. o.

Der Soll/Ist-Bestand (Modell-Soll + Fixture `tests/fixtures/live-reconstructed.hujson`)
war eine **Run-Log-Rekonstruktion** (kein roher Export) und ist durch den **rohen
Export + `--verify`** bestätigt/ersetzt.
