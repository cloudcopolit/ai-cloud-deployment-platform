# Pricing model (owner direction, Dec 22, 2026; replaces the per-workspace plans)

CloudPilot never resells hosting. The customer pays AWS (or their VPS provider) directly for everything that runs in their account. CloudPilot charges **on top**, for its own work, in three parts. All numbers are proposals to tune after the first 20–30 customers.

## 1. The three parts

| Part | What it pays for | Proposal |
|---|---|---|
| **Platform fee per project** | analysis, planning, AI runs, deploy runs, support | Free: 1 project, 1 non-prod environment, 5 AI runs/month, no production · **Pro: $29 per project per month**, includes production + 1 more environment and 20 AI runs · extra environment **$10/month** · preview environments included while they have a TTL |
| **Management fee: % of managed AWS spend** | grows with the customer's workload, traffic and load (bigger, busier apps cost more to operate safely) | tiered on the monthly AWS cost of resources CloudPilot manages (tag `managed-by=cloudpilot`): **10% of the first $1,000, 7% from $1,000 to $10,000, 5% above**, with a per-environment cap set per plan; shown before every plan and on the monthly statement |
| **Usage over allowance** | heavy AI use | extra AI runs and chatbot usage, opt-in with a customer-set cap |

Hosts (VPS/on-prem) have no AWS bill to take a share of: **$15 per server per month** (includes the agent, deploys, backups orchestration, monitoring); air-gapped/on-prem enterprise by contract. **Agency plan:** volume price per client project (e.g. $19 from 10 projects), per-client statements. **Enterprise:** custom (SSO, custom policies, self-hosted control plane). **Egypt:** EGP prices set when the company and Paymob are ready (purchasing-power adjusted).

Members are unlimited on every plan (approvers and reviewers are never priced out).

## 2. Worked example (Frankfurt on-demand prices from the AWS Price List API, Dec 22, 2026; ARM Fargate, no NAT gateway)

| Item | prod | staging | dev |
|---|---|---|---|
| API on Fargate | 2 × (0.5 vCPU, 1 GB) ≈ $33 | 1 small task ≈ $8 | ≈ $8 always on (≈ $2.5 if the customer enables night/weekend stop) |
| Worker | ≈ $8 | ≈ $8 | ≈ $8 (≈ $2.5 with stop) |
| ALB | ≈ $26 | ≈ $22 | shares staging ALB |
| Postgres | db.t4g.medium Multi-AZ + 50 GB gp3 ≈ $122 | db.t4g.micro + 20 GB ≈ $17 | ≈ $17 (≈ $7 with stop) |
| Redis | cache.t4g.micro ≈ $13 | — | — |
| Public IPv4, logs, secrets, ECR | ≈ $22 | ≈ $16 | ≈ $8 (≈ $2.5 with stop) |
| **Total / month** | **≈ $225** | **≈ $70** | **≈ $41 (≈ $15 with stop)** |

AWS bill ≈ $335/month (≈ $310 if the customer turns on dev stop), paid to AWS.
CloudPilot: $29 (project) + $10 (third environment) + 10% × ≈ $335 ≈ $34 → **≈ $73/month**.
Market anchors (Dec 2026): Flightcontrol paid plans from $97/month; Qovery Starter $299/month billed yearly; AWS managed service providers typically 10–25% of the AWS bill (lower at high volume). **Later the same month:** Flightcontrol has been succeeded by Ravion ($5 or $30 a month for each module of an environment, no fee for the platform, preview environments at a quarter); Porter takes $13 for each vCPU and $6 for each GB. Neither takes a share of the AWS bill. Sources in the [report of batch 3](batch-reports/batch-3.md).

Unit cost: measured LLM cost ≈ $0.02 per analysis on the benchmark (the old $0.50 per run assumption is conservative); builds run in the customer's account; target gross margin > 80% (verify with real runs).

## 3. Risks of the percentage and how we handle them

- **Conflict of interest** (we earn more when their bill grows, while we promise savings): decreasing tiers, per-environment cap, savings report next to the fee, and the fee never counts resources CloudPilot recommended removing.
- **Effort does not grow linearly with instance size** (AWS Well-Architected notes this for %-of-spend services): tiers and caps keep big instances from being overcharged.
- **Measurement:** read-only role needs Cost Explorer read (`ce:GetCostAndUsage`), resources carry the `managed-by=cloudpilot` tag, and the customer activates it as a cost allocation tag (guided in onboarding). If cost data is unavailable, the fee falls back to the plan estimate and is labelled so.

## 4. Product rules (kept from the earlier doc)

1. Limits never break running apps: they block new runs or environments only; image redeploys, backups and rollbacks keep working.
2. Cost is shown before any upgrade or plan: CloudPilot fee and the separate AWS estimate.
3. Failed payment: 14-day grace, then read-only workspace; apps keep running in the customer's account; their Terraform/Compose is theirs.
4. Downgrade below usage: the customer chooses what stays managed; the rest is detached, not deleted.
5. Free cannot deploy production; offers "deploy as dev instead".

## 5. Payment channels

Egypt: Paymob (EGP cards and wallets) once the company is registered. International later: Paddle (merchant of record) or a second entity; AWS Marketplace SaaS listing (3% fee on public offers). Enterprise: invoice/bank transfer, annual.

## 6. Metrics from day one

Managed AWS spend per project, effective fee %, cost per AI run (measured), gross margin per plan, Free → Pro conversion, time to first healthy deploy, logo churn, net revenue retention.

## 7. As it is built (batch 3)

`app/modules/billing/catalog.py` holds the first prices; later ones are made in the console by two people. Two numbers were missing here and are proposals: the share of AWS is at most **$300 for one environment** and month, and one analysis beyond the plan costs **$0.50**. Rules that this page left open, decided in [ADR-071](12-decisions-adr.md): a project costs something from the day something of it runs; a month is paid afterwards, by the day; an agency pays for at least ten projects; Free has no fee for a server; the assistant has a limit of its own and is not counted.
