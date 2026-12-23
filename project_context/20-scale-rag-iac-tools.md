# Scaling design: knowledge/RAG, IaC generator and service coverage, agent tool protocol (Dec 22, 2026)

> Section 1 is built in a first form (batch 2, 2026-12-23): [ADR-059](12-decisions-adr.md) says what, and counts where it differs. Knowledge per team and outside sources are not built.

## 0. What the code has today (read on `feat/fix-gaps`)

| Area | Today | Limit at scale |
|---|---|---|
| RAG | `ai/src/cloudpilot_ai/aws/vector_rag.py`: ChromaDB in-process + BM25 + RRF; corpus = ~26 `PolicyDoc` written in Python (`policy_rag.py` 14, `vector_rag.py` 12) + App Runner cards; embedders: hashed n-gram / TF-IDF / optional MiniLM; `doc_ingestor.py` chunks markdown/PDF/git markdown with provenance | Knowledge lives in code; no tenant scope; no freshness; lexical embedder by default; second database (Chroma) beside Postgres; used only by guardrails and the recommender |
| Service knowledge | `aws/registry.py`: 23 `AWSServiceCapability` (terraform/cfn types, rule categories); `ComponentType`: 14 kinds | Not linked to what can actually be deployed |
| IaC | Three generators: `deployment/tf_generator.py` (HCL by string concatenation, used for the architecture "template" endpoint), `deployment/cfn_generator.py` (1,049 lines), and the real deploy path = one hand-written OpenTofu stack `infrastructure/opentofu/stacks/container-postgres` | Every new service means editing big generators; deploy supports 1 shape |
| Tools | `backend/app/deploy/tofu.py` runs `tofu` with fixed argv via `subprocess` (good pattern); agents in `agents/specialists.py` have no tool registry | No common contract for agents, host agent, MCP or a CLI |

## 1. Knowledge and RAG at scale

### 1.1 Split knowledge by kind (not everything is a vector)

| Kind | Examples | Store | Scope |
|---|---|---|---|
| Facts | service catalog, prices, quotas, runtime versions, base image digests, block manifests | SQL tables (exact lookup) | global |
| Guidance | AWS Well-Architected, service docs, security baselines, our runbooks, rule explanations | pgvector + full-text, with citations | global |
| Tenant knowledge | analysis facts per repo, past plans, deploy outcomes, incidents, customer docs they upload | pgvector + SQL, `team_id` filter + Postgres RLS | per team |
| Operational memory | Docker build failures → fix, plan failures → fix, rule overrides | SQL (structured) + optional vectors | per team; cross-team only anonymised and with consent |

Never store repository source code (AGENTS.md rule 7): store derived facts, hashes and short evidence references (`file:line`).

### 1.2 Store and retrieval

- **One database:** move from in-process Chroma to **Postgres + pgvector** (HNSW, cosine) beside `tsvector` full-text. Hybrid = full-text rank + vector rank → RRF → optional rerank (cheap model or cross-encoder) → top-k with citations.
- **Real embeddings, versioned:** a semantic model that handles Arabic and English (a hosted embedding API, or a self-hosted multilingual model such as bge-m3). Columns: `embedding_model`, `embedding_version`; re-embed via a background job when the model changes.
- **Chunks table:** `kb_chunks(id, source_id, scope, team_id NULL, title, text, tsv, embedding, tags, service, pillar, content_hash, source_url, source_version, fetched_at, license, injection_flag)`.
- **Retrieval API (one function for every caller):** `knowledge.search(query, scope=[global|team], filters={service, pillar, kind}, k)` → passages with ids and citations. GroundingGate keeps requiring citations; empty retrieval → say "unknown", never invent.

### 1.3 Ingestion pipeline

Sources registry (allowlisted URLs/repos, license, refresh interval) → fetch (worker, Postgres job queue with SKIP LOCKED as today) → structure-aware chunking (existing `doc_ingestor`) → dedupe by content hash → injection scan (retrieved text is data, delimited in prompts) → embed → upsert → freshness report. Move the 26 in-code `PolicyDoc` into seed markdown files ingested by the same pipeline.

### 1.4 Quality and scale

- Eval sets in `ai/eval/` (recall@k, groundedness, refusal on empty) run in CI on every corpus or model change; an independent question set written by someone other than the implementer.
- pgvector HNSW handles millions of chunks on one Postgres; partition `kb_chunks` by scope/team when it grows; a dedicated vector engine only if measured p95 or recall demands it.
- Caches: query-embedding cache, prompt caching for stable system prompts + retrieved context.

## 2. IaC generator and service coverage

### 2.1 One pipeline instead of three generators

```
Architecture IR (typed, versioned, provenance)  ← analysis + requirements + alternatives
        │
        ▼
Block catalog (versioned modules + manifests)   ← add a service = add a block
        │  composition engine (typed ports, graph, refuse-or-ask on unknowns)
        ▼
Backend renderers:  OpenTofu (AWS)   |   Compose + Caddy (host agent)
        │
        ▼
validate (tofu validate, tflint, checkov / compose config) → plan → policy rules → cost → approval
```

- **No HCL by string concatenation.** Each block is a pinned OpenTofu module written and tested by us; the generator only emits a small root module (or `main.tf.json`) that wires blocks, plus `terraform.tfvars.json`. Deterministic, golden-tested (shuffles, purity scan, hygiene).
- Retire `tf_generator.py` and `cfn_generator.py` from the product path once the block pipeline covers their shapes (keep for evaluation only).

### 2.2 Block manifest (the unit of scale)

```yaml
id: aws.ecs_service          # domain.name
version: 1.3.0               # semver; deployments pin a version
implements: [compute.container_service]   # IR kinds
targets: [aws]               # or [host]
inputs:  {image: digest, cpu: int, memory: int, port: int, env: map, secrets: list, desired_count: int}
ports:   {needs: [network.vpc, network.private_subnets, edge.target_group?], provides: [service.url, service.sg]}
iam_actions: [ecs:*Service*, ecs:RegisterTaskDefinition, iam:PassRole, logs:CreateLogGroup]   # union → onboarding role
policies: [SEC-002 no public task IP, REL-003 health check, COST-001 right size]
cost_model: fargate(cpu, memory, desired_count) + logs(gb)
quotas: [ecs services per cluster]
tests: [unit, golden, nightly-sandbox]
```

The catalog drives five things automatically: what the architect may propose, the composition, the least-privilege onboarding role (template regenerated from the union of `iam_actions`), cost estimates, and which rules apply.

### 2.3 Coverage roadmap

| Tier | Blocks |
|---|---|
| T1 (batch 1–2) | vpc (or existing VPC), ecs_service (+ ECS Express Mode option), worker_service, alb + https (ACM), cloudfront (default HTTPS), rds_postgres, rds_mysql, ecr, secrets_manager, s3_static_site, cloudwatch_logs/alarms |
| T2 | elasticache_redis, sqs, scheduled_task / lambda_cron, lambda_api, route53_domain, waf, backups (AWS Backup), ses |
| T3 | aurora, opensearch, dynamodb, multi-env (staging/prod), multi-AZ HA presets, multi-region DR, EKS only on explicit request |
| Host (Compose) | app container, worker, postgres, mysql, redis, caddy (TLS), backups to S3-compatible storage |

### 2.4 Safety of change at scale

Deployments pin block versions; upgrading a block = a new plan the user approves (with `moved {}` blocks for refactors). Per-block CI: `tofu validate`, `tofu test` with mocked providers, tflint, checkov, golden; nightly apply/destroy in a sandbox account (needs owner OK and budget alarm).

## 3. Agent tool protocol ("clear commands for the agent")

### 3.1 Principles

1. Typed tools are the default path, and shell is a tool too: `shell.run` exists with scope `sandbox` (free), `investigate` (read-only allowlist on customer infra) or `envelope` (mutations inside a customer-approved envelope; full autonomy only on opt-in). See `05` "Agent autonomy and shell access". Every capability is a **typed tool**: name `domain.verb`, JSON Schema input and output, version.
2. Each tool declares a **risk tier**: `read` (no side effects) · `compute` (sandboxed work, e.g. build, validate) · `propose` (creates a plan) · `execute` (mutates infrastructure: callable only by the executor with an approved plan hash, never by an LLM).
3. CLIs (`tofu`, `docker buildx`, `trivy`, `hadolint`, `syft`, `git`) are wrapped by executors with fixed argv templates, allowlisted flags, no shell, scrubbed env, sandboxed workdir, timeouts, and JSON output parsing (`tofu show -json`, `trivy --format json`). `tofu.py` is the model to copy. AWS reads use boto3 with a read-only allowlist, not the AWS CLI.
4. Every call is audited (who, job, args hash, result, duration, cost) and secrets are redacted from inputs, outputs and logs.

### 3.2 Envelope

```json
// request
{"tool": "iac.plan", "version": "1", "args": {...}, "job_id": "…", "actor": "agent:architect", "idempotency_key": "…"}
// response
{"status": "ok | error | needs_approval | needs_input", "data": {...}, "evidence": [{"ref": "file:line|url|plan#path"}],
 "error": {"code": "TOFU_VALIDATE_FAILED", "message": "…", "retryable": false}, "logs_ref": "…", "duration_ms": 0}
```

### 3.3 Initial tool set

| Domain | Tools (tier) |
|---|---|
| repo | `repo.list_files`, `repo.read_file`, `repo.search` (read, text only, never execute) |
| analysis | `analysis.get_report`, `analysis.answer_question` (read / propose) |
| knowledge | `knowledge.search`, `catalog.list_blocks`, `catalog.get_block`, `runtime.resolve`, `image.list_base` (read) |
| docker | `docker.generate` (compute), `docker.lint` (read), `docker.build`, `image.scan`, `image.sbom` (compute) |
| iac | `iac.compose`, `iac.validate`, `iac.plan`, `iac.cost` (compute), `iac.policy_check` (read) |
| plan | `plan.submit` (propose → needs_approval), `plan.status` (read) |
| ops | `logs.query`, `metrics.query`, `aws.describe` (read), `host.status` (read) |
| shell | `shell.run(scope=sandbox)` (compute), `shell.run(scope=investigate)` (read), `shell.run(scope=envelope)` (execute inside an approved envelope), `envelope.request` (propose) |
| execute | `deploy.apply`, `deploy.rollback`, `deploy.destroy`, `host.run_step` (execute: executor only, approved hash required) |

### 3.4 One protocol, four surfaces

- **Internal agents** (LangGraph) call the registry in-process.
- **Host agent**: approved host plans are lists of the same typed steps (signed, Ed25519); the agent maps each step to its local executor. No free-form shell on customer servers.
- **MCP server** (built, [ADR-078](12-decisions-adr.md)): `read`, `compute` and `propose` tools only; approval stays in CloudPilot.
- **`cloudpilot` CLI** (Typer, for humans and CI): `cloudpilot analyze <repo>`, `cloudpilot docker generate`, `cloudpilot plan`, `cloudpilot approve <plan-hash>`, `cloudpilot deploy`, `cloudpilot logs`, `cloudpilot eject`, with `--json` and stable exit codes; it calls the same API.

Tool traces (inputs, outputs, outcomes) become the evaluation data and, later and only with consent, training data for CloudPilot-Jocks.

## 4. Phasing

| Batch | Work |
|---|---|
| 1 | Tool registry v1 + envelope + executors for tofu/docker/hadolint (WS1–WS3 use it); block manifests for T1 blocks needed by the bench; IR → blocks → OpenTofu for container + postgres/mysql/none (WS4) |
| 2 | pgvector knowledge store + ingestion pipeline + move in-code policies to files; T1 complete + host Compose renderer; `cloudpilot` CLI; nightly sandbox tests |
| 3 | Tenant knowledge + operational memory for the chatbot and fix plans; MCP server; T2 blocks |
