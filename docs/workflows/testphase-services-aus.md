# Testphase 2026-12: oc3, oc4 und Ollama aus (DEV zusaetzlich oc1, Qdrant, Code-Server)

Ziel: RAM auf den VPS freigeben, bis die OOM-Lage stabil ist. Die Aenderung ist
deklarativ und mit einem Deploy reversibel.

## Umfang

| Komponente | dev | prod | Mechanik |
| --- | --- | --- | --- |
| `oc3` | aus | aus | `openclaw_instances[].enabled: false` + Cleanup-Task stoppt den Container |
| `oc4` | aus | aus (defensiv) | `openclaw_disabled_containers: [oc4]`, Cleanup no-op wenn nicht vorhanden |
| `ollama` | aus (lief seit 4 Monaten; gestoppt 2026-12-03 07:43) | aus | `ollama_enabled: false`; Rolle laeuft nicht, vorhandener Container wird gestoppt |
| `oc1` | aus (Issue #221, 2026-12-14) | an | `openclaw_instances[].enabled: false` (wie oc3) |
| `qdrant` | aus (Issue #221, 2026-12-14) | an | `qdrant_enabled: false`; Rolle laeuft nicht, vorhandener Container wird gestoppt, Volume bleibt |
| `code-server` | aus (Issue #221, 2026-12-14) | an | `code_server_enabled: false`; wie Qdrant |

## Erweiterung DEV fuer HA-Vorschauen (Issue #221)

Harald (2026-12-14): Auf vps-dev sollen 3 Home-Assistant-Vorschau-Instanzen
gleichzeitig laufen (je etwa 0,7 bis 1 GiB). Gemessen waren 2,0 GiB verfuegbar
(Runs 49199062334, 49199064823). Deshalb auf DEV zusaetzlich aus: oc1
(gemessen 1,7 GiB), Qdrant und Code-Server (geschaetzt 0,4 bis 0,9 GiB, ADR-028).
Ollama ist auf DEV ohnehin aus, der Zoo-Code-Index bekommt dort keine Embeddings.

Ausrollen DEV (beide Laeufe, Reihenfolge egal):

```bash
gh workflow run 04-service-deploy.yml -R HaraldKiessling/IaC4 \
  -f target=dev -f playbook=services
gh workflow run 04-service-deploy.yml -R HaraldKiessling/IaC4 \
  -f target=dev -f playbook=openclaw -f instance=oc2
```

`instance=oc1` ist danach ungueltig (fail-closed), deshalb `oc2`; der Cleanup-Task
stoppt oc1 unabhaengig vom Filter. Erwartbar rot in `04-bdd-tests` auf DEV:
Qdrant- und Code-Server-Szenarien sowie die oc1-Szenarien (der Workflow prueft fest
`oc1,oc2,oc3`, siehe Bekannte Nebenwirkung).

## Warum ueberhaupt

- Auf prod liefen drei OpenClaw-Instanzen ohne RAM-Limit; dazu Ollama mit
  `KEEP_ALIVE=24h` und vorgewärmtem `nomic-embed-text`.
- Die OC-Instanzen nutzen Ollama nicht: `openclaw_provider_models.ollama` hat
  keine Modelle, alle Agents laufen auf DeepSeek/Gemini, Memory ist QMD-lokal.
- oc3 ist die Benchmark-/Referenz-Instanz, kein Produktionspfad. oc4 war ein
  Pilot-Rest (Container seit Wochen gestoppt).

## Mechanik

- `enabled: false` allein beendet keinen laufenden Container. Deshalb gibt es in
  `ansible/roles/openclaw-gateway/tasks/main.yml` einen Cleanup-Task, der
  deaktivierte Instanzen und `openclaw_disabled_containers` stoppt.
- Bei `restart: unless-stopped` merkt sich Docker den manuellen Stop auch ueber
  einen Daemon-Neustart. Ein Reboot startet die Container daher nicht erneut.
- Ollama: `ollama_enabled: false` in `group_vars/vps-<target>.yml`. Die Rolle
  wird uebersprungen; `04-services.yml` stoppt einen vorhandenen Container.
- Ein spaeterer `services`-Deploy startet Ollama nicht wieder, solange
  `ollama_enabled: false` gesetzt ist.

## Ausrollen

DEV (autonom, Stand 2026-12-03; seit Issue #221 ist `instance=oc1` ungueltig,
aktueller DEV-Ablauf siehe Abschnitt "Erweiterung DEV fuer HA-Vorschauen"):

```bash
gh workflow run 04-service-deploy.yml -R HaraldKiessling/IaC4 \
  -f target=dev -f playbook=openclaw -f instance=oc1
```

`instance=oc1` verhindert einen Neustart von oc2 (laufende Agent-Session); der
Cleanup-Task laeuft unabhaengig vom Instanz-Filter und stoppt oc3/oc4.

PROD (nur Owner, nach Reboot und Tailscale-Rueckkehr):

```bash
# 1) Ollama stoppen (Rolle ist per ollama_enabled=false gated; qdrant/code-server
#    bleiben unveraendert, wenn ihre Config gleich ist)
gh workflow run 04-service-deploy.yml -R HaraldKiessling/IaC4 \
  -f target=prod -f playbook=services

# 2) oc3 stoppen (Cleanup im OpenClaw-Role)
gh workflow run 04-service-deploy.yml -R HaraldKiessling/IaC4 \
  -f target=prod -f playbook=openclaw -f instance=all
```

Reihenfolge `services` → `openclaw`: `playbook=openclaw` allein fasst Ollama nicht an.

## Verifizieren

```bash
# Container-Zustand inkl. gestoppter Instanzen
sudo docker ps -a --format 'table {{.Names}}\t{{.Status}}'
# Ollama
sudo docker ps -a --filter name=^ollama$
```

Erwartung je Target:

- **DEV:** `openclaw-oc2` laeuft; `openclaw-oc1`, `openclaw-oc3`, `ollama`, `qdrant`,
  `code-server` `Exited` (0) oder nicht vorhanden; `oc4` nicht vorhanden.
- **PROD:** `openclaw-oc1`/`oc2` laufen; `openclaw-oc3` `Exited`; `ollama` `Exited`;
  `oc4` nicht vorhanden (der defensive Eintrag ist ein No-op).

## Verifikation der Mechanik (2026-12-03, DEV)

- oc3 temporaer aktiviert: Run 47056889294, `Alle 1 Instanzen gesund: oc3`.
- Danach wieder deaktiviert und Cleanup gegen den **laufenden** Container: Run
  47057663410, `changed: openclaw-oc3`, `failed=0`. Zustand aus Run 47058256646:
  `Exited (0)`, Image `2026.11.4`, `mem=0`, `restarts=0` (kein Bare-Recreate).
- Filter-Guard: Deploy mit `instance=oc3` bei deaktivierter Instanz schlaegt jetzt
  fail-closed fehl (Run 47058442249) statt gruen als No-Op.
- Ollama auf DEV war entgegen der ersten Annahme installiert (`Up 4 months`); am
  2026-12-03 07:43 per `07 mode=stabilize also_stop=ollama` gestoppt (Run 47060179580,
  danach `Exited`).

## Rueckweg

1. `ansible/group_vars/vps-<target>.yml`: `ollama_enabled: true`,
   `openclaw_disabled_containers: []`, bei oc3 `enabled: true`; auf DEV zusaetzlich
   `qdrant_enabled: true`, `code_server_enabled: true` und oc1 `enabled: true`.
2. Deploy `playbook=openclaw` (oc3, auf DEV auch oc1) bzw. `playbook=services`
   (Ollama, auf DEV auch Qdrant und Code-Server).
3. Pruefen: Container laufen, `docker inspect` zeigt `RestartPolicy: unless-stopped`.

## Modul-Fallstrick (2026-12-03)

Der erste DEV-Lauf nutzte `community.docker.docker_container` mit `state: stopped`
und ohne `image`. Das Modul hat den Container dabei **neu erzeugt**: Status
`Created`, Image-ID statt Tag, keine Mounts. Die Daten lagen nicht im Container
(bind-Mounts `config/` und `workspace/`), aber die Container-Definition war weg.

Deshalb jetzt:

- laufende deaktivierte Container werden mit `docker stop` beendet (kein Modul);
- nie gestartete Platzhalter (`State.Status == created`) werden entfernt;
- beim Reaktivieren erzeugt Compose den Container frisch aus der Config.

## Naechster Schritt

Die Testphase entlastet den Host, beseitigt aber nicht die Ursache: unlimitierte
Container. Analyse und Limit-Matrix stehen in
[ADR-028](../adr/ADR-028-container-ressourcenlimits.md) und
[oom-analyse-2026-12](../plans/oom-analyse-2026-12.md). Umsetzung als eigener PR
(`mem_limit`, `memswap_limit`, Node-Heap-Caps, Ollama-Tuning).

## Bekannte Nebenwirkung

- `scripts/bdd/docker-traefik.bdd.ps1` testet O1-O3 (Ollama-API, Modell,
  Embedding). Mit `ollama_enabled: false` sind diese drei Szenarien erwartbar rot.
  Fuer die Testphase ist das akzeptiert; ein Skip-Flag ist ein Follow-up.
- Auf DEV (Issue #221) sind zusaetzlich die Qdrant-, Code-Server- und oc1-Szenarien
  erwartbar rot: `04-bdd-tests.yml` ruft `openclaw.bdd.ps1` fest mit
  `-Instances "oc1,oc2,oc3" -DisabledInstances ""` auf. Ableitung der deaktivierten
  Instanzen aus `group_vars` ist ein Follow-up.
- Die Tailscale-Serve-Routen 6333/6334 (Qdrant) bleiben auf vps-dev bestehen und
  liefern bei gestopptem Qdrant einen Fehler (502). Bewusst nicht entfernt: kein
  Mehrwert, aber Eingriff in Serve.
