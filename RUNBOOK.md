# CloudPilot · RUNBOOK

How to run, operate and recover CloudPilot locally and against a sandbox AWS account.
For the big picture read `PLANNING.md`; for evidence per session read `WORKLOG.md`.

## 1. Prerequisites

- Docker Desktop (Compose v2), Node 22 + pnpm (only for the browser tests), Git Bash on Windows.
- `.env` from `.env.example` (git-ignored). Secrets live only there and in `secrets/` (git-ignored,
  docker-ignored). Never paste values into chat, issues or logs.

| Variable | Needed for |
|---|---|
| `CLOUDPILOT_AWS_ACCESS_KEY_ID`, `CLOUDPILOT_AWS_SECRET_ACCESS_KEY`, `CLOUDPILOT_AWS_REGION` | CloudPilot's own AWS identity (assumes customer roles). Empty = deployments disabled. |
| `ARCHITECT_AUTOMATED_ARCHETYPES=true` | priced, deployable architecture plans (off = prototype template only) |
| `GITHUB_DEV_MIRROR_URL=http://github-dev-mirror:8080` | dev only: analyze `examples/*` as `cloudpilot-examples/*` |
| `GITHUB_TOKEN` / GitHub App variables | more GitHub quota, private repositories |
| `ANTHROPIC_API_KEY` etc. | optional language-model step (MOCKED-ONLY without keys) |

## 2. Start, stop, reset

```sh
docker compose up -d --build --wait   # db, localstack, backend, worker, deploy-runner,
                                      # egress-proxy, github-dev-mirror, frontend
docker compose ps
docker compose logs -f backend worker deploy-runner
docker compose down                   # keep data
docker compose down --volumes         # wipe the dev database
```

UI: http://localhost:3000 · API: http://localhost:8000 (OpenAPI at `/docs`).
Dev sign-in (only when `DEV_LOGIN_ENABLED=true`): Alice (OWNER), Bob (ADMIN), Carol (MEMBER).

## 3. Quality gates

```sh
scripts/check.sh            # backend + ai + frontend (lint, types, tests, coverage, build)
scripts/e2e.sh              # isolated browser suite: fake GitHub, throwaway DB, ports 3100/8100
node frontend/scripts/contrast.mjs
```

`scripts/e2e.sh` never touches real GitHub or AWS. The real-AWS flow is separate (section 6).

CI (`.github/workflows/`) runs on every pull request, stacked ones included: backend lint/types/tests
and a **migrations** job (one head, upgrade, `alembic check`, append-only audit trigger, downgrade and
back), AI, frontend (with contrast), **End-to-end** (`scripts/e2e.sh` unchanged), infrastructure
(OpenTofu fmt/validate, TFLint, Hadolint, Compose, Trivy, the deploy-runner image offline, the egress
allowlist) and security (Gitleaks, pip/pnpm audit, **Semgrep**). CodeQL is not available on this
private Free-plan repository (GitHub answers 403), so Semgrep is the SAST step. Accepted findings
are inline `trivy:ignore` / `nosemgrep` comments with the reason and ADR.

## 4. Connect an AWS account (once per account)

1. UI → **AWS accounts** → connect the 12-digit account id (ADMIN/OWNER).
2. **Download onboarding template** and deploy it in that account, e.g.
   ```sh
   scripts/aws.sh cloudformation deploy --region us-east-1 \
     --stack-name <stack shown in the UI> --template-file /work/<path to the json> \
     --capabilities CAPABILITY_NAMED_IAM
   ```
   It creates the deploy role (trusted only by CloudPilot's principal with this account's External
   ID), its permission boundary, and the encrypted state bucket.
3. **Verify connection**: a real STS AssumeRole with the External ID; the card must show
   "AssumeRole without the External ID is denied".

## 5. Deploy, approve, destroy

1. Architecture page (automated plan) → **Deploy this architecture**.
2. Image pinned by digest (`…@sha256:…`), allowed CIDR (**Use my IP**) → **Create the OpenTofu plan**.
3. Review resources, cost and policy checks → tick the review box → **Approve plan** (binds to the plan's SHA-256).
4. **Apply this plan to AWS** → watch steps; RDS takes several minutes.
5. Health check passed → live URL (reachable only from the allowed CIDR, HTTP).
6. **Destroy deployment** (type `destroy`) → wait for "Destroyed" and the zero-resource proof.

## 6. The real-AWS end-to-end run

```sh
scripts/real-flow.sh
```

Starts or refreshes the dev stack, drives the whole flow in a browser against the sandbox account,
destroys everything, and writes `test-runs/<date>/run-<time>/` (git-ignored): `screenshots/`,
`CHANGES.md`, `RESULT.md` (steps with durations, health output, zero-resource check, CloudTrail
session names, cost). The test image is `cloudpilot-examples/reference-app:v1` in the account's ECR;
rebuild and push it with:

```sh
REPO=<account>.dkr.ecr.us-east-1.amazonaws.com/cloudpilot-examples/reference-app
docker build --platform linux/amd64 -t $REPO:v1 examples/reference-app
scripts/aws.sh ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin ${REPO%%/*}
docker push $REPO:v1
```

## 7. When something goes wrong

| Symptom | What to do |
|---|---|
| Somebody of the staff cannot sign in to the console | The page says why. "Not on the list": a superadmin adds them, or on the server `python -m app.ops.staff add <login> <role>`. "Has not allowed this application": an owner of the GitHub organization approves the OAuth app. |
| The console answers "permission denied for table" | A migration ran and the console's role did not get its rights: see section 8. |
| Something is broken for everybody | Console, Switches: turn the part off, with a sentence for customers. Then look for the cause. |
| Servers page says servers are disabled | On AWS: `PLATFORM_SERVER_KEYS` is empty, see section 9. Elsewhere: make a key pair (`python -m app.servers.signing`), set `AGENT_SIGNING_PUBLIC_KEY` for every process and `AGENT_SIGNING_KEY` for the deploy runner only. |
| A server is "Not heard of" | On the server: `systemctl status cloudpilot-agent`, `journalctl -u cloudpilot-agent`. Applications go on running without it. |
| `FAILED` · `SERVER_DID_NOT_ANSWER` | The server did not fetch its order within an hour. Start the agent and deploy again. |
| A database on a server has to go back | On the server: `cloudpilot-agent status` for the name, then `cloudpilot-agent restore <name> /var/backups/cloudpilot/<name>/<file>`. What is there now is saved first. |
| Deployment stuck in PLANNING/APPLYING | `docker compose logs deploy-runner`. A runner silent for `DEPLOY_RUNNER_STALE_AFTER_S` (300 s) is swept to `TIMED_OUT`; destroy is then offered. |
| A team says its analyses or deployments wait although others get through | Whoever had least in the last hour goes first, and of one team at most three of a kind are worked on at once. If all lines are long, add workers or runners; `TEAM_ANALYSES_AT_ONCE`, `TEAM_DEPLOYMENTS_AT_ONCE` and `TEAM_QUESTIONS_AT_ONCE` change the three. |
| `FAILED` · `APPLY_FAILED` | The page lists resources that exist; fix the cause, then **Destroy** (never re-apply blindly). |
| `FAILED` · `HEALTH_CHECK_FAILED` | Infrastructure is still running. Check the log group `/cloudpilot/<deployment-id>`; destroy or fix the image. |
| `DESTROY_FAILED` | Retry destroy. If tagged resources remain, list them: `scripts/aws.sh resourcegroupstaggingapi get-resources --tag-filters Key=cloudpilot:deployment-id,Values=<id>`. |
| State lock held after a crash | The lock file is `deployments/<id>/terraform.tfstate.tflock` in the state bucket; remove it only after confirming no runner is working on that deployment. |
| Verification fails | Re-deploy the onboarding template; the External ID shown in the UI must match the trust policy. |
| Network flakes pushing images | Re-run `docker push` (layers resume). |
| `real-flow.sh` stops before the browser ("the dev stack did not start") | A registry or npm download timed out. The script already retried the build three times and wrote `RESULT.md`; run it again. |
| Frontend build fails at `ls -d node_modules/.pnpm/@next+swc-*` | pnpm skipped Next's native compiler after a failed download; rebuild (`docker compose build frontend`). Without this guard the image hung at start-up. |
| "… is already connected to this project" for `cloudpilot-examples/*` | The dev mirror is serving old code; `docker compose restart github-dev-mirror` (`real-flow.sh` does this). |
| Destroy shows "Destroying" for minutes after OpenTofu finished | The tagging index lags behind deletions. The check confirms each listed resource with its own service and reports it as "indexed but gone"; wait for "Destroyed". |

## 7b. Cleanup of everything a sandbox test created

- Deployments: destroy from the UI (tag `cloudpilot:deployment-id`).
- Onboarding: `scripts/aws.sh cloudformation delete-stack --stack-name <stack>`; the state bucket is
  retained by design (delete its objects and the bucket manually if wanted).
- Test image: `scripts/aws.sh ecr delete-repository --repository-name cloudpilot-examples/reference-app --force`.

## 8. The operations console

For staff; design and reasons in [ADR-057](project_context/12-decisions-adr.md).

1. Create an OAuth app for the GitHub organization with `<console>/api/auth/callback` as its callback address. Require two-factor authentication in the organization.
2. Set `OPS_URL`, `OPS_GITHUB_ORG`, `OPS_GITHUB_CLIENT_ID` and `OPS_GITHUB_CLIENT_SECRET` for `ops-api`, and `OPS_API_INTERNAL_URL` for `ops`.
3. In production give it a database role of its own. Create the role once, then run this after every migration, as the owner of the tables:

   ```sh
   python -m app.ops.grants cloudpilot_ops | psql "$DATABASE_URL"
   ```

   and set `OPS_DATABASE_URL` (Compose) or `DATABASE_URL` of `ops-api` to that role.
4. Add the first two superadmins: `python -m app.ops.staff add <github login> SUPERADMIN`. Two, because the console asks for a second person when somebody becomes one.
5. Locally: `docker compose --profile ops up`, then http://localhost:3200.

Do not publish `ops-api`. Put the console behind the VPN or an identity-aware proxy as well.

## 9. The platform on AWS

CloudPilot itself, design and prices in [ADR-060](project_context/12-decisions-adr.md) and [25](project_context/25-scaling-platform-and-apps.md). Use an AWS account that holds nothing else.

**Once**

1. As an administrator of the account:

   ```sh
   cd infrastructure/platform/bootstrap
   tofu init -backend=false && tofu apply -var region=eu-central-1
   tofu init -migrate-state -backend-config=bucket=<PLATFORM_STATE_BUCKET> \
     -backend-config=region=eu-central-1 -backend-config=key=platform/bootstrap.tfstate
   ```

2. In GitHub: make the environments `platform-plan` (branch `dev` only), `platform-production` (required reviewers) and `programs` (required reviewers, tags `programs-v*` only). Copy the output `github_variables` into repository variables, and add `PLATFORM_ENABLED=true` and `PLATFORM_SITE_URL=https://<domain>`.
3. Request certificates for both domains in `us-east-1`, then put the choices as JSON into the secret `PLATFORM_VARIABLES` of the environment `platform-plan`:

   ```json
   {
     "domain": {"name": "app.example.com", "certificate_arn": "arn:aws:acm:us-east-1:…"},
     "ops_domain": {"name": "ops.example.com", "certificate_arn": "arn:aws:acm:us-east-1:…"},
     "staff_addresses": ["203.0.113.7/32"],
     "staff_github_org": "cloudpilot-staff",
     "alarm_email": "alarms@example.com",
     "monthly_budget_usd": 450,
     "settings": {"GITHUB_APP_SLUG": "…", "AGENT_DOWNLOAD_URL": "…", "AGENT_VERSION": "0.1.0", "PROGRAMS_PUBLIC_KEY": "…", "ONBOARDING_TEMPLATE_URL": "…"}
   }
   ```

4. Fill the secret `cloudpilot/platform-production/app` in Secrets Manager with one JSON object. A task that misses a name does not start: `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET`, `ANTHROPIC_API_KEY`, `OPS_GITHUB_CLIENT_ID`, `OPS_GITHUB_CLIENT_SECRET`.
   To send messages about alerts and approvals, add `CHANNEL_KEY` (`openssl rand -base64 32`), `SMTP_PASSWORD` and `SLACK_CLIENT_SECRET` to the secret, name them in `optional_secrets` (`{"api": ["CHANNEL_KEY", "SLACK_CLIENT_SECRET"], "worker": ["CHANNEL_KEY", "SMTP_PASSWORD"]}`), and put `SMTP_HOST`, `SMTP_USERNAME`, `MAIL_FROM` and `SLACK_CLIENT_ID` into `settings`. Without `CHANNEL_KEY` neither Slack nor webhooks are offered; if it is lost, those channels have to be connected again.
   For GitLab, make an application at GitLab (confidential, scopes `read_user`, `read_api` and `api`, redirect addresses `https://<domain>/api/auth/gitlab/callback` and `https://<domain>/api/gitlab/callback`). `GITLAB_CLIENT_ID`, and `GITLAB_URL` for one that is not gitlab.com, go into `settings`; `GITLAB_CLIENT_SECRET` into the secret, named in `optional_secrets` for `api` and `worker`, next to `CHANNEL_KEY`. If `CHANNEL_KEY` is lost, members connect GitLab again. The first time, try it with a project of our own before a customer does ([ADR-083](project_context/12-decisions-adr.md)).
   Billing stays off until `BILLING_ENABLED` is `true` in `settings`. Before that, put `BILLING_SELLER` (name, address, tax number), `BILLING_TAX_PERCENT` and, for bank transfers, `BILLING_BANK_DETAILS` there. For the payment page: `PAYMOB_PUBLIC_KEY`, `PAYMOB_INTEGRATIONS` (ids of the ways to pay) and `PAYMOB_CURRENCY` in `settings`; `PAYMOB_SECRET_KEY` and `PAYMOB_HMAC_SECRET` in the secret, named in `optional_secrets` for `api` and `worker` (the worker sends refunds). Prices in that currency have to be published in the console, under **Prices**: an invoice is only paid online in the currency of the page.
5. The GitHub OAuth app's callback is `https://<domain>/api/auth/github/callback`, the GitHub App's webhook `https://<domain>/api/webhooks/github`. The App needs: Contents, Checks, Commit statuses and Pull requests to read, Deployments to write; events Push and Pull request.
6. Run the workflow **Platform**, read `plan.txt` in the bucket, approve. Point the DNS records to the output `dns`. Confirm the subscription that AWS sends to the alarm address.
7. Add the first two superadmins: run the task `cloudpilot-production-release` once with the command `python -m app.ops.staff add <github login> SUPERADMIN`.

**The activity logs** are sealed once a day: the runner writes the last entry of every log into the bucket `PLATFORM_SEALS_BUCKET`, where nobody can change or delete it for 400 days (`seal_days`; choose `-var seal_mode=GOVERNANCE` for a stage that is thrown away). To see whether somebody cut the end off a log: `aws s3 sync s3://<bucket>/seals ./seals`, then `python -m app.core.seals check ./seals` with the database in reach.

**The programs for customers' machines.** Push a tag `programs-v0.1.0` and approve the workflow. It signs the list of the release with the key `PROGRAMS_KEY`. Then put the folder of that release into `AGENT_DOWNLOAD_URL`, its version into `AGENT_VERSION` and `PROGRAMS_PUBLIC_KEY` into `settings`, and release the platform. Write the public key into `go/README.md` as well, so that somebody can compare it with the installer.

**Change the key that servers obey**, at once if somebody controlled the runner:

1. In `bootstrap`: `tofu apply -var 'server_keys=["2","1"]'`, copy `PLATFORM_SERVER_KEYS` into the repository variable, run the workflow **Platform**. New servers get key 2. Orders are signed with both, and connected servers move within a minute.
2. In the console, under **Servers**, wait until none says "Obeys the old key". Ask the owners of servers that are off.
3. Take the second ARN out of the repository variable and run the workflow. Only then `tofu apply -var 'server_keys=["2"]'`: key 1 is deleted after 30 days. A server that comes back later still finds its way, because the note that key 1 trusts key 2 stays in the database.

**Each release**: run the workflow **Platform** on `dev` and approve. To go back, run it on the older commit; a migration works with the version before it.

**When an alarm comes**

| Alarm | Look at |
|---|---|
| `…-silent`, `…-unhealthy` | The service's events and its log group `/cloudpilot/production/<service>`. A task that cannot start usually misses a name in the secret |
| `…-wait`, `…-stuck` | The console's page *Work*; whether workers and runners are at their maximum |
| `our-fault` | The console's page *Work*, filter *Failed*: the code and the step |
| `api-errors`, `api-slow` | The log group of the API: `{ $.context.status_code >= 500 }`; the database's processor and connections |
| `ai-fails` | The console's page *AI*; switch AI off there when the provider is down: analysis goes on by rules |

**Restore the database.** A dump that goes into another PostgreSQL needs `CREATE ROLE cloudpilot_person NOLOGIN` there first. RDS keeps every second of the last 14 days. Restore to a new instance at a time before the damage (`aws rds restore-db-instance-to-point-in-time`), look at it, then rename: the old one away, the new one to `cloudpilot-production-db`. Its password is the old one, so no task changes. Practise this once before the first customer pays.
