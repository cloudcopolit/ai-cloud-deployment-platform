# CloudPilot Error Analysis & Complementarity Audit

## 1. `C8` Ambiguous-Case Rescue & Live API Behavior (`n = 180`, `R = 3`)

Source: `ai/eval/benchmark_240/results_360_live_multimodel_r3.json` (`18` `C8` test cases per trial).

### Per-Trial Breakdown

| Model | Trial | Task Acc | `C8` Rescue Acc (`Rescued / 18`) | `C9` Abstention Acc | Live LLM Calls | `C8` `LLM_UNAVAILABLE` Errors | p95 Latency (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `qwen/qwen3.8-27b` | 1 | 0.9667 | 0.6667 (`12/18`) | 1.0000 | 20 | 6 | 998.10 |
| `qwen/qwen3.8-27b` | 2 | 0.9111 | 0.1111 (`2/18`) | 1.0000 | 6 | 16 | 1139.00 |
| `qwen/qwen3.8-27b` | 3 | 0.9000 | 0.0556 (`1/18`) | 0.9444 | 5 | 17 | 616.95 |
| `openai/gpt-oss-120b` | 1 | 0.9611 | 0.7222 (`13/18`) | 0.8889 | 36 | 0 | 1700.30 |
| `openai/gpt-oss-120b` | 2 | 0.9389 | 0.5000 (`9/18`) | 0.8889 | 21 | 4 | 1145.95 |
| `openai/gpt-oss-120b` | 3 | 0.9333 | 0.3333 (`6/18`) | 1.0000 | 11 | 12 | 927.45 |

### Key Findings from `C8` Failure Inspection
1. **Rate-Limit-Induced Safe Abstention (Primary Variance Driver):** Under Groq free-tier RPM/TPM limits across sequential `n = 180` trials, `ambiguity_resolver:LLM_UNAVAILABLE` occurred on `6`, `16`, and `17` of the `18` `C8` cases for `qwen/qwen3.8-27b` (and `0`, `4`, `12` for `openai/gpt-oss-120b`). Whenever the LLM is unavailable, `B5` defaults to safe abstention (`abstained=True`, `predicted_port=None`) with **`0.0000` unsupported findings**.
2. **True Non-Rate-Limited Rescue Behavior (`GPT-OSS-120B` Trial 1, `0` errors):** When all `36` selective LLM calls completed without rate-limit errors, `B5` rescued **`13/18` (`0.7222`)** `C8` cases (`task_accuracy = 0.9611`). All `5` remaining `C8` misses (`C8-013`, `C8-015`, `C8-017`, etc.) were ambiguous `http` port `8081` cases where the model conservatively abstained (`predicted_service_type="other"`, `predicted_port=None`) rather than guessing.
3. **Framing Implication:** These results support framing `B5` as **safe selective augmentation** rather than unconditional LLM rescue—deterministic `CIR` guarantees `0.9796` micro-F1 and `GroundingGate` enforces `0.0000` unsupported findings even under provider throttling.

---

## 2. Adversarial `GroundingGate` Stress-Test (`B5` vs. `A3`)

Source: `ai/eval/research_audit/grounding_gate_adversarial.json` (`12` adversarial proposals across `4` hallucination modes + `4` valid grounded proposals).

| Proposal Category | Total | `B5` (`GroundingGate=On`) | `A3` (`GroundingGate=Off`) |
| :--- | :---: | :---: | :---: |
| `unsupported_service_claim` | 3 | 3 blocked / 0 leaked | 0 blocked / 3 leaked |
| `fabricated_port_or_line` | 3 | 3 blocked / 0 leaked | 0 blocked / 3 leaked |
| `cir_inconsistent_claim` | 3 | 1 blocked, 2 flagged `CONFLICTING` / 0 leaked | 0 blocked / 3 leaked |
| `hallucinated_aws_resource` | 3 | 3 blocked / 0 leaked | 0 blocked / 3 leaked |
| `valid_grounded_proposal` (control) | 4 | 4 accepted (0 false rejections) | 4 accepted |

- **`B5` Mitigation Rate:** `12/12` (`100.0%`), **`0.0%` unsupported leak rate**, **`100.0%` valid proposal acceptance**.
- **`A3` Mitigation Rate:** `0/12` (`0.0%`), **`100.0%` unsupported leak rate**.

---

## 3. Real-World `benchmark_real_v4` (`n = 20`) & `Trivy v0.77.0` Stratum Breakdown

Source: `ai/eval/benchmark_real_v4/trivy_vs_cloudpilot_v4.json`.

| Repository Stratum | Repos | `Trivy` Findings (Single-Layer) | `CloudPilot B5` Rules | `CloudPilot` Rule IDs Triggered |
| :--- | :---: | :---: | :---: | :--- |
| `compose_fullstack` | 6 | 17 | 4 | `CP-XLAYER-006`, `CP-XLAYER-007` |
| `worker_compose` | 3 | 15 | 5 | `CP-XLAYER-006`, `CP-XLAYER-007` |
| `terraform_aws` | 5 | 179 | 7 | `CP-AWS-ARCH-001`, `CP-AWS-ARCH-002`, `CP-AWS-SEC-008`, `CP-XLAYER-007` |
| `kubernetes` | 3 | 3,379 | 4 | `CP-AWS-REL-006`, `CP-XLAYER-006`, `CP-XLAYER-007` |
| `cloudformation_aws` | 1 | 22 | 0 | — |
| `cdk_aws` | 1 | 7 | 1 | `CP-XLAYER-007` |
| `ecs_app` | 1 | 13 | 1 | `CP-XLAYER-007` |
| **Total** | **20** | **3,632** | **22** (`16` cross-layer + `6` AWS) | **Orthogonal / Complementary Coverage** |

- `3,379` (`93.0%`) of `Trivy`'s `3,632` findings originate from `3` `kubernetes` repositories (single-file container/manifest policy checks such as `KSV-*` and `DS-*`), with **`0`** cross-layer application-to-container-to-IaC port or service-type detections.
- `CloudPilot B5` targets structured architecture recovery (`1.0000` joint task accuracy across all `20` repos) and cross-layer/AWS architectural consistency (`22` rules across `14` repos), making the two tools complementary rather than competing baselines.
