# 14 · On-prem / VPS target: CloudPilot Host Agent (design v0.1, Dec 22, 2026)

Status: **H0 to H2 are built** (batch 2, 2026-12-23), and H3's workers, cache and several services came with them. What the code does is in [ADR-055 and ADR-056](12-decisions-adr.md), the agent in [`go/`](../go/README.md), CloudPilot's side in `backend/app/servers`. This page keeps the original design; where they differ, the ADRs count:

| Design | Built |
|---|---|
| long poll, WebSocket later | the agent asks again when CloudPilot says so (3 or 20 seconds) |
| client certificate, mTLS | Ed25519 signature on every request |
| typed steps with commands | a description of the environment; the agent knows the steps |
| secrets sealed in the browser | sealed by the API on arrival, in the same format |
| `hosts`, `targets`, `agent_commands` | `servers`, `server_work`; an environment has an AWS account or a server |
| compose up over the running version | the new release next to the old one, the proxy moves visitors when it is healthy |
| Ubuntu 22.04/24.04, Debian 12, RHEL family | also Ubuntu 26.04 LTS, Debian 13 and version 10 of the RHEL family: Docker publishes packages for them. CI runs the whole journey on Ubuntu 26.04 |
| `backup-local` with a timer | the agent saves databases itself; `cloudpilot-agent restore` brings one back |

Logs and metrics (first half of H4) are built: questions travel with the answers to the agent's own calls, carry no signature because they change nothing, and are answered only for applications of CloudPilot. The agent samples `docker stats`, `/proc` and the proxy's access log once a minute and keeps eight days in `/opt/cloudpilot/history`. The access log holds status and duration of a request, never its address or who sent it.

Copies on several servers and copies that come and go with the load are built too ([ADR-084](12-decisions-adr.md)).

Not built: H5 offline installation, L1 to L3 autonomy.

Decisions from the owner: installed agent that connects out · approved-plan-then-run · Docker + Compose + reverse proxy with automatic HTTPS · Ubuntu 22.04/24.04, Debian 12, RHEL/Rocky/Alma 8/9. Same product promise as AWS: analyze → plan with cost/risks → approve exact plan → execute → verify → audit.

## Why it matters

Banks, government, and many Egyptian/Gulf companies cannot or will not use AWS; freelancers and small teams run cheap VPSs (Hetzner, DigitalOcean, Contabo, local data centers). No BYOC competitor (Flightcontrol, Porter, Qovery) offers "AI DevOps engineer on your own server with plan approval". This also unblocks customers who need data residency in Egypt.

## Architecture

```
Client server                                   CloudPilot
┌──────────────────────────────┐   outbound    ┌──────────────────────────────┐
│ cloudpilot-agent (systemd)   │──HTTPS/mTLS──▶│ /agent/* API (long-poll)     │
│  - facts collector           │◀── signed ────│ host planner (deterministic) │
│  - plan executor (root)      │    plans      │ approvals (plan hash)        │
│  - log/metric streamer       │               │ audit log, UI                │
│ Docker Engine + Compose      │               └──────────────────────────────┘
│ Caddy (HTTPS, reverse proxy) │
│ /opt/cloudpilot/<app>/...    │
└──────────────────────────────┘
```

- **No inbound ports** beyond what the client's apps need (80/443). The agent dials out; works behind NAT and corporate firewalls (proxy support via `HTTPS_PROXY`).
- **Transport v1:** HTTPS long-poll (`GET /agent/v1/commands?wait=30`) fits FastAPI + Postgres with no new infra (ADR rule: no new infrastructure without an ADR). WebSocket later if needed.
- **Agent language:** Go static binary (one file, no runtime deps, easy on every distro, small attack surface). Alternative if the team prefers Python only: Python + PyInstaller, at the cost of size and distro quirks. Decision pending (add an ADR).

## Lifecycle

1. **Register.** UI: Team → Servers → "Add server" creates a one-time token (15 min, single use). Client runs `curl -fsSL https://get.cloudpilot.<domain>/agent.sh | sudo bash -s -- --token <T>`. Script checks OS support, installs the binary to `/usr/local/bin/cloudpilot-agent`, creates `/etc/cloudpilot/`, generates an Ed25519 key pair locally, sends the public key + token → receives an agent id + client certificate. Installs the systemd unit. Private key never leaves the host.
2. **Facts.** Agent reports `HostFacts`: OS/version, arch, CPU, RAM, disk free per mount, public/private IPs, open listening ports, firewall (ufw/firewalld), installed Docker/Compose versions, running containers, existing nginx/apache/postgres services, SELinux mode, time sync. Never file contents or env values.
3. **Plan.** For a project + analysis, the **host planner** (deterministic, from catalog blocks; LLM may only explain) produces a `HostPlan`:
   - prerequisites: install Docker Engine + Compose plugin from official repos if missing; install Caddy (or use existing nginx if the client prefers);
   - files to write (full content shown): `docker-compose.yml`, generated `Dockerfile` (if repo has none), `Caddyfile`, `.env` placeholders (names only), backup script and timer;
   - commands, each idempotent and typed (`apt_install`, `dnf_install`, `systemd_enable`, `docker_compose_up`, `firewall_allow`, `write_file`, `git_checkout`, `docker_build`), never free-form shell from the LLM;
   - risks (port conflicts, low disk, existing services), resource estimate (RAM/disk) instead of $ cost;
   - rollback plan (previous compose version + images kept).
   The plan is canonicalized and hashed (sha256), shown in the UI like an OpenTofu plan.
4. **Approve.** Same approvals table (generalize with `target_type`), same rule: only the approved hash can run. CloudPilot signs `{plan_hash, agent_id, expires_at}` with its signing key (in AWS KMS since [ADR-079](12-decisions-adr.md)); the agent verifies the signature, the hash of the plan it received, the expiry, and that it targets itself.
5. **Execute.** Agent runs typed steps in order, streams step status and stdout/stderr (secrets redacted), checkpoints, stops on first failure and runs the rollback steps for what it changed. Builds the image on the host (`docker build` from a fresh `git clone` with a short-lived GitHub App installation token sent inside the signed plan, or a deploy key).
6. **Verify.** Health check from the host (`curl localhost:<port><health>`), then from CloudPilot to the public URL; Caddy obtains the Let's Encrypt certificate for the client's domain (client points DNS A record; UI shows the IP and checks DNS before planning).
7. **Day-2.** Logs on demand (`docker logs`), basic metrics (CPU/RAM/disk), alerts (disk > 85%, container restarting, cert expiry); chatbot answers from these; fixes come back as new HostPlans requiring approval.
8. **Remove.** "Destroy" plan: stop and remove the app's containers (volumes only with backup + explicit consent). "Uninstall agent": one command, removes unit, binary, keys; CloudPilot revokes the cert.

## Catalog blocks (host)

`host-docker`, `host-caddy` (or `host-nginx`), `app-container` (build from repo or image), `app-worker` (no port), `static-site` (Caddy file server), `postgres`, `mysql`, `mongodb`, `redis` (official images, pinned versions, named volumes, not exposed publicly, random generated passwords stored root-only), `backup-local` (pg_dump/mysqldump/mongodump daily, 7-day retention, optional S3-compatible upload), `firewall-baseline` (allow 22 from current, 80, 443; deny other inbound; only if the client opts in).

## Security model

- Agent runs as root (needed for packages/Docker) but executes **only signed, approved, typed plans**; no remote shell, no arbitrary command endpoint.
- Secrets: the user enters values in the UI; the browser encrypts them with the agent's public key (sealed box) so CloudPilot stores only ciphertext and never sees plaintext; the agent decrypts and writes root-only `0600` files / docker secrets.
- Local audit log on the host (`/var/log/cloudpilot/audit.log`) plus server-side audit.
- Kill switch: `systemctl stop cloudpilot-agent`; revoking the server in the UI invalidates the cert immediately.
- Policy checks (code, like `deploy/policy.py`): no publishing database ports, no `0.0.0.0` binds except the proxy, no deleting volumes without backup, disk/RAM headroom, supported OS only, no disabling SELinux.
- Rate limits and per-plan step caps; plans expire after 24 h.

## Data model (proposal, needs ADR)

- `targets` (id, team_id, kind `AWS_ACCOUNT|HOST`, name, status, created_at) — generalizes `aws_accounts` (keep that table, link by target_id).
- `hosts` (target_id, agent_id, public_key, cert_fingerprint, os, arch, facts JSONB, last_seen_at, agent_version, status `PENDING|ONLINE|OFFLINE|REVOKED`).
- `host_registration_tokens` (hash only, expires_at, used_at).
- `deployments.target_id` (+ kind); `host_plans` stored like tofu plans (content JSONB + hash); `agent_commands` queue rows (deployment step → agent, status, lease) using the same SKIP LOCKED pattern.

## API (proposal)

User side: `POST /teams/{id}/hosts` (token) · `GET /teams/{id}/hosts` · `GET /hosts/{id}` (facts, status) · `DELETE /hosts/{id}` (revoke) · deployments reuse `/projects/{id}/deployments` with `target_id`.
Agent side (mTLS, `/agent/v1`): `POST /register` · `POST /facts` · `GET /commands?wait=30` · `POST /commands/{id}/events` (status, logs) · `POST /heartbeat`.

## Phases

| Phase | Scope | Done when |
|---|---|---|
| H0 | Register + heartbeat + facts in UI | a Hetzner Ubuntu VPS shows online with facts |
| H1 | Single app: Docker+Caddy install, build from repo, compose up, HTTPS, health check, rollback | taskboard-crud live on a VPS with HTTPS via an approved plan |
| H2 | Databases + backups + secrets (sealed) | Django + Postgres with daily backups |
| H3 | Multi-service, workers, Redis, static sites | example-voting-app live |
| H4 | Day-2: logs, metrics, alerts, chatbot, fix plans | alert on restart loop, proposed fix plan |
| H5 | Air-gapped / enterprise: self-hosted control plane, offline image registry, RHEL hardening | first bank/government pilot |

## Agent autonomy and shell access (owner decision, Dec 22, 2026, 15:43)

The owner wants the agent to have a real shell so it can fix its own mistakes. Agreed model: **a real shell, in the right place, with bounds.** It extends "approved plan, then run": approval can be given to an **envelope** (bounds), not only to each step.

| Level | Where | Shell | Approval |
|---|---|---|---|
| Sandbox | Ephemeral build container / microVM, no customer credentials, egress allowlist | Full shell, free iteration (build, test, run, edit Dockerfile/config) | None |
| L1 Investigate | Customer server / AWS account | Read-only shell (logs, processes, config, `docker ps`, `systemctl status`, read-only AWS describe) | None (always on, recorded) |
| L2 Approved envelope (default for execution) | Customer server / AWS account | Shell for mutations **inside the envelope** the customer approved once: allowed services/containers/paths, time box, max attempts, no data deletion. The agent retries and fixes inside it without re-asking; anything outside → asks | Envelope approved by hash |
| L3 Full autonomy | Opt-in per environment, recommended for dev/staging only | Full shell | Customer setting |

Always-on guards at every level:
- Snapshot/backup before changes (DB dump, compose/image versions, EBS/VM snapshot where available) and automatic rollback when health checks fail.
- Full transcript of every command and output (secrets redacted), streamed live to the UI and kept in the audit log.
- Hard deny list nobody can lift: deleting databases/volumes, disabling firewall/SSH access, reading secrets and sending them out, touching other tenants' resources, disabling the agent's audit.
- Short-lived credentials, egress control, per-envelope command/time caps, kill switch in the UI and on the host.
- Repository content and logs are untrusted input (prompt injection): a command proposed because of text found in the repo or logs is outside the envelope unless the customer approves it.
