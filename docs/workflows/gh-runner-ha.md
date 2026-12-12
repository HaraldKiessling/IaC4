# GitHub-Runner fuer home-assistant-agent auf vps-dev

Stand: 2026-12-12 · Issue #213

## Zweck

Das private Repo `HaraldKiessling/home-assistant-agent` hat in einer Woche rund
100 EUR GitHub-Actions-Minuten verbraucht. Seine Stufen-Ablaeufe (dev, ha3,
Berichte) laufen kuenftig auf einem eigenen Runner auf vps-dev. vps-dev ist
schon im Tailnet, der Tailscale-Aufbau je Job entfaellt. prod (ha1) bleibt auf
GitHub-gehosteten Runnern.

## Aufbau

- Rolle `ansible/roles/gh-runner`, Playbook `06-gh-runner.yml`, nur auf vps-dev.
- Offizieller `actions/runner`, Version und sha256 gepinnt.
- System-User `ghrunner` ohne sudo und ohne docker-Gruppe, systemd-Dienst.
- Labels: `self-hosted`, `heim`, `vps-dev`.
- Die Zugangsdaten der HA-Ablaeufe bleiben GitHub-Secrets und kommen je Lauf.

## Ausrollen

`04 – Service-Deploy` mit `target=dev`, `playbook=gh-runner`. Der Lauf holt mit
dem Secret `HA_RUNNER_TOKEN` ein Registrierungs-Token (1 h gueltig, maskiert)
und gibt RAM, CPU und Plattenplatz von vps-dev aus. `HA_RUNNER_TOKEN` ist ein
fine-grained Token nur fuer `home-assistant-agent` mit dem Recht
„Administration: Read and write“. Das bisherige `GH_TOKEN` war ungueltig
(HTTP 401, Lauf 49007630676).

## Sicherheit

- Der Runner ist dauerhaft angemeldet, nicht pro Job neu. Job-Daten liegen in
  `/opt/gh-runner` (nur fuer `ghrunner` lesbar).
- Im HA-Repo muss „Run workflows from fork pull requests“ aus bleiben, und kein
  Workflow mit `pull_request_target` darf `runs-on: self-hosted` nutzen.
- Jobs erreichen, was vps-dev im Tailnet erreichen darf (ACL in
  `acl/tailscale-acl.hujson`, unveraendert).
- Der Runner aktualisiert sich selbst; der sha256-Pin sichert die
  Erstinstallation.
- Ein Hook (`/opt/gh-runner/job-aufraeumen.sh`) loescht vor und nach jedem
  Job `~/.ssh` des Runner-Users, damit Schluessel aus einem Job nicht
  liegenbleiben. Jobs laufen nacheinander (ein Runner), sie teilen sich
  `~/.ssh` also nie gleichzeitig.

## Werkzeuge

Der Runner-User hat kein sudo. Was die HA-Ablaeufe sonst per `apt-get` holen
(ansible, mosquitto-clients, jq, rsync, python3-yaml, gh), Node.js (offizielles
Archiv, gepinnt, unter `/opt/gh-runner-node-<version>`, root-eigen) und die
Systembibliotheken fuer Playwright-Chromium (Screenshots), installiert die
Rolle vorab. Der Rueckbau laesst bewusst stehen (harmlos): diese Pakete,
den Marker `/var/lib/gh-runner-playwright-deps-*`, `/opt/gh-runner-node-*`, das
Archiv `/var/cache/node-v*.tar.xz` und das apt-Node 18 aus dem ersten
DEV-Lauf (vom PATH verdeckt). Python-Pakete (pyyaml, ruamel.yaml, jinja2, websockets) liegen in der
venv `/opt/gh-runner/venv`, die im PATH des Runners vorn steht; `pip install`
in einem Job landet dort. Die HA-Ablaeufe ueberspringen ihre
`sudo apt-get`-Schritte auf dem eigenen Runner (sonst scheitern sie am fehlenden
sudo, auch wenn das Paket schon da ist).

Aendert ein Deploy `.env` oder `.path`, startet der Runner neu und bricht einen
gerade laufenden HA-Job ab. Deshalb nur ausrollen, wenn kein HA-Job laeuft.

## Rueckbau

`04 – Service-Deploy` mit `playbook=gh-runner`, `gh_runner_state=absent`:
Dienst und User entfernen, Verzeichnis loeschen. GitHub entfernt den offline
Runner nach 14 Tagen selbst.
