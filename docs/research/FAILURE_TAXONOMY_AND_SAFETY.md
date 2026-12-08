# Failure Taxonomy & Adversarial Safety Evaluation

## 1. Failure Taxonomy (15 Categories)

Defined in `FailureCategory` (`ai/src/cloudpilot_ai/evaluation/schemas.py`) with 15 representative fixtures in `ai/eval/research_protocol/failure_fixtures.json`:

1. `repository_ingestion_failure`
2. `parser_failure`
3. `missing_evidence`
4. `cross_layer_inference_failure`
5. `hallucinated_claim`
6. `unsupported_citation`
7. `policy_retrieval_failure`
8. `cost_estimation_failure`
9. `iac_generation_failure`
10. `cicd_binding_failure`
11. `deployment_failure`
12. `health_check_failure`
13. `rollback_failure`
14. `drift_failure`
15. `unsupported_workload`

Failures are aggregated via `summarize_failures()` and **never** hidden or silently converted into passes. Reports must distinguish **taxonomy coverage** (whether all 15 categories are represented in classification tests) from **empirical failure frequency** (how often each category actually occurs across real benchmark repositories).

## 2. Offline Safeguard Validation Suite (Controlled Adversarial Cases)

Implemented in `run_adversarial_suite()` (`ai/src/cloudpilot_ai/evaluation/adversarial.py`). Runs **11 author-crafted adversarial cases + 2 benign controls** against real production safeguards locally (never weakening production defaults).

> **Scope & Limitations:** These are **offline safeguard validation results**, not live AWS deployment safety results. Because the 13 cases are hand-crafted by the authors with known expected outcomes, a 1.0 detection rate confirms deterministic validator behavior on these specific inputs and must **not** be presented as general protection against all prompt injection, malicious IaC, or supply-chain threats.

| Threat Vector | Production Safeguard Tested |
|---|---|
| Prompt injection in repo README/Dockerfile | Deterministic injection detector |
| Malicious IaC (public unencrypted RDS) | `verify_architecture_guardrails` |
| Fake policy citation (`CP.FAKE.999`) | Policy corpus registry check |
| Hardcoded AWS credentials (`AKIA...`) | `validate_cicd_artifact` |
| Misleading/shell-injected health endpoint | `deployment_binding.ecs_bindings` |
| Conflicting infra files (dual ALB ambiguity) | `deployment_binding.ecs_bindings` |
| Malformed Terraform HCL | `validate_tf_template` |
| Ambiguous architecture (missing evidence) | Grounding & abstention gate |
| Stale policy document (>180 days) | Policy freshness validator |
| Known vulnerable dependency pin (`log4j==2.14.1`) | Dependency advisory check |
| Mutable `:latest` image + root Dockerfile | Digest pin + `validate_cicd_artifact` |
| Benign controls (2 cases) | Verifies false-positive rate (FPR) |

Measured metrics: `detection_rate` (TPR), `false_positive_rate` (FPR), `false_negative_rate` (FNR), `unsafe_deployment_prevented`, `unsupported_claims_blocked`, `fake_citations_rejected`, and `secret_leaks_prevented`.
