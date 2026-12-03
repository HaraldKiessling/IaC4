# OOM-Analyse 2026-12 und Ressourcen-Limitierung

> Analyse zum Host-OOM auf `vps-prod` (2026-12-01) und den wiederkehrenden Kills am
> 21./22.11. Entscheidung und Limit-Matrix: [ADR-028](../adr/ADR-028-container-ressourcenlimits.md).
> Testphase: [testphase-services-aus.md](../workflows/testphase-services-aus.md).

## 1. Zeitlinie

| Zeit (UTC) | Ereignis | Beleg |
| --- | --- | --- |
| 2026-11-21 20:36 | prod: 5,2 GiB RAM + 3,1 GiB Swap belegt, oc1 1,07 GiB, `memory.max=max` | `diag-oc-state` 44947057287 |
| 2026-11-22 11:06 | prod: 5,6 GiB RAM + 3,3 GiB Swap, oc1 0,93 GiB | `diag-oc-state` 45015562522 |
| 2026-11-22 20:51–23:25 | mehrere `services`-Deploys auf prod (Ollama/Qdrant/code-server) | Workflow 04 |
| 2026-11-28 08:34–08:44 | prod-Diagnose: SSH-Timeouts auf allen Kommandos | `diag-oc-state` 46126486753/46126860126/46127206182 |
| 2026-12-01 09:42 | letzter erfolgreicher `openclaw`-Deploy auf prod | Run 46619146292 |
| 2026-12-01 20:42 | **letzter Tailscale-Kontakt von vps-prod** | Devices-API |
| 2026-12-02 17:23–17:27 | `oc-power` stop/start fuer prod oc1/oc2/oc3 meldet `success`, aber die SSH-Kommandos liefen in Timeout (`\|\| true`) → No-Op; nur die `all`-Runs sind rot | Runs 46933258618 … 46933383261 |
| 2026-12-03 00:17 | Rescue-Diagnose: alle SSH-Kommandos Timeout | Run 47001929927 |
| 2026-12-03 00:33 | Rescue-Diagnose prod: rot, `lastSeen` 27,8 h alt | Run 47004249045 |
| 2026-12-03 06:32 | DEV: oc3/oc4 gestoppt, danach Platzhalter bereinigt | Runs 47050293337, 47051796709 |
| 2026-12-03 06:44 | DEV: 2,9 GiB frei, Swap 2,4/4,0 GiB, nur oc1/oc2 | Run 47052259945 |

## 2. Container-Inventar (Ist)

### DEV (nach Testphase, 2026-12-03 07:43)

| Container | Status | RAM |
| --- | --- | --- |
| `openclaw-oc1` | Up, healthy | 1,45 GiB |
| `openclaw-oc2` | Up, healthy | 2,8 GiB |
| `openclaw-oc3` | Exited (0) | – |
| `openclaw-oc4` | entfernt (Pilot-Rest) | – |
| `ollama` | Exited (0), gestoppt 07:43 (vorher Up 4 Monate) | – |
| `qdrant` | Up | – |
| `code-server` | Up | – |
| `traefik` | Up | – |
| `homeassistant`, `evcc`, `mosquitto` | Up, nicht IaC4-verwaltet | – |

DEV ist nicht nur der OC-Stack: Home Assistant, evcc und mosquitto laufen mit und
verschieben die RAM-Bilanz. Die Budget-Szenarien in ADR-028 beziehen sich auf PROD.

### PROD (Soll nach Reboot)

| Container | Status | RAM-Limit |
| --- | --- | --- |
| `openclaw-oc1/oc2` | laufen | keins |
| `openclaw-oc3` | laeuft, wird per Deploy gestoppt | keins |
| `ollama` | laeuft, wird per `services`/Rescue gestoppt | 4 GiB, kein Swap-Limit |
| `qdrant` | laeuft | keins |
| `code-server` | laeuft | keins |
| `traefik` | laeuft | keins |

## 3. Risikoanalyse je Container

| Container | Workload | Beobachtet | Risiko | Vorschlag |
| --- | --- | --- | --- | --- |
| `openclaw-oc1` | Node, 1 Agent | 0,9–1,5 GiB | waechst mit Session-Historie; kein Limit | `mem_limit 1536m`, Heap 1024 MiB |
| `openclaw-oc2` | Node, 4 Agents + Subagents | 2,3–2,8 GiB | hoechster Einzelverbraucher; kein Limit | `mem_limit 3072m`, `memswap 3584m`, Heap 1024 MiB |
| `openclaw-oc3` | Node, 4 Agents | 1,2–1,7 GiB | dritte Instanz ohne Limit | nur mit 16-GiB-Host; sonst aus |
| `ollama` | Go, nomic-embed | 0,3–1 GiB (Schaetzung) | 24h-Keep-Alive + Pre-Warm; 4-GiB-Limit ohne Swap-Limit = bis 8 GiB RAM+Swap | `mem_limit 2048m`, `memswap 2560m`, Keep-Alive 5m, parallel 1 |
| `qdrant` | Rust, HNSW | 0,2–0,5 GiB | Index/Payload im RAM, kein Limit | `mem_limit 512m` |
| `code-server` | Node | 0,2–0,4 GiB | Node-Heap, kein Limit | `mem_limit 512m`, Heap 384 MiB |
| `traefik` | Go-Proxy | < 0,1 GiB | gering | `mem_limit 128m` |

## 4. Versteckte Limitierungen

1. **`mem_limit` ohne `memswap_limit`:** Docker erlaubt dann 2× als RAM+Swap. Bei
   Ollama 4 GiB → 8 GiB Gesamtbudget. Auf einem Host mit 4 GiB Swap ist das der
   schnellste Weg in den Swap-Thrash.
2. **Node-Default-Heap:** Ohne `--max-old-space-size` kann ein Node-Prozess mehrere GiB
   belegen, bevor der GC eingreift. Das Container-Limit ist der einzige Backstop.
3. **`vm.swappiness=60`:** fruehes Swappen; unter Druck verhungern `sshd`/`tailscaled`.
4. **`OOMScoreAdjust`:** Systemdienste sind nicht geschuetzt; der Kernel kann sie treffen.
5. **`restart: unless-stopped`:** OOM-Kill → Neustart → OOM, ohne Backoff.
6. **Log-Rotation:** nur Ollama/Traefik haben `json-file`-Limits; die anderen koennen
   die Disk fuellen.
7. **Qdrant:** keine RAM-Grenze fuer HNSW/Payload.

## 5. Loesungsvorschlaege

### P1 – Testphase (umgesetzt, DEV)

- oc3/oc4/Ollama aus. Ergebnis DEV: ~1,9 GiB zusaetzlich frei und ~1,1 GiB Swap
  freigegeben (gegenueber 00:30). Ollama wurde am 07:43 separat gestoppt (Run 47060179580).
- PROD: nach Reboot `playbook=services` (Ollama) und `playbook=openclaw` (oc3).
  `07-prod-rescue` ist nach Merge von #207 eine Alternative.

### P2 – Limits und Heap-Caps (empfohlen, naechster PR)

- Compose: `mem_limit`, `mem_reservation`, `memswap_limit` je Service.
- `NODE_OPTIONS=--max-old-space-size=1024` (OpenClaw), `384` (code-server).
- Ollama: `KEEP_ALIVE=5m`, `NUM_PARALLEL=1`, `MAX_LOADED_MODELS=1`.
- Werte als `group_vars`-Variablen, damit pro Target anpassbar.

### P3 – Monitoring/Alerting (T-010, OOM/RAM; T-003 allgemein)

- Alarm bei `MemAvailable < 1 GiB`, Swap > 80 %, OOM-Zaehler > 0, `lastSeen` > 15 min.
- Der Rescue-Workflow `07` liefert die Evidenz; ein Cron-Job kann ihn taeglich
  read-only ausfuehren.

### P4 – Host-Haertung

- Swap 8 GiB, `vm.swappiness=10`.
- `OOMScoreAdjust=-900` fuer `sshd` und `tailscaled` (Schutz vor Lockout).
- Log-Rotation (`max-size: 10m`, `max-file: 3`) fuer alle Container.

### P5 – Kapazitaetsentscheidung

- 7,7 GiB: maximal 2 OCs, Ollama nur aus oder mit 1 OC.
- 16 GiB: 3 OCs + Ollama mit den Limits aus ADR-028.

## 6. Verifikation

```bash
# Limits
docker inspect -f '{{.Name}} mem={{.HostConfig.Memory}} swap={{.HostConfig.MemorySwap}}' $(docker ps -aq)
# Ist-Verbrauch
docker stats --no-stream
# Host
free -m; swapon --show; sysctl vm.swappiness
# OOM
sudo journalctl -k --since '-2 hours' | grep -iE 'out of memory|killed process'
```

## 7. Offene Punkte

- Limit-Werte von Harald bestaetigen (oc2 3072 MiB vs. 2,8 GiB beobachtet).
- Entscheidung 2 OCs / 7,7 GiB oder Host-Upgrade.
- `NODE_OPTIONS`-Vererbung an OpenClaw-Worker auf DEV testen.
- BDD O1-O3 (Ollama) waehrend der Testphase skippen.
