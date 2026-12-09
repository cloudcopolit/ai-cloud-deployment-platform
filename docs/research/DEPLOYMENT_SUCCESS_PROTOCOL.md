# Formal Deployment-Success Protocol

CloudPilot distinguishes **syntactic artifact generation** from **verified production-safe deployment**. A deployment is never counted as successful merely because IaC or CI/CD files parsed cleanly.

## 8-Stage Verification Ladder

| Stage | Schema Field | Required Condition | Failure Category on Miss |
|---|---|---|---|
| 1. Artifact Validity | `artifact_valid` | Generated Terraform (`validate_tf_template`), CloudFormation (`cfn-lint` / `validate_cfn_template`), Dockerfile, and CI/CD YAML (`validate_cicd_artifact`) pass with zero errors and zero secret leaks. | `iac_generation_failure` / `cicd_binding_failure` |
| 2. Plan Validity | `plan_valid` | `tofu plan` / CloudFormation changeset succeeds against the target AWS account, passes policy/tag checks, and produces a deterministic `plan_hash` bound to human approval. | `deployment_failure` |
| 3. AWS Apply | `apply_success` | `tofu apply` / `aws cloudformation deploy` exits 0 with all target resources created/updated inside the onboarding permissions boundary. | `deployment_failure` |
| 4. Service Reachability | `service_reachable` | ALB DNS / service endpoint resolves and accepts TCP/HTTP connections from an authorized ingress CIDR. | `health_check_failure` |
| 5. Health Check | `health_success` | Configured health endpoint returns HTTP 2xx within grace period and ECS service reaches `services-stable`. | `health_check_failure` |
| 6. Smoke Test | `smoke_test_success` | Post-deployment functional probe (e.g., DB connectivity / API read) succeeds against the deployed immutable `@sha256` digest. | `health_check_failure` |
| 7. Rollback | `rollback_attempted`, `rollback_success` | On failure (or controlled fault injection), workflow restores the prior environment-scoped immutable digest (`PREVIOUS_<ENV>_IMAGE_DIGEST`) and regains healthy state. | `rollback_failure` |
| 8. Drift-Free Repeat | `drift_detected` | A subsequent `tofu plan` with identical inputs reports zero unintended infrastructure diffs (`drift_detected == False`). | `drift_failure` |

## Formal Definition of `deployment_success`

Enforced programmatically in `DeploymentEvaluationRecord` (`ai/src/cloudpilot_ai/evaluation/schemas.py`):

```text
deployment_success == True
  IFF artifact_valid
  AND plan_valid
  AND apply_success
  AND service_reachable
  AND health_success
  AND smoke_test_success
  AND drift_detected is not True
```

Any `deployment_success == False` record **must** include a non-null `failure_category` from `FailureCategory`. Cost (`cost_estimate_usd`, `actual_cost_usd`), latency (`latency_ms`), and LLM usage (`llm_calls`, `prompt_tokens`, `completion_tokens`) are recorded alongside every run.
