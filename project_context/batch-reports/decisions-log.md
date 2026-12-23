# Decisions log

One row per decision across all batches (see README.md in this folder).

| ID | Batch | Decision | Alternatives rejected | Verdict | ADR | Status |
|---|---|---|---|---|---|---|
| D1.1 | 1 | The environment owns infrastructure and state | A stack per deployment; one shared stack; an account per environment | Neutral | ADR-036 | Accepted |
| D1.2 | 1 | Images are built by CodeBuild in the customer's account | Our build machines; GitHub Actions; a builder in ECS | Differentiator | ADR-040 | Accepted |
| D1.3 | 1 | Dockerfiles by rules, measured on real repositories | Railpack, Buildpacks; written by a model | Differentiator | ADR-045 | Accepted |
| D1.4 | 1 | CloudFront with an internal Network Load Balancer | Public ALB; API Gateway; App Runner | Differentiator | ADR-039 | Accepted |
| D1.5 | 1 | Secret values only in the customer's Secrets Manager | Encrypted in our database; SSM; two-way sync | Differentiator | ADR-038 | Accepted |
| D1.6 | 1 | Release command, then a rolling update with automatic return | Blue/green; OpenTofu waits for the service | Neutral | ADR-041 | Accepted |
| D1.7 | 1 | A person approves the exact plan with its monthly cost (kept) | Deploy on push without a plan | Differentiator | ADR-029 | Accepted, rules per environment planned |
| D1.8 | 1 | Worker without AWS identity, runner without internet | One process with both | Neutral | ADR-040 | Accepted |
| D1.9 | 1 | Base images from ECR Public, builds sign in | Docker Hub; our own mirror | Neutral | ADR-040 | Accepted |
| D1.10 | 1 | Claude first among model providers | Groq first; one provider | Neutral | ADR-035 | Accepted |
| D1.11 | 1 | API types and reference pages are generated | Hand-written; a generated client | Neutral | ADR-043 | Accepted |
| D1.12 | 1 | Tool registry with risk tiers before agents | Functions per prompt; an MCP server first | Neutral | ADR-042 | Accepted |
| D1.13 | 1 | No TanStack Query or Monaco yet | Both, as planned | Revisit in batch 2 | No | Accepted |
| D1.14 | 1 | A process admits as many requests as it has connections | A larger pool; an async database driver | Neutral | No | Accepted |
| D1.15 | 1 | Sizes are starting values; what costs money is changed by a person | Fixed plans; raw OpenTofu variables | Differentiator | ADR-037 | Accepted |
| D1.16 | 1 | The exported OpenTofu is the one that deploys | A simplified generator | Differentiator | ADR-044 | Accepted |
