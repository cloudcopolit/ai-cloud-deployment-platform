# Scaling and high availability on customer servers (VPS / on-prem) (design v0.1, Dec 22, 2026)

> **Built in batch 4**: replicas on one server, copies that follow the load, and up to five servers for one environment, joined by a bridge of our own instead of WireGuard ([ADR-084](12-decisions-adr.md)). Not built: servers that are bought and given back by themselves (needs an account at a provider), a copy of the database on a second server, two addresses, K3s. Where this page and the ADR differ, the ADR counts.

On AWS, capacity is elastic. A customer's own server is not: the hardware is fixed unless the provider has an API. So host scaling means: use one server well, then add servers, with CloudPilot doing the placement, load balancing, failover and capacity advice. Builds on `05` (host agent) and `20` (scaling).

## 1. Ladder (each step is an approved plan; the agent reports facts and metrics)

| Step | Shape | When |
|---|---|---|
| H-1 Single host (default) | Docker Compose + Caddy, resource limits per container (`cpus`, `mem_limit`), headroom check before every deploy | most customers |
| H-2 Replicas on one host | N replicas of a web service (N ≤ cores), Caddy load balances them with active health checks; zero-downtime deploy = start new replicas, health OK, switch, stop old | multi-core use, no-downtime deploys |
| H-2a Local autoscaler | the agent scales replicas between `min` and `max` from CPU / request latency, **inside an approved envelope** (`05` autonomy), never beyond host headroom | traffic swings on one big host |
| H-3 Fleet (2–5 hosts) | agent on every host; CloudPilot places services across hosts (simple scheduler: spread replicas, respect free RAM/CPU); one Caddy edge host (or two for HA) load-balancing to all replicas over a private network (WireGuard mesh set up by the agents) | outgrew one server, or HA needed |
| H-4 Cluster (enterprise / many hosts) | K3s installed and managed by CloudPilot: CNCF-certified Kubernetes in one small binary with metrics-server and a service load balancer included, so HorizontalPodAutoscaler works; HA with 3 servers + embedded etcd | banks/government, many services, teams already on Kubernetes |
| Graduation | move the app to AWS (same release, new environment) | when the customer prefers elasticity over owning hardware |

Not chosen as the foundation: Docker Swarm. It still works and Mirantis committed to support it through at least 2030 inside its enterprise product, but Docker itself moved it to maintenance years ago and the ecosystem is consolidating on Kubernetes; supporting it would add a third orchestrator for little gain.

## 2. Elastic hosts (providers with an API)

If the customer connects a VPS provider that has an API/OAuth (one-click connections, `19`), CloudPilot can **add or remove servers** as part of an approved plan: create VPS from a pinned image + cloud-init that installs the agent, join the fleet, rebalance. Autoscaling of servers becomes possible within an approved envelope (max servers = cost ceiling). Without a provider API (bare metal, on-prem), CloudPilot only advises.

## 3. Data tier on hosts

- Single host: Postgres/MySQL container with named volume, nightly backups to S3-compatible storage off the host, restore test monthly.
- HA: primary on host A, streaming replica on host B, failover as an approved runbook (automatic failover only with a proper manager such as Patroni, later).
- Recommend using the customer's existing managed or enterprise database when they have one (connection string as a secret, `18`).
- Vertical scaling of the DB host is the first answer; read replicas second.

## 4. High availability basics

- Two edge hosts with a floating IP (provider feature) or keepalived/VRRP on-prem; Caddy on both; DNS points to the floating IP.
- At least 2 replicas of each web service on different hosts.
- Health checks: Caddy active checks remove unhealthy upstreams; the agent restarts crashed containers; CloudPilot alerts when a host stops heart-beating.

## 5. Capacity planning (air-gapped / fixed hardware)

The agent reports CPU, RAM, disk, I/O per container and host. CloudPilot shows headroom per host, forecasts when a resource runs out (simple trend), blocks deploys that would exceed headroom, and proposes concrete changes: move a service to another host, add RAM/CPU, add a host, archive logs, enlarge a disk.

## 6. Phases

| Phase | Scope |
|---|---|
| H1–H2 (agent phases in `05`) | H-1 single host with limits + headroom check + backups |
| H3 | H-2 replicas + Caddy LB + zero-downtime deploys; capacity dashboard |
| H4 | H-2a local autoscaler inside envelopes; elastic hosts for one provider; H-3 fleet with WireGuard mesh and edge host |
| H5 | K3s cluster mode for enterprise; DB replica runbooks; HA edge pair |
