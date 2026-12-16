# GitHub-Runner fuer home-assistant-agent auf vps-dev

Stand: 2026-12-16 · Issue #213, #215, #227

## Zweck

Das private Repo `HaraldKiessling/home-assistant-agent` hat in einer Woche rund
100 EUR GitHub-Actions-Minuten verbraucht. Seine Stufen-Ablaeufe (dev, ha3,
Berichte) laufen auf eigenen Runnern auf vps-dev. vps-dev ist
schon im Tailnet, der Tailscale-Aufbau je Job entfaellt. prod (ha1) bleibt auf
GitHub-gehosteten Runnern.

## Aufbau

- Rolle `ansible/roles/gh-runner`, Playbook `06-gh-runner.yml`, nur auf vps-dev.
- Offizieller `actions/runner`, Version und sha256 gepinnt.
- Zwei Runner-Plaetze, damit ein Ausrollen nicht hinter CI- oder Pruefjobs
  wartet: `vps-dev` (User `ghrunner`, `/opt/gh-runner`) und `vps-dev-2`
  (User `ghrunner2`, `/opt/gh-runner2`). Die Liste steht im Playbook
  (`gh_runner_instances`).
- Je Platz ein System-User ohne sudo und ohne docker-Gruppe, ein systemd-Dienst
  mit eigenem `/tmp` (`PrivateTmp`, Drop-in `eigenes-tmp.conf`), eine eigene venv.
- Gleiche Labels fuer beide: `self-hosted`, `heim`, `vps-dev`; GitHub verteilt
  die Jobs.
- Die Zugangsdaten der HA-Ablaeufe bleiben GitHub-Secrets und kommen je Lauf.

## Ausrollen

`04 – Service-Deploy` mit `target=dev`, `playbook=gh-runner`. Der Lauf holt mit
dem Secret `HA_RUNNER_TOKEN` ein Registrierungs-Token (1 h gueltig, maskiert)
und gibt RAM, CPU und Plattenplatz von vps-dev aus. `HA_RUNNER_TOKEN` ist ein
fine-grained Token nur fuer `home-assistant-agent` mit dem Recht
„Administration: Read and write“. Das bisherige `GH_TOKEN` war ungueltig
(HTTP 401, Lauf 49007630676).

## Sicherheit

- Die Runner sind dauerhaft angemeldet, nicht pro Job neu. Job-Daten liegen im
  Home des jeweiligen Users (nur fuer ihn lesbar).
- Im HA-Repo muss „Run workflows from fork pull requests“ aus bleiben, und kein
  Workflow mit `pull_request_target` darf `runs-on: self-hosted` nutzen.
- Jobs erreichen, was vps-dev im Tailnet erreichen darf (ACL in
  `acl/tailscale-acl.hujson`, unveraendert).
- Der Runner aktualisiert sich selbst; der sha256-Pin sichert die
  Erstinstallation.
- Ein Hook (`job-aufraeumen.sh` im Home) loescht vor und nach jedem Job
  `~/.ssh` des Runner-Users, damit Schluessel aus einem Job nicht liegenbleiben.
  Je Platz laufen Jobs nacheinander; zwei gleichzeitige Jobs haben getrennte
  User, also getrennte `~/.ssh` und getrenntes `/tmp`.

## Werkzeuge

Der Runner-User hat kein sudo. Was die HA-Ablaeufe sonst per `apt-get` holen
(ansible, mosquitto-clients, jq, rsync, python3-yaml, gh), Node.js (offizielles
Archiv, gepinnt, unter `/opt/gh-runner-node-<version>`, root-eigen) und die
Systembibliotheken fuer Playwright-Chromium (Screenshots), installiert die
Rolle vorab. Der Rueckbau laesst bewusst stehen (harmlos): diese Pakete,
den Marker `/var/lib/gh-runner-playwright-deps-*`, `/opt/gh-runner-node-*`, das
Archiv `/var/cache/node-v*.tar.xz` und das apt-Node 18 aus dem ersten
DEV-Lauf (vom PATH verdeckt). Python-Pakete (pyyaml, ruamel.yaml, jinja2, websockets) liegen in der
venv `venv` im Home des Runner-Users, die im PATH des Runners vorn steht; `pip install`
in einem Job landet dort. Die HA-Ablaeufe ueberspringen ihre
`sudo apt-get`-Schritte auf dem eigenen Runner (sonst scheitern sie am fehlenden
sudo, auch wenn das Paket schon da ist).

Aendert ein Deploy `.env`, `.path` oder das Drop-in, startet der Runner-Platz
neu und bricht einen gerade laufenden HA-Job ab. Deshalb nur ausrollen, wenn kein HA-Job laeuft.

## Ausfall-Meldung

Faellt der eigene Runner aus, warten die Stufen-Laeufe des HA-Repos; es gibt
kein automatisches Ausweichen auf GitHub-Runner (Owner 2026-12-16). Der
Workflow `runner-waechter.yml` (alle 15 Minuten, Issue #227) liest den
Runner-Status des HA-Repos mit `HA_RUNNER_TOKEN` (nur lesend). Ist kein Runner
mit Label `heim` online, prueft er bis zu 30 Minuten weiter und oeffnet dann das
Issue „Eigener Runner (HA) nicht erreichbar“. Ist wieder ein Runner online,
schliesst er es mit Kommentar. Ausweg fuer eilige Laeufe: im HA-Repo mit
`wo=github` starten.

Grenzen: Scheitert der Waechter selbst (Token abgelaufen, API-Fehler), gibt es
nur rote Laeufe in IaC4 und keine Meldung. GitHub schaltet Zeitplaene in
oeffentlichen Repos nach 60 Tagen ohne Aktivitaet im Repo ab. Der Selbsttest
im PR fragt nur ab und meldet nichts.

## Rueckbau

`04 – Service-Deploy` mit `playbook=gh-runner`, `gh_runner_state=absent`:
Dienste, Drop-ins und User aller Plaetze entfernen, Verzeichnisse loeschen.
Einen einzelnen Platz entfernen: erst alle zurueckbauen, dann den Eintrag aus
`gh_runner_instances` streichen und mit `present` neu ausrollen (nur aus der
Liste streichen liesse User und Dienst verwaist stehen). GitHub entfernt den offline
Runner nach 14 Tagen selbst.
