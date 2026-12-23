# 07 · Workflows & Sequences

> ✅ = matches code today · 📋 = from the AI brief / README · 💡 = proposed.

## 1. Sign-in with GitHub ✅

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant API as FastAPI
    participant GH as GitHub
    participant DB as PostgreSQL
    B->>API: GET /auth/github/login
    API-->>B: 307 → GitHub authorize (scope read:user user:email)<br/>Set-Cookie oauth_state (HttpOnly, 10 min)
    B->>GH: user approves
    GH-->>B: 302 → /auth/github/callback?code&state
    B->>API: GET /auth/github/callback (+cookie)
    API->>API: compare_digest(state, cookie)
    API->>GH: POST access_token (code)
    GH-->>API: OAuth token (used once, not stored)
    API->>GH: GET /user (+ /user/emails if hidden)
    API->>DB: upsert users (by github_user_id)
    API-->>B: 302 → {FRONTEND_URL}/dashboard<br/>Set-Cookie access_token (HttpOnly, SameSite=Lax, 30 min)
    Note over API,GH: handled GitHub exchange/profile failures → 302 {FRONTEND_URL}/login?error=github_failed
    B->>API: GET /auth/me (cookie)
    API->>DB: load user
    API-->>B: UserRead
```
📋 **Next:** in the same transaction as `upsert_github_user` on first login, create a personal `team`, an `OWNER` `team_members` row and a `FREE` `subscription`.

## 2. Connect a repository 📋💡

```mermaid
sequenceDiagram
    autonumber
    participant U as User (ADMIN+)
    participant API
    participant GH as GitHub (App)
    participant DB
    U->>API: GET /github/installations
    API->>GH: list installations/repositories (user-to-server token)
    U->>API: POST /projects/{id}/repositories {github_repository_id}
    API->>DB: INSERT repositories (metadata only)
    API->>GH: list branches
    API->>DB: INSERT branches (default branch flagged)
    U->>API: PUT /repositories/{id}/deployment-branch {main}
    API->>DB: set is_deployment_branch (unique partial index)
    API->>GH: register/confirm webhook
    GH-->>API: POST /webhooks/github (push) [HMAC verified]
    API->>DB: INSERT commits (idempotent on repository_id+sha)
```
Signing in does **not** grant repo access; access comes from the GitHub App installation (README).

## 3. Analysis workflow (AI brief sequence, adapted to the schema) 📋

The brief's diagram, restated with our tables:

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant API as FastAPI
    participant DB as PostgreSQL
    participant W as Worker 💡
    participant O as Orchestrator
    participant CM as Comm. Module
    participant RA as Analysis Agent
    participant AWS as AWS Discovery (optional)
    participant AR as Architecture Agent

    U->>API: POST /repositories/{id}/analyses
    API->>DB: INSERT repository_analyses (QUEUED) + agent_runs
    API-->>U: 202 {job_id}
    W->>DB: claim job (SKIP LOCKED) → RUNNING
    W->>O: run(job)
    O->>CM: analyze repo & infra
    par repository
        CM->>RA: AnalysisRequest (+ resolved GitHub token inside CM)
        RA->>RA: fetch tree, parse files as data (no execution)
        RA-->>CM: AgentResult(AnalysisReport)
    and infrastructure (optional, read-only)
        CM->>AWS: discover resources (STS AssumeRole, read-only)
        AWS-->>CM: infra findings | error
    end
    CM-->>O: repo findings + infra findings
    O->>O: validate & combine → AnalysisReport
    O->>O: evaluate blockers (is_deployable)
    alt required info missing / blockers / unsupported
        O->>DB: save report, status BLOCKED
    else analysis sufficient
        O->>CM: submit AnalysisReport
        CM->>AR: generate plan
        AR-->>CM: ArchitecturePlan
        CM-->>O: plan
        O->>O: validate plan
        O->>DB: save architecture_versions + cost_estimates, status SUCCESS
    end
    U->>API: GET /analyses/{id}
    API->>DB: read persisted status/results
    API-->>U: JSON
```

## 4. Architecture editing & approval 📋 (Phase 2)

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Architecture Agent creates version N
    DRAFT --> DRAFT: user edits → NEW version N+1 (old kept, SUPERSEDED)
    DRAFT --> VALIDATED: rule checks pass
    DRAFT --> INVALID: rule checks fail
    INVALID --> DRAFT: user fixes (new version)
    VALIDATED --> APPROVED: ADMIN approves (human)
    APPROVED --> SUPERSEDED: newer version approved
    SUPERSEDED --> [*]
```
Version statuses are 💡 proposals (`architecture_versions.status` is an unconstrained string in the ERD).

## 5. Connect an AWS account

```mermaid
sequenceDiagram
    autonumber
    participant U as Admin
    participant API
    participant C as Customer's AWS account
    U->>API: Add the account number and region
    API-->>U: CloudFormation stack: roles, boundary, private bucket, build project
    U->>C: Create the stack (one click, or one command)
    loop while the page is open
        API->>C: Assume the role with the External ID
        API->>C: Assume it without the External ID
    end
    Note over API,C: ACTIVE only when the first succeeds and the second is denied
```

No access keys are ever collected or stored.

## 6. Deployment

```mermaid
sequenceDiagram
    autonumber
    participant U as Admin
    participant API
    participant W as Worker (internet)
    participant R as Runner (AWS role)
    participant AWS as Customer's account
    U->>API: Deploy this version to this environment
    API->>API: Preflight: account, design, variables, access list
    W->>W: Download the commit, add the generated Dockerfile
    W->>AWS: Upload through a presigned address
    R->>AWS: Build the image with CodeBuild
    R->>AWS: OpenTofu plan, policy checks, monthly cost
    R-->>U: Plan and its hash, waiting for approval
    U->>API: Approve this hash
    U->>API: Apply
    R->>AWS: Apply exactly the approved plan file
    R->>AWS: Release command once, then a rolling update
    W->>AWS: Open the public address
    W-->>U: SUCCESS, or FAILED with the step and its log
```

A repeat deployment of an image skips the source and build steps. Promote and roll back are this sequence from the plan onwards.

## 7. Deployment states

```mermaid
stateDiagram-v2
    [*] --> SOURCE_QUEUED: from the repository
    [*] --> QUEUED: from an image
    SOURCE_QUEUED --> FETCHING_SOURCE
    FETCHING_SOURCE --> QUEUED
    QUEUED --> BUILDING
    BUILDING --> PLANNING
    QUEUED --> PLANNING
    PLANNING --> AWAITING_APPROVAL
    PLANNING --> BLOCKED: policy
    AWAITING_APPROVAL --> APPLY_QUEUED
    AWAITING_APPROVAL --> CANCELLED: rejected
    APPLY_QUEUED --> APPLYING
    APPLYING --> VERIFY_QUEUED
    VERIFY_QUEUED --> VERIFYING
    VERIFYING --> SUCCESS
    SUCCESS --> [*]
```

Any running state can end in `FAILED`, or in `TIMED_OUT` when its process stops reporting. `CANCELLED` is possible while a deployment waits, until apply starts; a running build or plan cannot be interrupted yet. Destroying is a deployment of its own: `DESTROY_QUEUED → DESTROYING → DESTROYED | DESTROY_FAILED`.

## 8. Monitoring → incident → self-healing (Phase 3) 📋💡

```mermaid
sequenceDiagram
    autonumber
    participant M as Monitoring (Prometheus/CloudWatch)
    participant API
    participant DB
    participant AG as Diagnosis/Healing Agent
    participant U as Human (ADMIN+)
    participant TF as Executor
    M->>API: alert (metric, threshold, actual)
    API->>DB: INSERT alerts (FIRING)
    API->>DB: INSERT incidents (OPEN, alert_id, deployment_id)
    API->>AG: diagnose(incident)  [agent_runs]
    AG-->>API: root_cause, diagnosis, proposed healing_actions + risk_level
    API->>DB: UPDATE incidents (INVESTIGATING), INSERT healing_actions (PROPOSED)
    alt healing action changes AWS
        API->>DB: INSERT approvals (PENDING)
        U->>API: approve / reject
        API->>TF: execute action only after authorized approval
    else action does not change AWS and policy allows auto-heal
        API->>TF: execute action
    end
    TF->>DB: healing_actions EXECUTING → SUCCEEDED/FAILED
    API->>DB: incident MITIGATING → RESOLVED → CLOSED
```
"Policy-based self-healing" (README Phase 3) means an explicit, reviewable policy may auto-execute only actions that do not change AWS. **Default = require approval.** Every AWS-changing action requires a recorded, authorized human approval before execution through the deploy-role boundary; an LLM never holds the authority itself.

## 9. Job claiming & recovery 💡

```mermaid
flowchart TD
    A[Worker loop] --> B{claim QUEUED job<br/>FOR UPDATE SKIP LOCKED}
    B -- none --> A
    B -- job --> C[status=RUNNING + heartbeat]
    C --> D[run Orchestrator]
    D --> E{outcome}
    E -- SUCCESS/BLOCKED/FAILED --> F[persist + finish]
    E -- exception --> G[ErrorInfo INTERNAL_ERROR → FAILED]
    H[Sweeper every minute] --> I{RUNNING and heartbeat stale?}
    I -- retryable --> J[re-queue]
    I -- else --> K[TIMED_OUT]
```