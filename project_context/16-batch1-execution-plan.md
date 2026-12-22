# 16 · Batch 1 execution plan: "deploy any single app" (Dec 22, 2026)

Branch: `feat/fix-gaps`. Goal of the batch: a repo **without a Dockerfile** goes from GitHub to a healthy HTTPS app in the client's AWS account through the normal approve-the-exact-plan flow, and we can prove it on a growing set of real repos. One PR to `dev` at the end of the batch (see the working agreement: big batches on feat/fix-gaps, one PR).

Constraints found in the code (plan around them):
- The deploy runner's network reaches only `*.amazonaws.com` (egress proxy). It cannot clone from GitHub. The **worker** (which has GitHub access) must fetch the source and upload it to the client's state bucket; **CodeBuild** builds from S3.
- The onboarding role (`backend/app/deploy/onboarding.py`) allows ec2/ecr/ecs/elb/iam/logs/rds/s3 only. CodeBuild, ACM, Secrets Manager writes (and later ElastiCache) need an **onboarding template v2** + updated permissions boundary, and existing accounts must be told to update their stack.
- The current `generate_hardened_dockerfile` (`cicd_generator.py` ~line 506) is a stub (hard-coded `node index.js`, `uvicorn main:app`, Java copies a jar it never builds). Rebuild it on the analysis report.
- Claude sandboxes have no Docker daemon: **Dockerfiles are tested in GitHub Actions**, not locally.

## Workstreams (in order)

### WS0 · Housekeeping
- Next.js → ≥16.4.5; orjson → patched version; re-run `pip-audit`/`pnpm audit`.
- Self-host Rajdhani: `@fontsource/rajdhani` (npm) or `next/font/local` with committed woff2; build works offline.
- `deploy.yml`: skip cleanly when the AWS role/environment variables are absent (no red runs).
- Done when: Security workflow green, `pnpm build` passes offline.

### WS1 · Dockerfile generator v1 (core)
- New package `ai/src/cloudpilot_ai/deployment/dockerfile/`:
  - `spec.py`: `BuildSpec` (language, framework, runtime version, package manager, install/build/start commands, port, health path, static output dir, workdir/service path, system packages) derived **only** from the analysis report + manifest files, each field with evidence.
  - `detect.py`: package manager from lockfiles (package-lock/pnpm-lock/yarn.lock/bun.lockb; requirements.txt/poetry.lock/uv.lock/Pipfile.lock; go.mod; pom.xml/build.gradle(.kts); Gemfile.lock), runtime versions from `engines`, `.nvmrc`, `.python-version`, `runtime.txt`, `go.mod`, `java.version`; start command from Procfile → package.json `start` → framework default (Django `gunicorn <proj>.wsgi`, Flask `gunicorn <module>:<app>`, FastAPI `uvicorn <module>:<app>`, Rails `bundle exec puma`, Spring jar).
  - `templates/`: node (generic), nextjs (standalone output), static (Vite/CRA/Angular → `nginxinc/nginx-unprivileged`), python (pip/poetry/uv × gunicorn/uvicorn), go (distroless), java (maven/gradle build stage + JRE), ruby/rails (assets precompile). PHP/Laravel and .NET in batch 2.
  - `dockerignore.py`, `validate.py` (non-root `USER`, pinned base tags, `EXPOSE` = port, no secrets in `ARG/ENV`, `.dockerignore` excludes `.env*`, `.git`, `node_modules`).
  - Output `GeneratedDockerfile {content, dockerignore, base_image, assumptions[], evidence[], confidence}`. Unknown required facts → an ambiguity **question** (`missing_info`), never a guess. LLM may propose a missing start command only through the GroundingGate.
- Wire into analysis: per service `dockerfile: existing|generated|unsupported`; `NO_DOCKERFILE` becomes a warning, not a refusal; recommendation text no longer says "does not generate Dockerfiles yet". `cicd_generator.generate_hardened_dockerfile` delegates to the new module.
- API/UI: show the generated Dockerfile on the analysis and architecture pages (read-only, copy, "open PR" in batch 2).
- Tests: golden files per corpus repo + unit tests per template + validator tests. Coverage stays ≥ the gates.

### WS2 · Test harness: "try it on everything"
- `ai/eval/real_repos.yaml`: corpus with pinned commit SHAs, expected stack, needed services (postgres/mysql/redis), env placeholders, health path. Start with the 8 benchmark repos, grow to 30 (Laravel, NestJS, FastAPI, Express+Mongo, Vite SPA, Angular, Gin, Fiber, Quarkus, Rails 7, Django+Celery, monorepo with turbo…).
- CLI `python -m cloudpilot_ai.cli dockerfile <path> [--service <dir>]` (prints Dockerfile + spec) for fast iteration.
- Workflow `.github/workflows/dockerfile-bench.yml` (manual + on push to `feat/fix-gaps`): matrix over the corpus → clone at SHA → analyze → generate → `docker build` → run with service containers and placeholder env → wait for port/health (60 s) → JSON result. Summary table in the job summary, results artifact. Informational at first (does not block), becomes a gate once ≥ 80%.
- Same corpus feeds `scripts/local_bench.py` (analysis → architecture → deploy guard) with the dev mirror.

### WS3 · Build in the client's AWS account (CodeBuild)
- Worker step `source`: download the GitHub tarball at the approved commit SHA (GitHub App installation token / `GITHUB_TOKEN`), inject generated `Dockerfile` + `.dockerignore` if the repo has none, upload to `s3://<state-bucket>/builds/<deployment_id>/source.tar.gz` with the assumed role. Record sha256 of the archive.
- Small OpenTofu stack `build` (per project): ECR repository (scan on push, immutable tags), CodeBuild project (privileged Docker, small compute, 20 min timeout), log group, IAM role limited to that bucket prefix + that ECR repo. Applied through the same plan/approval flow on first deploy.
- Runner step `build`: `StartBuild` → poll → read the pushed image **digest** → feed `image` into the main stack. The plan hash covers Dockerfile hash + source archive hash + digest.
- Deployment steps gain `SOURCE` and `BUILD` (migration updating step names/status CHECKs; never edit applied migrations). Build logs streamed to the deployment page (CloudWatch).
- Onboarding template **v2**: codebuild, ecr:CreateRepository/PutImage scoped, acm, secretsmanager:CreateSecret/PutSecretValue scoped to `cloudpilot/*`, logs for CodeBuild; boundary updated; `aws_accounts.onboarding_version`; UI banner "update your CloudPilot stack".
- Deploy form: default **Build from repository**; "Use an existing image digest" stays as advanced.

### WS4 · Composable stacks, step A
- Split `infrastructure/opentofu/stacks/container-postgres` into modules (network, web-service, postgres) and add `mysql`; root stack takes `database_engine = none | postgres | mysql`.
- Deploy guard (`modules/deployments/service.py`): replace "archetype == container-postgres" with "every component maps to a supported block" (`vpc, alb, ecs_service ×1, ecr, secrets_manager, cloudwatch, rds(postgres|mysql)?`).
- Recommender: plans without DB and with MySQL are `automated`; costs per block.
- Detection fixes: `@neondatabase/serverless`, `@vercel/postgres`, `drizzle-orm` + pg, `prisma` provider → postgres; one service with several engines (spring-petclinic H2/MySQL/Postgres profiles) → ask which one, never two RDS.

### WS5 · HTTPS and custom domains
- No domain: offer CloudFront in front of the ALB for HTTPS on `*.cloudfront.net` (no certificate work) as the default public option; ALB stays private to CloudFront.
- With a domain: ACM certificate with DNS validation; show the CNAME records to add (works with any DNS provider); auto-create in Route 53 if the zone is in the account. 443 listener + HTTP→HTTPS redirect. Policy checks updated (443 public when public opt-in). The `HTTP_ONLY` risk disappears.

### WS6 · Environment variables and secrets
- Analysis `env_vars` pre-fill names; user fills values on the deploy form; each marked plain or secret.
- Plain values → stack `environment` variable (already supported). Secret values → sent once to the runner, written to the client's Secrets Manager (`cloudpilot/<project>/<env>/<NAME>`), task definition references ARNs. **CloudPilot DB stores names + ARNs only**, never values (AGENTS.md rule 7). Rotate/update = new value → new secret version → redeploy.
- API: `GET/PUT /projects/{id}/environments/{env}/variables` (names, kinds, non-secret values), secret values only on the deploy/rotate request.

### WS7 · Blockers as choices + small fixes
- `SECRET_COMMITTED` gets answers: `test-value-continue`, `ignore-file`, `stop`; Rails sample becomes answerable.
- `/projects` N+1 check; spring double-RDS bug covered by WS4.

### WS8 · UI/UX foundation (see 18-uiux-frontend-guide.md)
- TanStack Query + API types generated from FastAPI OpenAPI (`openapi-typescript`, CI check for staleness).
- Missing shadcn primitives (tabs, select, tooltip, table, command, sheet, alert-dialog).
- Status/severity chips (shape + symbol + text), question cards for BLOCKED answers, data states with request id.
- Files tab with lazy Monaco showing the generated Dockerfile/.dockerignore; env vars & secrets table; deploy timeline with build logs.
- Self-hosted fonts; SEO basics on the public pages (metadata, sitemap.ts, robots.ts, OG image, JSON-LD) and `noindex` on the app; bundle budget check in `pnpm build`.

### Additions from the Dec 22 designs

| Workstream | Added scope | Design |
|---|---|---|
| WS0 | `/projects` fixed query count, `scripts/dev/quick-check.sh` and `gate.sh`, deploy workflow behind `DEPLOY_ENABLED` | `28` |
| WS1 | Provider model, `BuildPlan` contract, determinism kit (golden files, shuffled input, purity scan) | `19` |
| WS3 | Quick-create link with callback instead of copying the role ARN, Connections page | `24` |
| WS4 | Block manifests; autoscaling and size presets (min/max tasks); RDS storage autoscaling; Multi-AZ in the prod preset; scaling readiness findings | `20`, `25` |
| WS6 | One Secrets Manager secret per environment, versions pinned per release, apply = rolling restart | `23` |
| WS7 | Anything critical for a client is an explicit choice, off by default | `29`, `30` |
| Cross-cutting | Tool registry v1 (typed tools, risk tiers, envelope); plain-language plan; benchmark corpus growth; batch report | `20`, `29`, `batch-reports/` |

Owner decisions for the admin consoles (`31`): staff sign in with GitHub organization SSO; refunds above $100 need a second person; restricted environments are on every paid plan.

## Acceptance for the batch PR

| Check | Target |
|---|---|
| Unit/integration gates | all green, backend coverage ≥ 90% |
| `dockerfile-bench` (8 repos) | ≥ 6/8 build + run + respond |
| Local benchmark deploy guard | ≥ 5/8 deployable unattended |
| Real AWS end-to-end | `heroku/node-js-getting-started` (no Dockerfile) and taskboard-crud deployed from repo via CodeBuild with HTTPS, then destroyed; cost < $3. Needs the owner's OK and a fresh test environment |
| Security workflow | green |

## Suggested commit sequence

1. WS0 bumps + font + deploy.yml skip
2. WS1 BuildSpec + detect + templates (node, python, go) + validator + tests
3. WS2 corpus file + CLI + dockerfile-bench workflow → first measurement
4. WS1 remaining templates (nextjs, static, java, rails) driven by bench failures
5. WS1 wiring into analysis/recommendation + UI display
6. WS4 detection fixes + modules + guard + mysql/none
7. WS3 source upload + build stack + runner step + migration + onboarding v2 + form
8. WS6 env/secrets
9. WS5 HTTPS (CloudFront default, ACM for domains)
10. WS8 UI foundation alongside WS1/WS3/WS6 (Files tab, question cards, env table, timeline)
11. WS7 blockers as choices; re-run all benchmarks; update skill 04 and project docs; open PR
