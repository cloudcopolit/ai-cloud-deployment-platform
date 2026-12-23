# One-click connections: no access keys, no copy-paste (design v0.1, Dec 22, 2026)

Owner request (Dec 22, 15:59): everything automated. The customer never goes into AWS to create things by hand or pastes keys; CloudPilot asks "allow access?", the customer approves, and the connection is made, for every integration.

## 1. AWS: what is possible (researched Dec 22, 2026)

| Method | Customer effort | Fit for CloudPilot |
|---|---|---|
| **CloudFormation quick-create link + callback** | Click "Connect AWS" → AWS console opens with template, stack name and parameters filled → tick the IAM acknowledgement → Create. A custom resource sends the role ARN back to CloudPilot automatically | **Default now.** Standard SaaS pattern AWS documents for partners; no paste, no keys |
| `cloudpilot connect aws` (CLI, uses `aws login`) | One command on the customer's machine; the browser sign-in gives the local CLI temporary credentials; our CLI creates the same stack with them; credentials never leave the machine | Second path for developers; zero console |
| AWS IAM CODA (Cross Organization Delegation and Access) | Customer accepts a delegation in the IAM console (reviews policies, Accept); time-bound, up to 3 years, 1-hour sessions, revocable | **Later (enterprise/MSP).** Needs AWS Partner enrollment, opt-in via AWS Support, certain support plans |
| AWS Sign-In OAuth (2026) | Browser consent like OAuth | Not a foundation: limited to "supported AWS services" (AWS MCP Server and a few), only approved clients with allowlisted redirect URIs, and the token carries the user's own (often admin) permissions. Possible later for read-only assistance through the AWS MCP Server |
| Access keys pasted into CloudPilot | Paste | **Never** |

### 1.1 Default AWS flow (zero paste)

```
CloudPilot UI: "Connect AWS account" → choose region(s) → (shows exactly what the role can and cannot do)
  → backend creates a pending connection: external_id (random), callback token (one-time, 1 h)
  → opens quick-create URL: templateURL=<versioned template in our S3>, stackName=CloudPilot-Access,
     param_ExternalId, param_CloudPilotAccountId, param_CallbackUrl, param_CallbackToken
  → customer signs in to AWS (any method, MFA as usual) → ticks "I acknowledge IAM resources" → Create stack
  → stack: deploy role (trust = CloudPilot account + ExternalId, permissions boundary), read-only role, custom resource
  → custom resource POSTs {account_id, region, role_arns, template_version, callback_token} to CloudPilot
  → CloudPilot verifies the token, assumes the role (sts:AssumeRole + ExternalId), runs a self-test
  → UI turns green: "Connected: account 1234…, eu-central-1"; no page refresh needed (SSE)
```

- Two roles: `CloudPilotReadOnly` (investigate, cost, drift) and `CloudPilotDeploy` (generated from the block catalog's `iac_actions`, boundary-limited). Least privilege grows only through a template update the customer approves (same one-click "Update stack" link with the new version).
- Upgrade and removal are one click too: update link for a new template version; "Disconnect" shows the delete-stack link and revokes on our side immediately.
- Organizations: the same template via StackSets for many accounts (later), CODA for MSP-style access (later).

## 2. Same idea for every integration

| Integration | One-click method | Notes |
|---|---|---|
| GitHub | GitHub App install (exists) | repo selection on GitHub's page |
| GitLab | OAuth of the member ([ADR-083](12-decisions-adr.md)); one address of GitLab for each installation | reads by default; webhooks and deployments when the member allows more |
| Bitbucket | OAuth consumer | later |
| AWS | CloudFormation quick-create + callback; CLI; CODA later | see §1 |
| Own server (VPS / on-prem) | One install command with a one-time token (copy button), or cloud-init when CloudPilot creates the VPS through a provider that offers OAuth/API | a server cannot be reached without running something once; keep it to one command, no keys typed |
| Domains / DNS | Route 53 in the customer's account: automatic through the role; external DNS: provider OAuth where offered (e.g. Cloudflare) or a guided record with live verification | certificate issuance automatic after DNS verifies |
| Notifications | Slack OAuth app (pick channel), Microsoft Teams, email; WhatsApp later | alerts, approvals from chat later |
| Payments | Paymob hosted checkout (redirect) | CloudPilot never handles card data |
| LLM | Included (CloudPilot's own keys); BYO key optional for enterprise | no customer action |
| Registries | ECR through the role; GHCR through the GitHub App | |
| Observability | CloudWatch through the read-only role; Sentry/Datadog OAuth later | |

## 3. Connections framework

- **Connector manifest** per integration: auth type (`oauth`, `app_install`, `cfn_role`, `agent`), scopes/permissions shown to the user in plain words, callback handler, health check, refresh, revoke, webhooks.
- **Connections page** per team: status chips (connected / needs attention / expired / revoked), last check, scopes, who connected, Disconnect.
- **Token storage:** encrypted with envelope encryption (KMS data keys), never logged, refreshed automatically, revoked on disconnect; AWS uses no stored credentials at all (STS per job).
- **Consent screen in CloudPilot before redirecting:** "CloudPilot will be able to: create and update ECS, RDS, … in region X. It will never: read your data, create IAM users without the boundary, …" (generated from the manifest).
- **Audit:** connect, refresh, use (per job), disconnect.

## 4. Phases

C1 (batch 1, with WS3 onboarding template v2): quick-create link + callback custom resource + self-test + Connections page for GitHub and AWS. C2: CLI `cloudpilot connect aws` (aws login), template update links, Slack. C3: GitLab (built in batch 4), DNS providers, StackSets. C4: CODA (after AWS Partner enrollment), AWS Sign-In OAuth for read-only assistance if useful.
