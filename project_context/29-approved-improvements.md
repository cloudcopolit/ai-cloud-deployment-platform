# Approved improvements (owner approval, Dec 22, 2026, 17:34)

Sixteen ideas reviewed for fit with CloudPilot; the owner approved all of them. Each has a tier (now = add to the current batches; later = planned after; optional/business = not core engineering).

| # | Improvement | Tier | Why it fits CloudPilot | Main risk / condition | Lands in |
|---|---|---|---|---|---|
| 1 | Agency workspace: many client accounts per team, per-client connections, white-label reports, generated **handover pack** (architecture, cost, runbook, ownership) | now | owner targets agencies first; BYOC (client's own account) is exactly the agency model; handover reuses analysis/plan/cost/audit data | multi-client roles and connections (extends `19`) | batch 2 (workspace), handover from batch 1 data |
| 3 | Cost guard: budget per environment, scheduled stop of dev/preview at night and weekends, "saved this month" report | now | cost is a differentiator; presets, Aurora auto-pause and scheduled ECS scaling exist | could be critical for a client: **off by default for every environment**, the client turns it on per environment from UI/API (suggested, not forced, for previews) | batch 2–3 |
| 6 | Benchmark corpus grows 8 → 30 → 100+ real repos, nightly, success rate tracked; publish when strong | now | the Docker generator and everything after it depend on it | publishing a weak number early | from batch 1 |
| 9 | Deploy safety: versioned/locked OpenTofu state with backups, drift detection, idempotent retries, rollback rehearsal | now | trust is the core of the product | effort only | batch 1–2 |
| 12 | Plain-language plan and diff: every resource with why, cost, risk; plan-to-plan diff in words | now | "explanation before action" is a founding differentiator | none | batch 1 WS8 → batch 2 |
| 8 | Product analytics (activation funnel: signup → connect → first healthy deploy) and error tracking | now | needed to run a beta | no source code or personal data in events | batch 2 (before beta) |
| 11 | Feedback capture on AI proposals (accepted / edited / rejected) as evaluation data | now | improves prompts and scoring; future Jocks data only with consent | consent and tenant isolation | batch 1–2 (with metering) |
| 2 | Importers: Heroku/Render/Railway config → blocks first; then read-only AWS discovery; full import into OpenTofu state last | later | most customers already run something | AWS import is heavy and risky | batch 3+ (staged) |
| 5 | Public no-signup demo: paste a public repo URL → analysis, plan and cost | later | strongest growth and SEO tool; analysis never executes code | abuse and LLM cost: rate limits, public repos only, cache, cost cap | before v1.0 launch |
| 7 | Dogfooding: CloudPilot deploys CloudPilot | later | real multi-service stress test | needs multi-service + workers support | end of batch 2 |
| 13 | Approvals from Slack (later WhatsApp): message shows plan hash + link that opens the app with MFA; no in-chat approve button | later | agencies and managers approve on the move | approving inside chat is unsafe | batch 3+ |
| 15 | Trust pack: audit export, security page, DPA, data-location statement | later | banks and enterprises ask first | legal texts need a lawyer | batch 2–3 |
| 14 | Pricing per project/environment (not per seat), on top of the customer's own AWS bill | business | we do not pay the customer's compute | owner decision; see pricing doc | pricing doc |
| 4 | One-click templates (Odoo, n8n, Strapi, WordPress) on the customer's AWS/VPS | optional | SEO and non-developer customers; cheap once blocks exist | distraction from "your repo" | after v1.0 |
| 10 | LocalStack for fast IaC tests in CI | optional | could cut test cost/time | not full AWS fidelity; we already have `tofu test` mocks + real AWS at the gate | trial only |
| 16 | Partnerships: AWS Activate credits for customers, local VPS providers, universities | business | sales channel | owner work, not engineering | business notes |
