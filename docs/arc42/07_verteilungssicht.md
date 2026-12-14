# 7. Verteilungssicht

## Infrastruktur (final – ab Phase 2b)
```
[Tailnet (Tailscale Mesh 🔒 – HTTPS via Tailscale Serve 443→80)]
    │
    ▼
[VPS (Ubuntu 24.04)]
    ├── tailscale0 (100.x.y.z) – Tailscale Mesh 🔒
    ├── eth0 (Public-IP) – SSH blockiert via UFW 🔒, keine Service-Ports
    ├── docker0 (172.17.0.1)   – Docker Bridge
    │
    ├── Container: traefik      → Port 80 (Tailnet-only, UFW-CGNAT)
    ├── Container: qdrant       → Port 6333, 6334 (Host-Publish nur 127.0.0.1; TS via Serve)
    ├── Container: code-server  → Port 8443 (via Traefik; DEV ab 2026-12-14 aus, Issue #221)
    ├── Container: openclaw-oc1 → Port 18789 (localhost-only, TS-Serve-TLS) – Default-Gateway (DEV ab 2026-12-14 aus, Issue #221)
    ├── Container: openclaw-oc2 → Port 18790 (localhost-only, TS-Serve-TLS) – DevOps (4 Agents)
    └── Container: openclaw-oc3 → Port 18791 (Testphase 2026-12: aus; vorher Best-Practice-Referenz)
```

## Netzwerk-Security (nach SSH-Transition)
| Service | Erreichbar via | Authentifizierung |
|---------|---------------|-------------------|
| Traefik (HTTP) | Tailscale (Port 80, UFW-CGNAT); HTTPS via Tailscale Serve | Tailscale ACL + BasicAuth (Dashboard, ADR-019) |
| SSH | NUR Tailscale (100.x.y.z:22) | SSH-Key + Tailscale ACL |
| Qdrant | localhost + Tailscale (DEV ab 2026-12-14 aus, Issue #221) | Tailscale ACL |
| Code-Server | Tailscale (Traefik-Route; DEV ab 2026-12-14 aus, Issue #221) | Traefik-ForwardAuth |
| OpenClaw OC1/OC2 | Tailscale via Serve-TLS (18789/18790); OC1 auf DEV ab 2026-12-14 aus (Issue #221) | Gateway-Token + Tailscale ACL |
| OpenClaw OC3 | Testphase 2026-12: **aus** (DEV und PROD; vorher Best-Practice-Referenz/Benchmark). Siehe `docs/workflows/testphase-services-aus.md` | Port 18791 |
| Agenten-Tresor (Bitwarden) | Ausgehend aus den OC-Containern zur Bitwarden EU-Cloud; Zugangsdaten aus `/etc/ia4/oc-bitwarden.env` (root, 0600, Workflow 04 `bitwarden_secret`) | Freigabe per Telegram bei jeder Suche (zeigt nur Namen) und beim Lesen eines Eintrags, Lesen gilt 10 Min. für diesen Eintrag (Plugin `ia4-vault-approval`, keine harte Grenze, ADR-027) |

## SSH-Transition (zeitlich)
| Phase | SSH-Zugriff | Via | Dauer |
|-------|-------------|-----|-------|
| 0 (cloud-config) | 🔓 Öffentliche IP | eth0:22 | Minuten (Setup) |
| 1 (Baseline) | 🔓 Öffentliche IP | eth0:22 | < 2 Min |
| 2a (Tailscale) | 🔓 Öffentliche IP | eth0:22 | < 2 Min |
| 2b (Restrict) | 🔒 Geschlossen | – | < 1 Min |
| 2c+ (Final) | 🔒 Nur Tailscale | tailscale0:22 | dauerhaft |
