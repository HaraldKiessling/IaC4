# Runbook: vps-prod Rettung bei OOM / Unerreichbarkeit

Stand: 2026-12-03 · Workflow: `.github/workflows/07-prod-rescue.yml`

## Symptom

- Konsole zeigt `Out of memory: Killed process … (MainThread)`; `MainThread` ist der
  Node-Worker (`/app/dist/process/spawn-broker/worker.js`) der OpenClaw-Container.
- `vps-prod` ist im Tailnet offline (`lastSeen` alt), SSH laeuft ins Timeout.
- `free -m` auf dem Host: RAM fast voll, Swap fast voll.

## Warum kein direkter SSH-Zugriff

UFW erlaubt Port 22 ausschliesslich aus `100.64.0.0/10` (Tailscale). Ist `tailscaled`
auf dem Host tot oder haengt der Host im Swap-Thrash, ist **kein** SSH moeglich – auch
nicht aus einem GitHub-Runner. Dann hilft nur die Provider-Konsole.

## Ablauf

1. **Provider-Konsole: Reboot.** Das ist der einzige Weg, wenn der Knoten offline ist.
2. Nach dem Boot: Workflow mit `mode=diagnose` starten (read-only). Prueft Tailscale,
   SSH, Speicher, Container, OOM-Historie und legt die Evidenz als Artifact ab.
3. `mode=stabilize` mit `keep=oc1`: stoppt oc2/oc3 (und optional `ollama`), damit der
   Host Luft bekommt. `restart: unless-stopped` startet manuell gestoppte Container
   nicht von selbst wieder.
4. `mode=restore`: startet oc1 → oc2 → oc3 einzeln, jeweils nur wenn
   `MemAvailable > 1200 MiB`, und prueft nach 20 s den Status.
5. `mode=limits` **nach** dem Wiederanfahren erneut ausfuehren: frische Container
   starten mit niedriger Auslastung, der 70-%-Guard greift dann nicht. Vorher
   `limits` nur auf bereits laufende Container (z. B. oc1) anwenden.

## Eingaben

| Eingabe | Bedeutung |
| --- | --- |
| `target` | `prod` (Default) oder `dev` |
| `mode` | `diagnose` (Default, read-only), `stabilize`, `limits`, `restore` |
| `keep` | Bei `stabilize` laufend lassen, CSV, Default `oc1` |
| `also_stop` | `none` (Default), `ollama`, `code-server` |
| `memory_mb` | Bei `limits`: Limit je Container, 512–8192, Default 1536 |
| `confirm` | Schreibende Modi: `RESCUE-PROD` bzw. `RESCUE-DEV` |

## Sicherungen

- Standard ist `diagnose`; jede Schreiboperation braucht `confirm=RESCUE-<TARGET>`.
- Schreibende Modi laufen nur, wenn `github.actor == HaraldKiessling`.
- Der Tailscale-API-Token wird **nicht** nach `GITHUB_ENV` geschrieben (Issue #194);
  er bleibt in dem Step, der die VPS-IP ermittelt.
- Nicht erreichbarer Host ⇒ **roter** Lauf, keine stillen `|| true`-Erfolge.
- Evidenz liegt als Artifact `rescue-evidence-*` (14 Tage).

## Grenzen

- `docker update` ist nur zur Laufzeit gueltig. Dauerhaft hilft nur `mem_limit` im
  Compose-Template plus Deploy (separater PR).
- Ein Reboot ist nicht Teil des Workflows: ohne Provider-API und ohne laufendes
  `tailscaled` gibt es keinen SSH-Pfad zum Ausloesen.
- Der Runner braucht `tag:ci`; die ACL erlaubt `tag:ci → tag:ia4` fuer
  `deploy-user` (siehe `acl/tailscale-acl.hujson`).

## Nach dem Vorfall

- `memory_mb` dauerhaft ins Compose-Template (Follow-up-PR).
- OOM-Alarm/Monitoring (T-003) und `lastSeen`-Alter als Metrik.
- Pruefen, ob drei OC-Instanzen auf prod wirklich noetig sind.
