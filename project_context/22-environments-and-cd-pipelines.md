# Environments and continuous delivery: CI stays in the repo, CD is CloudPilot (design v0.1, Dec 22, 2026)

Owner request (Dec 22, 15:49): environments chosen by the customer (dev, testing, staging, prod, …), redeploy, staged pipelines owned by CloudPilot, GitHub and GitLab, always the latest code, an easy tool. **CI (lint, tests) stays in the customer's repo; CD (build, plan, approve, deploy, verify, promote) is CloudPilot.**

## 0. What exists today

`Deployment.environment` is a string (`staging` default, `production`), `promoted_from_id`, `rolled_back_from_id`, `trigger_type=MANUAL`; promote and rollback work for the single stack. The GitHub webhook (`backend/app/modules/webhooks/service.py`) verifies HMAC and only records commits on deployment branches; Q-11 says no auto-deploy without explicit opt-in + approval. GitHub only (GitHub App).

## 1. What the market does

- Railway: every project starts with a production environment; environments are isolated copies of all services; each service per environment has its own deploy trigger branch (e.g. staging branch → staging, main → production); PR environments are temporary copies of a base environment; sealed secrets are not copied when an environment is duplicated; each environment has its own private network.
- Flightcontrol (BYOC, AWS): one project, many environments, config in the dashboard or `flightcontrol.json` with a JSON schema; preview environments per pull request filtered by labels, base/head branches and watch paths; preview environments share AWS resources (one RDS/ElastiCache) to keep cost low.
- Vercel: Deployment Checks hold a production deployment until required checks pass, reading GitHub commit statuses and check runs; Force Promote for emergencies.
- GitHub Deployments API: external services post deployment statuses (queued, in_progress, success, failure, inactive…) with `environment_url` and `log_url`, shown on the repo and PR.
- OIDC from CI: GitHub Actions jobs with `id-token: write` get a signed JWT (claims include repository, ref, environment, run_id; custom `aud`); GitLab CI `id_tokens:` with a custom `aud` gives the same for third-party services. No long-lived deploy keys in CI.

## 2. Concepts

| Concept | Meaning |
|---|---|
| **Environment** | Named stage of a project (`dev`, `testing`, `staging`, `prod`, any custom name), with its own target, source rule, sizing preset, variables/secrets, domain, approval policy, isolation |
| **Release** | Immutable bundle: `commit_sha` + `image_digest` + `config_version` + block versions. Built **once**, promoted through environments unchanged |
| **Deployment** | A release applied to one environment (infra plan hash + approval + result) |
| **Pipeline** | Ordered stages and gates for a project, from UI or optional `cloudpilot.yaml` |
| **Preview environment** | Ephemeral environment per pull/merge request, with a TTL and a cost cap |

## 3. Environment settings

- **Target:** AWS account + region (recommend a separate AWS account or at least a separate stack/VPC for prod) or a host (recommend a separate server for prod; same host allowed for dev/testing as separate Compose projects).
- **Source rule:** branch (`develop` → dev, `main` → staging), tag pattern (`v*` → prod), PR/MR (→ preview), or manual only.
- **Auto-deploy:** per environment; **off for prod by default** (Q-11 holds: prod auto-deploy only by explicit opt-in).
- **Approval policy:** none (inside an approved envelope, typical for dev), any team member, specific role (Owner/Admin), or N approvers; branch restrictions; freeze windows.
- **Sizing preset:** dev (smallest, single AZ; scheduled stop or scale-to-zero only if the client turns it on), staging (like prod, smaller), prod (multi-AZ, backups, alarms, deletion protection).
- **Variables and secrets:** per environment; secrets never copied between environments; values stored in the target (Secrets Manager / sealed on host). Full design: `18-secrets-management.md`.
- **Domain:** per environment (`dev.app.com`, `app.com`), HTTPS by default.
- **Data:** each environment has its own database; never copy prod data down; optional seed/anonymised snapshot job later.

## 4. Pipeline stages (CloudPilot CD)

```
trigger → source (exact SHA) → wait for CI (repo checks) → build once (image digest) → scan
       → plan per env (OpenTofu / Compose) → policy + cost → approve (env policy) → deploy (strategy)
       → verify (health + smoke + custom checks) → promote gate → next environment … → notify
       ↳ verify fails → automatic rollback to the previous release of that environment
```

- **Wait for CI:** read GitHub check runs/commit statuses or GitLab pipeline status for the SHA; required check names configurable; skip if the repo has no CI; Force deploy with reason (audited).
- **Build once:** CodeBuild (AWS), the host, or the CloudPilot sandbox builder; push to the target registry; the digest is the release identity.
- **Deploy strategies:** rolling (default); blue-green for ECS/hosts (later); canary later.
- **Verify:** health endpoint, optional smoke URL list, optional customer check (a GitHub/GitLab job triggered with the environment URL, result read back), alarms quiet for N minutes.
- **Promote gate:** automatic (dev → testing when verify passes) or manual (staging → prod with approval).
- **Concurrency:** one deployment per environment at a time; newer pushes supersede queued ones; prod queue never skipped.

## 5. Triggers and "always the latest code"

| Trigger | How |
|---|---|
| Push to branch | GitHub App / GitLab webhook (HMAC or `X-Gitlab-Token`), deduplicated by delivery id; pipeline uses the **exact pushed SHA**, never "branch head at build time" |
| Tag / release | Tag pattern rule → prod candidate release |
| PR/MR opened/updated/closed | Create/update/destroy preview environment; filters: labels, base/head branch, watch paths |
| Redeploy (UI/CLI) | Modes: same release (config/secret change only) · latest commit of the branch · rebuild without cache · roll back to release N |
| From customer CI | `cloudpilot/deploy` GitHub Action and a GitLab CI component: the job sends its OIDC token (custom `aud=cloudpilot`); CloudPilot verifies issuer, signature, audience, repository id, ref and environment claims against the project's trust rules. No API keys in the repo |
| API / CLI | `cloudpilot deploy --env staging --ref <sha>`; `cloudpilot promote --from staging --to prod`; `cloudpilot rollback --env prod --to <release>` |
| Fallback | Periodic poll of the source branch if webhooks fail (missed delivery) |

Source access: GitHub App installation token (short-lived, scoped to the repo) and GitLab OAuth app / project access token (gitlab.com and self-managed URL); shallow clone at the SHA, submodules optional; source never stored after the build.

## 6. Feedback into the repo

- GitHub: Deployments API per environment with statuses (`queued → in_progress → success/failure`, `environment_url`, `log_url`), a check run "CloudPilot plan" (summary, cost delta, blocking policies), a PR comment with the preview URL.
- GitLab: environments + deployments API, merge-request note with the preview URL, commit status.

## 7. Optional config as code: `cloudpilot.yaml`

UI first; the file is optional, validated by a published JSON schema, and the UI shows when the file controls a setting.

```yaml
version: 1
environments:
  dev:     {target: aws:dev-account/eu-central-1, branch: develop, auto_deploy: true,  approval: none,  size: dev}
  staging: {target: aws:prod-account/eu-central-1, branch: main, auto_deploy: true,  approval: any,   size: staging}
  prod:    {target: aws:prod-account/eu-central-1, tags: "v*",   auto_deploy: false, approval: {role: admin, count: 1}, size: prod,
            domain: app.example.com, promote_from: staging}
previews: {enabled: true, base: staging, labels: [preview], ttl_hours: 72, share_database: true}
pipeline:
  wait_for_checks: [test, lint]
  verify: {health: /healthz, smoke: [/, /api/health], quiet_minutes: 5}
```

## 8. Data model (proposal, needs ADR)

`environments` (project_id, name, target_id, source_rule JSONB, auto_deploy, approval_policy JSONB, size_preset, domain, isolation, sort_order) · `environment_variables` (environment_id, name, is_secret, value_ref) · `releases` (project_id, commit_id, image_digest, config_version, block_versions JSONB, created_by, created_at) · `pipeline_runs` (project_id, trigger, ref, sha, status) + `stage_runs` · `deployments.environment_id` + `release_id` (migrate the string column) · `preview_environments` (environment_id, pr_number, expires_at) · `ci_trust_rules` (project_id, provider, repository_id, ref pattern, environment claim) · `repositories.provider` (`github | gitlab`) + `base_url` for self-managed GitLab.

## 9. Host targets

Same model: an environment maps to a host (or a Compose project namespace on a host). Build once on the CI/sandbox builder or the host, keep the previous release's images for instant rollback, Caddy routes per environment domain.

## 10. Phases

| Phase | Scope |
|---|---|
| E1 (batch 2) | Environments table + per-env variables/secrets/domain + release object + manual deploy/redeploy/promote/rollback between environments + GitHub Deployments statuses |
| E2 | Auto-deploy per environment from push/tag (opt-in for prod), wait-for-CI gate, verify + auto rollback, `cloudpilot` CLI deploy/promote |
| E3 | Preview environments per PR (TTL, shared DB option, cost cap), PR comments, `cloudpilot.yaml` |
| E4 | GitLab (gitlab.com + self-managed): webhooks, OAuth, statuses, CI component; GitHub Action with OIDC |
| E5 | Blue-green/canary, freeze windows, multi-approver, drift detection |
