# Scaling: CloudPilot itself, and the customers' apps (design v0.1, Dec 22, 2026)

Two different questions: (A) how many users/jobs **CloudPilot** can serve and how it grows; (B) how the **apps CloudPilot deploys** grow (autoscaling). Numbers below are targets or hypotheses until load tests exist; measured facts are marked.

## 0. Today (read in code, Dec 22)

- Platform: one API process (`uvicorn` without workers), worker process(es) claiming one job at a time from the Postgres queue (`FOR UPDATE SKIP LOCKED`, heartbeat, sweeper), one Postgres. Measured p95: `/auth/me` 4.6 ms, `/teams` 9.3 ms, `/projects` 26.4 ms (grows with project count, possible N+1). Analysis 0.5–1.5 s per repo without LLM.
- Customer stack `container-postgres`: fixed `desired_count`, **no autoscaling**, RDS `multi_az = false`, fixed instance class. Gap.

## A. Scaling the CloudPilot platform

### A.1 Where the load is

| Work | Cost profile | Note |
|---|---|---|
| API / UI | light, many requests | stateless, scales horizontally |
| Analysis jobs | short CPU + LLM calls | LLM rate limits and cost dominate |
| Plan / deploy jobs (OpenTofu) | minutes, mostly waiting on AWS | needs isolation per job; concurrency = runners |
| Image builds | heavy CPU | **runs in the customer's account (CodeBuild) or on their host**, not on CloudPilot: our cost grows slowly with customers |
| Host agents | many long-lived long-poll connections | separate gateway when numbers grow |
| Logs/events | write-heavy, grows forever | time-partitioned tables or object storage |

### A.2 Growth tiers

| Tier | Scale (target) | Architecture |
|---|---|---|
| T0 (built) | pilot, tens of teams | one host: API + worker + Postgres |
| T1 (first paying customers; written as code, [ADR-060](12-decisions-adr.md), not applied yet) | ~1k teams, tens of concurrent deploys | API on ECS Fargate ≥2 tasks with target-tracking autoscaling; worker pools per queue (`analysis`, `deploy`, `build-orchestration`, `ops`) each autoscaled on **queue backlog per worker**; OpenTofu runs as **ephemeral Fargate tasks per job** (isolation + elastic); RDS Postgres Multi-AZ + RDS Proxy; SSE fan-out from API |
| T2 | ~10k teams | per-team fairness and quotas in the queue (plan limits: concurrent jobs, deploys/day, AI calls); priorities (prod deploy > preview); read replica for dashboards; partition `events/logs` by month, old logs to S3; agent gateway service; LLM gateway with per-tenant budgets, prompt caching, response cache for identical analyses |
| T3 | enterprise / regions | cell-based architecture (each cell = API + workers + DB for a set of tenants), regional cells (data residency, e.g. Gulf/Egypt), dedicated cell or self-hosted control plane for banks/government (H5) |

What T1 became as code, and where it differs from this table: one worker service instead of a pool for each queue (one kind of work waits rarely behind another at this size, and the numbers per queue will say when that changes); runners that wait and work once instead of a task started for each job; no RDS Proxy while the services fit into the database's connections, which the plan checks.

**What T1 costs**, Frankfurt, on-demand prices of 2026-12-18, 730 hours, before traffic and language models:

| Part | Smallest production size | One task each, database in one zone |
|---|---|---|
| Fargate: 3.75 vCPU and 9.5 GB, or 2.5 vCPU and 6 GB | $163 | $107 |
| PostgreSQL `db.t4g.small`, 20 GB | $60 | $30 |
| NAT gateway and its address | $42 | $42 |
| Four endpoints inside the VPC | $35 | $35 |
| Load balancer | $20 | $20 |
| Firewall, metrics, alarms, logs, secrets, images | $26 | $26 |
| **Together** | **about $345** | **about $260** |

Rules: no new infrastructure without an ADR (Redis, Kafka, etc. only when a measured bottleneck needs it); the Postgres queue stays until measured throughput says otherwise.

### A.3 SLOs and load testing (do first)

- SLOs: API p95 < 300 ms; job start latency p95 < 30 s; deploy success rate ≥ 99% (excluding customer errors); availability 99.9% for API.
- Load test: `e2e/load` (a data generator and a k6 scenario of what people open most). Still to add: concurrent analyses and plans.

**Baseline, 2026-12-22.** One API process and PostgreSQL 16 sharing two cores with k6; 500 teams, 2,000 projects, 30,000 deployments, 240,000 steps. One visit is five requests.

| Visits per second | Before: requests/s, p95, failed | After: requests/s, p95, failed |
|---|---|---|
| 10 | 43, 11 ms, 0% | |
| 25 | 102, 11 ms, 0% | 96, 10 ms, 0% |
| 40 | **23**, 615 ms (longest 30.5 s), **2.1%** | 116, 887 ms, 0% |
| 60 | not finished: the process stood still | 118, 1.6 s, 0% |

The standstill: a request holds its database connection while it waits for a thread, so all 40 threads could wait for a connection that only a waiting request could return. A process now admits only as many requests to the database as it has connections (`backend/app/db/session.py`); the others wait their turn, and after 10 seconds get a 503. Past that point the limit is the processor: about 100 requests per second for each API process, so production starts two and adds more by `WEB_CONCURRENCY`. Connections: 20 for each API process, of the 100 PostgreSQL allows by default.

## B. Scaling the customers' apps (product feature)

### B.1 Compute autoscaling (AWS)

- **ECS Service Auto Scaling, target tracking** by default on every web service: ECS manages the CloudWatch alarms and the adjustment; available metrics are average CPU, average memory and ALB requests per target. Scale-out is fast, scale-in conservative; scale-in pauses during deployments.
- Defaults per environment preset: dev min 1 / max 2; staging min 1 / max 3; prod min 2 (multi-AZ) / max 10, CPU target 60% plus requests-per-target when an ALB exists. All editable; **max tasks = cost ceiling** shown in the plan as a cost range (min–max).
- Workers: scale on queue backlog per task (custom metric, e.g. SQS `ApproximateNumberOfMessagesVisible / running tasks`).
- Scheduled scaling (business hours) and predictive scaling as options later.
- ECS Express Mode option: creates the service with an Application Auto Scaling target and target-tracking policy by default (CPU, target 60), configurable min/max.

### B.2 Data tier

- RDS: storage autoscaling (`max_allocated_storage`) on by default; Multi-AZ for prod preset; instance class changes as approved plans (CloudPilot explains the short failover); RDS Proxy when connections grow; read replicas when read-heavy.
- Aurora Serverless v2 as an option for spiky or dev workloads: scales capacity automatically and can scale to 0 ACUs with auto-pause (no instance charge while paused; cold start on resume). Good for dev/preview environments.
- Cache: ElastiCache Redis block when analysis finds a cache need; CloudFront for static assets by default.

### B.3 App readiness for horizontal scaling (analysis checks)

Before enabling more than one task, the analysis flags: in-memory sessions, local file uploads (→ S3 block), WebSockets needing stickiness, cron jobs inside the web process (→ scheduled task block), SQLite, missing health endpoint, no graceful shutdown on SIGTERM. Each becomes a finding or a question card.

### B.4 Right-sizing advisor (day-2)

CloudPilot reads CloudWatch metrics (CPU/memory p95, request rate, DB CPU/connections/storage) through the read-only role and proposes changes as approval plans: raise/lower min-max, change task size, move to Graviton, add a replica, enable Multi-AZ, switch dev DB to Aurora Serverless. Deterministic rules compute the proposal; the LLM explains it.

**Built** ([ADR-077](12-decisions-adr.md)): size and number of copies, size and storage of the database, working hours. The rules write their own explanation. Not yet: Graviton, replicas, Aurora, and predictions.

### B.5 Hosts (VPS / on-prem)

1. Vertical first: alert at sustained CPU/RAM/disk pressure, propose a bigger server.
2. Replicas on one host: `deploy.replicas` in Compose behind Caddy load balancing, for multi-core use and zero-downtime restarts.
3. Multi-host (later): several hosts with the agent + a load balancer host.
4. Graduation path: when a host app outgrows one server, CloudPilot proposes moving it to AWS (same release, new target environment).

### B.6 Load test step (optional)

A k6 smoke/load stage against staging in the CD pipeline (`17`), with results attached to the release; promote gate can require it.

## C. Phases

| Phase | Scope |
|---|---|
| batch 1 | WS4 blocks include autoscaling (target tracking CPU + ALB requests), min/max presets per size, RDS storage autoscaling, Multi-AZ in prod preset; readiness checks in analysis; fix `/projects` N+1; k6 baseline for the platform |
| batch 2 | Platform T1 (Fargate API + per-queue worker pools + ephemeral tofu tasks + RDS Proxy); worker queue-depth scaling for customer workers; Aurora Serverless option; host replicas |
| batch 3 | Right-sizing advisor; scheduled/predictive scaling; load-test stage; per-tenant fairness and quotas (T2) |
| later | cells, regions, self-hosted control plane |
