# ADR-028: Container-Ressourcenlimits und OOM-Schutz

- **Status:** Angenommen (Harald 2026-12-14: feste Speichergrenzen umsetzen; Werte wie Empfehlung)
- **Datum:** 2026-12-03
- **Kontext:** Host-OOM auf `vps-prod` am 2026-12-01, wiederkehrende Kills am 2026-11-21/22.
- **Betrifft:** ADR-022 (Ollama-Limits), ADR-025 (OpenClaw-Container), ADR-017 (Pinning).

## Kontext

`vps-prod` hat 7,7 GiB nutzbaren RAM und 4 GiB Swap. Am 2026-12-01 20:42 UTC wurde der
Host im Tailnet offline; die Konsole zeigte wiederholt:

```
Out of memory: Killed process … (MainThread) … oom_score_adj:1000
```

`MainThread` ist der Node-Worker der OpenClaw-Container
(`/app/dist/process/spawn-broker/worker.js`) [I]. Die Kills treffen also die
OpenClaw-Prozesse, nicht einen Fremddienst.

Messungen [I]:

| Zeit | RAM belegt | RAM frei | Swap belegt | Quelle |
| --- | --- | --- | --- | --- |
| 2026-11-21 20:36 | 5,2 GiB | 0,9 GiB | 3,1 / 4,0 GiB | `diag-oc-state` prod/oc1 |
| 2026-11-22 11:06 | 5,6 GiB | 1,0 GiB | 3,3 / 4,0 GiB | `diag-oc-state` prod/oc1 |
| 2026-12-02 ~17:30 | – | – | – | OC1/OC2/OC3 einzeln gestoppt/gestartet |
| 2026-12-03 00:17 | Host nicht erreichbar | – | – | SSH-Timeouts, `lastSeen` 01.12. 20:42 |
| 2026-12-03 06:44 (dev) | 5,0 GiB | 2,9 GiB | 2,4 / 4,0 GiB | nach Testphase, nur oc1+oc2 |

Der Ist-Zustand der Limits [I]:

| Container | RAM-Limit | Swap-Limit | Reservation | Anmerkung |
| --- | --- | --- | --- | --- |
| `openclaw-oc1/2/3` | **keins** (`memory.max = max`) | keins | keins | 0,9–2,8 GiB je Instanz beobachtet |
| `ollama` | 4 GiB | **keins explizit** | 2 GiB | `KEEP_ALIVE=24h`, Pre-Warm |
| `qdrant` | keins | keins | keins | HNSW-Index im RAM |
| `code-server` | keins | keins | keins | Node-Prozess |
| `traefik` | keins | keins | keins | Proxy |

Nur Ollama hat ein Limit. Alles andere kann den Host-Speicher unbegrenzt belegen; der
Kernel-OOM-Killer entscheidet dann global, wen er tötet.

## Entscheidungsfrage

Wie werden die Container so begrenzt, dass ein einzelner Dienst den Host nicht mehr in
den OOM zieht – ohne den Betrieb unnötig einzuschränken?

## Optionen

### A: Pro-Container-Limits + Node-Heap-Caps + Ollama-Tuning (Empfehlung)

- `mem_limit`, `mem_reservation`, `memswap_limit` je Compose-Service.
- `NODE_OPTIONS=--max-old-space-size=…` für Node-Services, damit der GC vor dem
  cgroup-Limit greift.
- Ollama: `KEEP_ALIVE` runter, `NUM_PARALLEL=1`, `MAX_LOADED_MODELS=1`, Swap-Limit.
- **Fachlich:** Der OOM-Kill bleibt im Container-Cgroup; Host, `sshd` und `tailscaled`
  bleiben handlungsfähig. Kein Lockout mehr.
- **Risiko:** Ein zu niedriges Limit killt den Container. Gegenmaßnahme: Limits aus
  Messwerten ableiten, 20–30 % Puffer, Rollback über group_vars.

### B: Nur Instanzen reduzieren, keine Limits

- **Fachlich:** Wirkt sofort (weniger Verbraucher), aber jeder verbleibende Container
  kann weiterhin den Host füllen. Kein Schutz gegen einen einzelnen Ausreißer.
- **Bewertung:** notwendige, aber nicht hinreichende Maßnahme. In der Testphase bereits
  umgesetzt (oc3/oc4/Ollama aus).

### C: Host vergrößern (16 GiB)

- **Fachlich:** Einfachste Lösung, beseitigt aber nur den Druck, nicht die Ursache.
  Ohne Limits bleibt ein einzelner Leak ein Risiko.
- **Bewertung:** sinnvoll, wenn drei OCs + Ollama dauerhaft gebraucht werden; teurer
  und keine Sofortmaßnahme.

### D: Nichts ändern

- **Bewertung:** verworfen. Der Vorfall hat den Host 27+ Stunden offline genommen.

## Empfehlung

**Option A, kombiniert mit B für die Testphase.** Konkrete Limits (7,7-GiB-Host):

| Container | `mem_limit` | `mem_reservation` | `memswap_limit` | Begründung |
| --- | --- | --- | --- | --- |
| `openclaw-oc1` | 3072 MiB | 512 MiB | 3584 MiB | Vanilla, 1 Agent; 1,2–1,5 GiB beobachtet, DEV 2026-12-14 1,68 GiB [I] (`diag-oc-state` dev/oc1, Run 49199062334, vor dem Abschalten) → erst 2048, nach PROD-OOM beim Deploy-Start 2026-12-14 3072 (Owner, urspr. 1536) |
| `openclaw-oc2` | 3072 MiB | 1024 MiB | 3584 MiB | 4 Agents; 2,3–2,8 GiB beobachtet → 3 GiB + Puffer |
| `openclaw-oc3` | 3072 MiB | 512 MiB | 3584 MiB | nur wenn aktiv; auf 7,7 GiB nicht mit oc1+oc2 |
| `ollama` | 2048 MiB | 512 MiB | 2560 MiB | nomic ~0,3–1 GiB; 24h-Keep-Alive war der Treiber |
| `qdrant` | 512 MiB | 128 MiB | 768 MiB | 3072d-Collection klein, HNSW im RAM |
| `code-server` | 512 MiB | 128 MiB | 768 MiB | Node; Heap-Cap 384 MiB |
| `traefik` | 128 MiB | 64 MiB | 192 MiB | Proxy |

`memswap_limit` ist Pflicht: Ohne expliziten Wert gilt bei gesetztem `mem_limit`
`2 × mem_limit` als Gesamtlimit (RAM + Swap) [V: Docker Resource Constraints].
Bei Ollama wären das 8 GiB – mehr als der Host-Swap.

### Budget-Szenarien

| Szenario | Summe (inkl. ~1,0 GiB Host) | Headroom auf 7,7 GiB |
| --- | --- | --- |
| Testphase: oc1 + oc2 + qdrant + code-server + traefik | ~7,6 GiB | ~0,1 GiB |
| Ein OC + Ollama + Rest | ~6,6 GiB | ~1,1 GiB |
| Zwei OCs + Ollama | ~9,6 GiB | **negativ (~ -1,9 GiB)** |
| Drei OCs + Ollama (alter Zustand) | ~12,1 GiB | **negativ (~ -4,4 GiB)** |

Gerechnet 2026-12-14 mit OpenClaw 2560 MiB; mit 3072 MiB je OC (Owner-Vorgabe, unten)
liegt jede Zeile um 0,5 GiB je Default-OC hoeher. Die Werte sind
Summen der Obergrenzen (Worst Case, alle Container gleichzeitig am Limit), keine
Reservierungen; der gemessene Verbrauch liegt darunter (PROD oc1 2026-11: 0,9–1,07 GiB;
2026-12-14 vor Rollout 1,75 GiB, diag Run 49225471729).

DEV ab 2026-12-14 (Issue #221): zusaetzlich oc1, Qdrant und Code-Server aus, damit
3 HA-Vorschau-Instanzen Platz haben. Vorher gemessen 2,0 GiB verfuegbar (Runs
49199062334, 49199064823); Nachher-Messung im Issue.

Daraus folgt: Auf 7,7 GiB sind **zwei OCs plus Ollama** nicht moeglich. Entweder
Ollama aus (dann ~0,1 GiB Worst-Case-Headroom, unter der Alarmschwelle < 1 GiB aus P3)
oder nur ein OC (dann ~1,1 GiB). Der Worst Case setzt voraus, dass alle Container
gleichzeitig am Limit sind; Swap (PROD 4 GiB) puffert zusaetzlich.

Drei OCs + Ollama brauchen 16 GiB.

**Owner-Vorgabe (Harald 2026-12-14):** je OpenClaw-Instanz auf DEV und PROD gleich 3072 MiB
(`memswap` 3584 MiB, Default in `all.yml`); auf vps-prod laufen ausser den OCs nur eine
HA-Instanz (1-GiB-Limit) und keine Runner.
Gemessen (diag Run 49236184242): oc1 1,26, oc2 1,53, HA 0,65 GiB; Qdrant/code-server je
~10 MiB, Ollama lief noch (14 MiB, 4-GiB-Limit). **Summe der Limits** (Worst Case):
3+3 (OCs) + 1 (HA) + 1,1 (Qdrant/code-server/Traefik) + 1 Host = ~9,1 GiB auf 7,7 GiB, also
~-1,4 GiB; solange Ollama laeuft, mehr; evcc/mosquitto ohne Limit kommen dazu. Damit sind die
Limits auf PROD bewusst ueberbucht: sie schuetzen gegen einen einzelnen Ausreisser, aber nicht,
wenn mehrere Container gleichzeitig nahe am Limit sind. Dann droht wieder Host-Druck bis
Swap-Thrash/Host-OOM mit Lockout-Risiko fuer sshd/tailscaled (Vorfall 2026-12-01).
Gegenmittel: realer Verbrauch liegt weit darunter (zusammen ~3,6 GiB), Swap-Polster 8 GiB,
Ollama per `services`-Deploy entfernen (Vorbedingung). Fachliche Abwaegung: Harald.

**Lehre PROD-Rollout 2026-12-14:** Das Limit gilt fuer den ganzen Container-Cgroup.
Waehrend das Gateway frisch startet, laufen im selben Cgroup weitere Prozesse des Deploys:
Health-Gate-CLI-Execs (`openclaw`, ~0,29 GiB) und nach jedem Recreate npm-Installationen
(Bitwarden-CLI; bei Frisch-Install zusaetzlich QMD/GDrive-MCP/DDG). Mit 2048 MiB wurde
oc1 zweimal per memcg-OOM beendet (diag Run 49226880630: Gateway 1,58 GiB anon +
CLI 0,29 GiB beim Kill; tatsaechlicher Bedarf >= 2,0 GiB, darueber unbekannt). Der Host
blieb stabil. Limits deshalb aus Startspitze **plus** Deploy-Prozessen ableiten, nicht nur
aus dem Ruhe-RSS. Ob 3072 MiB reicht, ist [A], bis `memory.peak` nach dem naechsten Deploy vorliegt.

## Versteckte Limitierungen, die OOM auslösen können

1. **Docker-Swap-Default:** `mem_limit` ohne `memswap_limit` erlaubt 2× als RAM+Swap [V].
   Ollama konnte so bis 8 GiB (4 RAM + 4 Swap) belegen.
2. **Node-Heap-Default:** Auf 64-bit liegt `--max-old-space-size` im Bereich mehrerer
   GiB [V: Node CLI]. Ein einzelner OpenClaw- oder code-server-Prozess kann damit weit
   über ein sinnvolles Container-Limit wachsen, bevor der GC eingreift.
3. **`vm.swappiness=60` (Default):** Der Host swappt früh; unter Druck entsteht
   Swap-Thrash, der Host wird langsam und `tailscaled`/`sshd` verhungern.
4. **Kein OOM-Schutz für Systemdienste:** `sshd` und `tailscaled` haben kein
   `OOMScoreAdjust`; ein Host-OOM kann sie treffen → Lockout trotz laufendem Host.
5. **`restart: unless-stopped` ohne Limit:** OOM-Kill → sofortiger Neustart → erneuter
   OOM. Das erklärt die wiederholten Kills im Screenshot.
6. **Fehlende Log-Rotation:** Nur Ollama und Traefik haben `json-file`-Limits. Die
   anderen Container können die Disk füllen (kein RAM-OOM, aber ein verwandter
   Betriebsfehler).
7. **Qdrant ohne RAM-Budget:** HNSW + Payload liegen im RAM; ohne Limit kann eine
   große Collection den Host füllen.

## Konsequenzen

- Jeder Container hat ein hartes RAM- und Swap-Budget; OOM bleibt im Cgroup.
- `NODE_OPTIONS` wird je Node-Service gesetzt; bei mehreren Worker-Prozessen ist das
  Container-Limit der Backstop.
- Ollama verliert RAM, wenn es nicht genutzt wird (`KEEP_ALIVE=5m`), statt 24 h resident.
- Die Testphase (oc3/oc4/Ollama aus) bleibt der erste Schritt; Limits sind der zweite.
- Monitoring (T-010, OOM/RAM/`lastSeen`) wird zur Pflicht; T-003 bleibt der allgemeine
  Monitoring-Debt. Ohne Alarm sieht man den naechsten Anstieg erst beim Ausfall.

## Worst-Case / Rollback

- **Worst-Case:** Ein Limit ist zu knapp → der Container wird im Cgroup gekillt.
  Rollback: Wert in `group_vars` erhöhen (oder `mem_limit` entfernen) und Deploy.
  Es gehen keine Daten verloren; die Bind-Mounts bleiben.
- **Worst-Case:** `docker update` zur Laufzeit (Rescue-Workflow) wird angewendet, aber nicht
  persistiert. Nach einem Recreate gilt wieder die Compose-Definition.
- **Rollback der Testphase:** `ollama_enabled: true`, `openclaw_disabled_containers: []`,
  oc3 `enabled: true` + Deploy.

## Evidenz

- `[I]` Screenshot 2026-12-03: Kernel-OOM, `(MainThread)`, `oom_score_adj:1000`.
- `[I]` `diag-oc-state` prod/oc1, Runs 44947057287 (21.11.) und 45015562522 (22.11.):
  RAM/Swap-Verbrauch, `HostConfig.Memory=0`.
- `[I]` `07-prod-rescue` dev/oc1, Run 47052259945: nach Testphase 2,9 GiB frei.
- `[V]` Docker Resource Constraints: <https://docs.docker.com/engine/containers/resource_constraints/>
- `[V]` Compose `mem_limit`/`memswap_limit`: <https://docs.docker.com/reference/compose-file/services/#mem_limit>
- `[V]` Node `--max-old-space-size`: <https://nodejs.org/api/cli.html#--max-old-space-sizesize-in-mib>
- `[V]` Ollama FAQ (Keep-Alive, parallele Requests): <https://docs.ollama.com/faq>
- `[V]` Qdrant Configuration: <https://qdrant.tech/documentation/guides/configuration/>
- `[V]` systemd `OOMScoreAdjust`: <https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#OOMScoreAdjust=>

## Umsetzungsplan

1. **P1 (sofort):** Testphase oc3/oc4/Ollama aus (PR #209, DEV ausgerollt).
2. **P2 (kurzfristig):** Limits + Node-Heap + Ollama-Tuning in den Compose-Templates;
   Werte als `group_vars`-Variablen, Defaults wie oben.
   Limits umgesetzt (Issue #221): `mem_limit`/`mem_reservation`/`memswap_limit` fuer
   OpenClaw (Default + oc2-Override), Qdrant, code-server, Traefik; CI prueft Konsistenz
   (`validate-openclaw-templates.py`). Offen: `NODE_OPTIONS`-Heap-Caps (Vererbung an
   OpenClaw-Worker erst auf DEV testen) und Ollama-Tuning (Ollama ist aus).
3. **P3 (kurzfristig):** Monitoring/Alerting (T-010, OOM/RAM/`lastSeen`; T-003 allgemein): `MemAvailable`, Swap, OOM-Zähler,
   `lastSeen`; Alarm bei < 1 GiB frei.
4. **P4 (mittel):** Swap 8 GiB, `vm.swappiness=10`, `OOMScoreAdjust=-900` für
   `sshd`/`tailscaled`, Log-Rotation für alle Container.
   Swap-Teil umgesetzt (Issue #221): Rolle `vps-baseline`, Tag `swap`, Workflow 03
   `scope=swap`; Zusatzdatei `/swapfile2` (`vps_swap_extra_gb`, DEV 4 GiB = 8 GiB gesamt),
   `vm.swappiness=10` in `/etc/sysctl.d/90-ia4-swap.conf` (`vps_swappiness`, nur DEV gesetzt). Abbruch, wenn danach weniger
   als 5 GiB Platte frei waeren. Rueckweg: `swapoff /swapfile2`, fstab-Zeile und Datei entfernen.
5. **P5 (strategisch):** Entscheidung 2 OCs auf 7,7 GiB oder 16-GiB-Host für 3 OCs.

## Offene Punkte

- ~~Harald: Annahme der Limit-Werte~~ erledigt 2026-12-14 (Auftrag feste Speichergrenzen, PR #224).
- Limits fuer oc1, Qdrant, code-server sind auf DEV nicht pruefbar (dort aus); erster echter
  Test ist der PROD-Deploy (Pruefplan im PR #224).
- Harald: 2-OC-Grenze auf 7,7 GiB oder Host-Upgrade.
- Prüfen, ob `NODE_OPTIONS` von OpenClaw an alle Worker vererbt wird (Test auf DEV).
