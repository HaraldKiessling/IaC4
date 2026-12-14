# 8. Querschnittskonzepte

## SSH-Strategie
- **Initial (Phasen 0-2a):** SSH via Public-IP für Bootstrap 🔓
- **Final (ab Phase 2b):** UFW deny 22 auf Public-IP 🔒
- **Dauerhaft:** SSH nur via Tailscale (SSH-Key + Tailscale ACL)
- sudo ohne Passwort für `deploy-user` (für Ansible-Pipelining)
- `requiretty` deaktiviert (für Ansible-Pipelining)

## Secrets-Management
| Secret | Ort | Typ |
|--------|-----|-----|
| GH_TOKEN | GH Actions Secret | PAT (Contents: write) – nur Bootstrap-Workflows 00/01 |
| <T>_OC<n>_GH_TOKEN | GH Actions Secret | Fine-grained PAT je Instanz (Contents: Read and write auf IaC4); Deploy-Gate + git-Helper, Issue #201 |
| SSH_KEY | GH Actions Secret | ED25519 Private Key |
| TAILSCALE_OAUTH_CLIENT_ID | GH Actions Secret | OAuth-Client-ID |
| TAILSCALE_OAUTH_CLIENT_SECRET | GH Actions Secret | OAuth-Client-Secret |
| TAILSCALE_TAILNET | GH Actions Secret | Tailnet-Name |
| <T>_<PROVIDER>_API_KEY | GH Actions Secret | LLM-Provider-Keys (T=DEV/PROD; PROVIDER=deepseek/openrouter/openai/google; nur gesetzte werden konfiguriert) |
| <T>_OC<n>_WEBSEARCH_API_KEY | GH Actions Secret | Perplexity-WebSearch je Instanz (optional) |
| <T>_OC<n>_GATEWAY_TOKEN | GH Actions Secret | Gateway-Auth-Token je Instanz (Pflicht, K3-1) |
| <T>_OC<n>_TELEGRAM_BOT_TOKEN | GH Actions Secret | Telegram-Bot je Instanz (optional) |

**Nicht in diesem Repo:** Secret-Werte (nur Env-Referenzen in Workflow/group_vars); Ollama braucht keinen Key (lokal, Docker-DNS)

**Workflow-Hygiene (#194):** Tokens/Passwörter nie unmaskiert nach `$GITHUB_ENV`; `::add-mask::` vor dem Export (gleicher Variablenname) oder step-lokal halten; kein `set -x`/`curl -v` mit Secrets; CI-Guard `scripts/validate-workflows.py`. Details: `docs/plans/194-masking-concept.md`.

### GH-Token-Provisioning (Issue #201)

- **Kette:** GH-Secret `<T>_OC<n>_GH_TOKEN` → Job-Env in Workflow 04 → `group_vars/vps-{dev,prod}.yml` (`gh_token_env`) → Rolle `openclaw-gateway` (`oc_gh_token`) → Compose-Env `GH_TOKEN` + Workspace-File `.gh-read-token` (0600).
- **Keine Auto-Renewal:** Ein abgelaufenes oder widerrufenes PAT wirkt erst beim naechsten Container-Recreate. Deshalb prueft der Deploy nach dem Start `GET /user` (HTTP 200) und bricht sonst rot ab; die Meldung nennt das Secret, nie den Wert.
- **git:** nutzt nicht `GH_TOKEN`, sondern `credential.helper = !/home/node/.openclaw/tools/git-credential-ghread` (liest `.gh-read-token`). Ein Push haengt damit nicht an der Shell-Env.
- Das generische Repo-Secret `GH_TOKEN` gehoert zu den Bootstrap-Workflows 00/01 und wird von Workflow 04 nicht gelesen.

## Persistenz
- **Qdrant:** Docker-Volume (`qdrant_data`)
- **Code-Server:** Docker-Volume (`code-server-data`)
- **Traefik:** Docker-Volume (`traefik-data`)

## Ressourcenlimits und OOM-Schutz

- **Stand 2026-12-14:** Limits im Repo gesetzt (ADR-028, `group_vars`): OpenClaw 2,5 GiB
  (oc2 3 GiB), Qdrant/code-server 512 MiB, Traefik 128 MiB, jeweils mit `memswap_limit`.
  Wirksam nach Deploy. IST PROD 2026-12-14: OpenClaw mit 2 GiB live (oc1 2x memcg-OOM beim
  Start), 3 GiB je OC ab naechstem Owner-Deploy (`vps-prod.yml`); Qdrant/code-server/Traefik dort noch
  ohne Limit (diag Run 49236184242). PROD-Swap 4 GiB, Erweiterung auf 8 GiB vorbereitet.
  Vorher entschied der Host-OOM-Killer global (Vorfall 2026-12-01, vps-prod 27+ h offline).
- **Testphase:** oc3/oc4 und Ollama sind aus; auf DEV zusaetzlich oc1, Qdrant und
  Code-Server (Issue #221, RAM fuer HA-Vorschauen) (`docs/workflows/testphase-services-aus.md`).
- **Soll (ADR-028):** `mem_limit` + `mem_reservation` + `memswap_limit` je Container,
  Node-Heap-Caps (`NODE_OPTIONS=--max-old-space-size`), Ollama `KEEP_ALIVE=5m`.
- **Swap-Polster (ADR-028 P4):** `vps-baseline` Tag `swap` (Workflow 03 `scope=swap`, ohne
  dist-upgrade); nur DEV: 8 GiB Swap, `vm.swappiness=10` (PROD unveraendert bis Owner-Go). Swap ist Zeitpolster, kein RAM-Ersatz.
- **Budget:** 7,7 GiB Host = max. 2 OpenClaw-Instanzen; 3 OCs + Ollama brauchen 16 GiB.
- **Lockout-Schutz:** `OOMScoreAdjust=-900` fuer `sshd`/`tailscaled`; Container-Limits
  halten den Kill im Cgroup.
- **Monitoring:** T-010 (RAM/Swap/OOM/`lastSeen`) ist offen; `07-prod-rescue`
  (PR #207, offen) liefert die Evidenz read-only.

## Backup (Tech-Debt)
- Später zu definieren – siehe #11
- `scripts/restore.sh` als Gerüst vorhanden

## CI/CD-Workflows

### Workflow-Übersicht

| # | Name | Phase | Trigger |
|---|------|-------|---------|
| 00 | SSH-Key-Paar generieren | Grundstruktur | `workflow_dispatch` |
| 01 | Tailscale Terraform (OAuth + ACLs, Merge aus 03+04) | Grundstruktur | PR/Push `terraform/**` + `workflow_dispatch` |
| 02 | Tailscale Bootstrap (Phase 2a+2b) | VPS-Konfiguration | `workflow_dispatch` |
| 03 | Baseline Deploy (Phase 1) | VPS-Konfiguration | `workflow_dispatch` |
| 04 | Service-Deploy (docker-traefik/services/openclaw, ADR-024) | VPS-Konfiguration | `workflow_dispatch` |
| 04b | BDD-Tests (Post-Deploy-Verifikation) | Verifikation | `workflow_dispatch` |
| CI | Lint + Quality Gate | CI | Push/PR auf `main`/`dev` |

### Secret-Abhängigkeiten

Jeder Workflow liest und schreibt bestimmte GitHub Secrets. Die folgende Tabelle zeigt die tatsächliche Nutzung pro Workflow:

| Workflow | READ Secrets | WRITE Secrets |
|----------|--------------|--------------|
| **00** | `GH_TOKEN` | **`SSH_KEY`**, **`SSH_KEY_PUB`** |
| **01** | `TAILSCALE_API_KEY`, `TAILSCALE_TAILNET`, `GH_TOKEN` | **`TAILSCALE_OAUTH_CLIENT_ID`**, **`TAILSCALE_OAUTH_CLIENT_SECRET`** |
| **02** | `SSH_KEY`, `VPS_USER`, `VPS_DEV_PUBLIC_IP` (dev) / `VPS_PROD_PUBLIC_IP` (prod), **`TAILSCALE_OAUTH_CLIENT_ID`**, **`TAILSCALE_OAUTH_CLIENT_SECRET`**, `TAILSCALE_TAILNET` (OAuth-Client-Token) | – |
| **03** | `SSH_KEY`, `VPS_USER`, **`TAILSCALE_OAUTH_CLIENT_ID`**, **`TAILSCALE_OAUTH_CLIENT_SECRET`**, `TAILSCALE_TAILNET` (OAuth-Client-Token; IP via Tailscale-API – keine Public-IP-Secrets) | – |
| **04** | `SSH_KEY`, `VPS_USER`, Tailscale-OAuth-Secrets, `TRAEFIK_DASHBOARD_AUTH`(hist.), `CODE_SERVER_*`, `<T>_<PROVIDER>_API_KEY`, `<T>_OC<n>_{WEBSEARCH,GH,GATEWAY,TELEGRAM}` | – |
| **04b** | `SSH_KEY`, `VPS_USER`, Tailscale-OAuth-Secrets, `VPS_DEV_PUBLIC_IP` | – |
| **CI** | – | – |

### Logisch zwingende Reihenfolge

Basierend auf den Secret-Abhängigkeiten ergibt sich diese Ausführungsreihenfolge:

```
00 ─────────────────────────────────────────────
   │ WRITE: SSH_KEY, SSH_KEY_PUB               → wird von 02, 03 gelesen
   ↓
01 ─────────────────────────────────────────────
   │ WRITE: TAILSCALE_OAUTH_CLIENT_ID/SECRET    → wird von 02, 03 gelesen
   ↓
02 ─────────────────────────────────────────────
   │ READ: SSH_KEY + OAuth-Secrets → Tailscale install + join + SSH-Restrict (via Public-IP)
   ↓
03 ─────────────────────────────────────────────
   │ READ: SSH_KEY + Tailscale → Phase-1-Baseline via Tailscale-IP
   │ NACH 02: VPS nur noch via Tailscale erreichbar
   ↓
[04 / Service-Deploy (docker-traefik/services/openclaw) + 04b / BDD-Tests – aktiv (ADR-024)]
```

**Kernregel:** 02 muss VOR 03 laufen (Bootstrap via Public-IP, danach Baseline via Tailscale-IP), 01 muss VOR 02 laufen (OAuth-Secrets), 00 muss VOR 02/03 laufen (SSH_KEY). Die Nummerierung entspricht der Ausführungsreihenfolge: 00 (SSH-Key) → 01 (OAuth/ACL) → 02 (Bootstrap) → 03 (Baseline).



#### P-005: Terraform-State-Cache ist kein echtes Backend
Der Terraform-State wird via GitHub Actions Cache (`actions/cache@v4`) persistiert – kein S3/GCS/Backend.
- **Vorteil:** Keine externe Infrastruktur nötig
- **Limitierung:** Bei parallelen Runs auf demselben Branch kann der Cache inkonsistent werden
- **Empfehlung:** Sobald mehrere Teammitglieder parallel arbeiten, auf ein echtes Terraform-Backend migrieren (z.B. S3 + DynamoDB-Locking)
- Siehe auch: ADR-014, T-006

### Bekannte Probleme

#### P-001: Workflow 01 ignoriert `target`-Input
`VPS_PUBLIC_IP` ist hart auf `${{ secrets.VPS_DEV_PUBLIC_IP }}` gesetzt. Die `target`-Auswahl (dev/prod) wird ignoriert. Workflow 02 hat die korrekte Implementierung mit bedingter IP-Wahl — 01 muss entsprechend gefixt werden.

#### P-002: Workflows 03 und 04 sind redundant
Beide nutzen dasselbe Terraform-Verzeichnis (`terraform/`), lesen und schreiben dieselben Secrets (`TAILSCALE_OAUTH_CLIENT_ID/SECRET`) und verwalten dieselbe Ressource (Tailscale OAuth-Client). Sie können nicht parallel laufen und erzeugen inkonsistente Zustände.

#### P-003: Kein Terraform-Backend in 03 und 04
Terraform State wird nicht persistiert (kein S3, GCS oder alternatives Backend). Jeder GitHub-Actions-Runner startet mit leerem Workspace → `terraform apply` erstellt bei jedem Run einen **neuen** OAuth-Client in Tailscale, ohne den alten zu widerrufen. **17 Runs von 03 + 13 Runs von 04 = ~30 Ghost-Clients in Tailscale.**

#### P-004: Workflow-Nummern inkonsistent
Die Nummerierung `00 → 01 → 02 → 03 → 04` suggeriert eine lineare Reihenfolge. Die tatsächliche Dependency-Kette ist `00 → 03 → 01 → 02`. Siehe Dependency-Graph oben.
✅ **Gelöst (PR #28):** Workflows 02/03 getauscht — Nummerierung = Ausführungsreihenfolge: `00 (SSH-Key) → 01 (Tailscale OAuth) → 02 (Bootstrap, via Public-IP) → 03 (Baseline, via Tailscale-IP)`.
