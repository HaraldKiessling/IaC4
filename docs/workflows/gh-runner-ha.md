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
`GH_TOKEN` ein Registrierungs-Token (1 h gueltig, maskiert) und gibt RAM, CPU
und Plattenplatz von vps-dev aus.

## Rueckbau

Playbook mit `-e gh_runner_state=absent`: Dienst entfernen, Verzeichnis
loeschen. GitHub entfernt den offline Runner nach 14 Tagen selbst.
