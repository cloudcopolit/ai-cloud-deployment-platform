# Secrets and variables management (design v0.1, Dec 22, 2026)

Owner question: manage secrets from CloudPilot and sync them to AWS (SSM / Secrets Manager) or the on-prem server, then redeploy so the app picks them up. Answer: **yes, CloudPilot is the place where people edit secrets, but the customer's target is the only place values live.** One-way push, versioned, pinned in each release, applied by a restart rollout.

## 1. Principles

1. **CloudPilot is the control plane, not the vault.** It stores names, environment, target reference (ARN / host path), version ids, who changed what and when. It never stores plaintext or reversible ciphertext of AWS secrets in its own database.
2. **The target is the source of truth for values:** AWS Secrets Manager in the customer's account; sealed files on the customer's host.
3. **One-way push (CloudPilot → target), no two-way sync.** Changes made directly in AWS are detected as drift (version id differs) and shown with "adopt" or "overwrite"; never silently merged.
4. **Write-only UI by default.** After saving, values are masked. Reveal is off by default; if enabled for Owners, it reads from the target through the role, requires re-authentication and is audited.
5. **Per environment.** Never copied between environments; prod values only in prod.
6. **Release pins secret versions** so a rollback restores the code, the config and the secret versions together.

## 2. AWS: storage choice

| Option | Cost | Versions usable by ECS | Use |
|---|---|---|---|
| **Secrets Manager, one secret per environment holding a JSON map** (default) | $0.40 per secret per month + $0.05 per 10k calls → ≈ $0.40 per environment | Yes: ECS `valueFrom` accepts `secret-arn:json-key:version-stage:version-id` | Default: cheap at one secret per environment, versioned, pin per release |
| SSM Parameter Store SecureString (standard) | Free to store (standard tier, 4 KB, 10k params/region) | Plain reference, no per-release pin in our design | Opt-in "zero cost" mode; rollback restores code/config but not old values |
| RDS-managed master secret (`manage_master_user_password`) | Secrets Manager price | Yes | Database credentials, rotated by AWS; CloudPilot never sees them |

## 3. AWS write and apply flow

```
UI (env = prod) → CloudPilot API (TLS, value only in memory, never logged)
  → assume customer role (External ID) → secretsmanager:PutSecretValue on cloudpilot/<project>/<env>
  → returns VersionId → store {key names, version_id, changed_by, changed_at}
  → "Apply": new release config = same image digest + new secret version_id
  → ECS task definition revision with valueFrom ...:<key>::<version_id> → rolling restart
  → health check → success, or automatic rollback to the previous task definition (previous version_id)
```

- No rebuild and no infra plan for a value change: the redeploy mode is **"same release, config change"** from `17`.
- Approval follows the environment's policy (dev: none inside the envelope; prod: approver required). The approval screen shows which keys changed (names only) and which services restart.
- The onboarding role gains `secretsmanager:CreateSecret/PutSecretValue/DescribeSecret/TagResource` limited to `arn:...:secret:cloudpilot/*`; the ECS task execution role gets `GetSecretValue` on the environment's secret only.
- Zero-knowledge option (later): the customer keeps values only in AWS (BYO secret ARN); CloudPilot stores the reference and never handles values.

## 4. Host (VPS / on-prem) flow

```
UI → browser encrypts each value with the agent's public key (sealed box) → CloudPilot stores ciphertext in transit only
  → signed "secrets update" step → agent decrypts → writes /etc/cloudpilot/<app>/<env>.env (root, 0600) or Docker secrets
  → keeps the previous version encrypted with the host key for rollback
  → docker compose up -d for the services that use the changed keys → health check → rollback on failure
```

CloudPilot never sees host plaintext. Same version ids and release pinning as AWS (version = hash-free counter recorded by the agent).

## 5. Build-time vs runtime

- Runtime secrets: injected at container start (ECS `secrets`, Compose env file / secrets).
- Build-time secrets (private package registry tokens): BuildKit `--mount=type=secret`, never in image layers or build args; stored the same way, flagged `build_time: true`.
- Public config (non-secret variables): stored in CloudPilot per environment, visible, versioned in the release config.

## 6. UX

- Variables tab per environment: key, type (secret / plain), used by (services), last changed (who, when), status chip (synced / drift / pending apply).
- Import a `.env` file (parsed in the browser), bulk edit, copy keys (not values) to another environment.
- After editing: banner "3 keys changed in prod: apply now (restarts api, worker)" → approval per policy → apply.
- Detected missing variables from analysis (`env_vars` in the report) appear as "required, not set" and block deploy.
- Logs and AI context redact known secret values (agent and CodeBuild log filters; for AWS the backend redacts by pattern because it does not keep values).

## 7. Data model (proposal)

`env_variables` (environment_id, name, kind `secret|plain|build_secret`, plain_value NULL for secrets, target_ref, current_version_id, status, updated_by, updated_at) · `env_variable_events` (variable_id, action, version_id, actor, at; never values) · `releases.secret_versions` JSONB `{target_ref: version_id}`.

## 8. Phases

S1 (batch 1 WS6): Secrets Manager per environment, write-only UI, ECS injection, apply = restart, rollback restores versions. S2: host sealed secrets with the agent. S3: drift detection + adopt, `.env` import, build secrets, SSM zero-cost mode, BYO secret ARN, rotation reminders.
