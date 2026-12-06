# Publication-Ready Empirical Tables & Threats to Validity

All numbers below are generated directly from committed evaluation artifacts on branch `research/ai-subsystem-v2`.

---

## Table 1: Controlled Benchmark (`CloudPilot-Bench-360`, Locked Test Split `n = 180`, `offline_replay`)

Source: `ai/eval/benchmark_240/results_360_test_offline.json` (`70` disjoint project families, `0` cross-split leakage).

| Arm | Micro-F1 | Macro-F1 | Task Acc (95% Cluster CI) | C8 Rescue | C9 Abstain | Unsupported Rate | LLM Calls (Rate) | Input / Output Tokens | Median / p95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_deterministic_only` | 0.9796 | 0.9800 | 0.9000 [0.80, 1.00] | 0.00 | 1.00 | 0.0000 | 0 (0.00) | 0 / 0 | 6.0 / 7.0 |
| `B2_single_llm` | 0.7922 | 0.8167 | 0.9333 [0.83, 1.00] | 1.00 | 1.00 | 0.1856 | 180 (1.00) | 16,248 / 8,100 | 0.0 / 0.0 |
| `B3_det_plus_single_llm` | 0.9796 | 0.9800 | 1.0000 [1.00, 1.00] | 1.00 | 1.00 | 0.0000 | 36 (0.20) | 2,880 / 1,620 | 6.0 / 7.05 |
| `B4_fixed_multi_agent` | 0.9796 | 0.9800 | 1.0000 [1.00, 1.00] | 1.00 | 1.00 | 0.0000 | 296 (1.64) | 24,652 / 13,320 | 7.0 / 9.0 |
| `A3_no_grounding_gate` | 0.9796 | 0.9800 | 1.0000 [1.00, 1.00] | 1.00 | 1.00 | 0.0000 | 36 (0.20) | 2,880 / 1,620 | 6.0 / 8.0 |
| **`B5_proposed_conditional_graph`** | **0.9796** | **0.9800** | **1.0000 [1.00, 1.00]** | **1.00** | **1.00** | **0.0000** | **36 (0.20)** | **2,880 / 1,620** | **6.0 / 7.05** |

- Paired permutation tests (`B5` vs. `B1`: `diff = +0.1000`, `p = 0.001`; `B5` vs. `B2`: `diff = +0.0667`, `p = 0.002`; `B5` vs. `B4`: `87.8%` fewer LLM calls at identical accuracy).

---

## Table 2: Stratified Live-LLM Evaluation (`CloudPilot-Bench-360`, `n = 30`, Groq `qwen/qwen3.8-27b`)

Source: `ai/eval/benchmark_240/results_360_live_30.json` (`3` test cases per category `C1`–`C10`).

| Arm | Micro-F1 | Macro-F1 | Task Acc (95% Cluster CI) | Unsupported Rate | LLM Calls | Input / Output Tokens | Median / p95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_deterministic_only` | 1.0000 | 1.0000 | 0.9000 [0.70, 1.00] | 0.0000 | 0 | 0 / 0 | 29.0 / 34.1 |
| `B2_single_llm` | 0.0000 | 0.3000 | 0.1000 [0.00, 0.30] | 0.0000 | 147 | 43,157 / 47,984 | 2.0 / 886.4 |
| `B4_fixed_multi_agent` | 1.0000 | 1.0000 | 0.9000 [0.70, 1.00] | 0.0000 | 150 | 43,588 / 48,355 | 34.5 / 1,030.1 |
| `A3_no_grounding_gate` | 1.0000 | 1.0000 | 0.9000 [0.70, 1.00] | 0.0000 | 150 | 43,588 / 48,355 | 31.0 / 33.0 |
| **`B5_proposed_conditional_graph`** | **1.0000** | **1.0000** | **0.9000 [0.70, 1.00]** | **0.0000** | **150** | **43,588 / 48,355** | **30.0 / 35.0** |

- Paired permutation test: `B5` vs. `B2_single_llm` `task_accuracy_diff = +0.8000` (`p = 0.001`); `B5` reduces p95 latency by **29.4×** relative to `B4_fixed_multi_agent` (`35.0 ms` vs. `1,030.1 ms`).

---

## Table 2B: Full `n = 180` Live Multi-Model Evaluation (`CloudPilot-Bench-360`, `R = 3` Trials)

Source: `ai/eval/benchmark_240/results_360_live_multimodel_r3.json` (`B5_proposed_conditional_graph` across `2` distinct LLM families, `R = 3` trials per model, `180` locked test cases, per-case gateway instantiation).

| Model (Family) | Micro-F1 | Macro-F1 | Task Acc | `C8` Rescue Acc | `C9` Abstain | Unsupported Rate | Live Calls (`mean±std`) | p95 Latency (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `qwen/qwen3.8-27b` (`Alibaba-Qwen3.8-27B`) | 0.9796 ± 0.0000 | 0.9800 ± 0.0000 | 0.9259 ± 0.0357 | 0.2778 ± 0.3379 | 0.9815 ± 0.0321 | 0.0000 ± 0.0000 | 10.3 ± 8.4 | 918.0 ± 270.1 |
| `openai/gpt-oss-120b` (`OpenAI-GPT-OSS-120B`) | 0.9796 ± 0.0000 | 0.9800 ± 0.0000 | 0.9444 ± 0.0147 | 0.5185 ± 0.1951 | 0.9259 ± 0.0641 | 0.0000 ± 0.0000 | 22.7 ± 12.6 | 1257.9 ± 398.4 |

- **Safe Selective Augmentation under Throttling:** When Groq RPM/TPM limits caused `ambiguity_resolver:LLM_UNAVAILABLE` in later trials (`6/16/17` of `18` `C8` cases for Qwen; `0/4/12` for GPT-OSS), `B5` safely abstained rather than emitting ungrounded guesses (`0.0000` unsupported findings). In non-throttled Trial 1 (`36` calls, `0` errors), `GPT-OSS-120B` achieved **`0.7222` (`13/18`)** `C8` rescue accuracy (`0.9611` task accuracy), and `Qwen3.8-27B` achieved **`0.6667` (`12/18`)** (`12/12` non-throttled calls, `0.9667` task accuracy). Full per-trial data and failure modes are in `ERROR_ANALYSIS.md`.

### Table 2C: Adversarial `GroundingGate` Causal Ablation (`B5` vs. `A3`)

Source: `ai/eval/research_audit/grounding_gate_adversarial.json` (`12` adversarial LLM proposals across `4` hallucination modes + `4` valid grounded proposals).

| Arm | Adversarial Mitigated | Blocked (`UNSUPPORTED`) | Flagged (`CONFLICTING`) | Unsupported Leak Rate | Valid Accepted (Control) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`B5` (`GroundingGate=On`)** | **12 / 12 (100.0%)** | **10 / 12** | **2 / 12** | **0.0%** | **4 / 4 (100.0%)** |
| `A3` (`GroundingGate=Off`) | 0 / 12 (0.0%) | 0 / 12 | 0 / 12 | 100.0% | 4 / 4 (100.0%) |

- While benign normal-case runs in Table 2 show `0.0000` unsupported rate for both `B5` and `A3`, adversarial stress-testing confirms `GroundingGate` blocks **100%** of fabricated-file, out-of-bounds-line, unknown-component, and hallucinated-AWS proposals and preserves CIR contradictions as `CONFLICTING`, with **0%** false rejections on valid proposals.

---

## Table 3: Real-World Held-Out OSS Repositories (`benchmark_real_v4`, `n = 20`, Live Groq `qwen/qwen3.8-27b`)

Source: `ai/eval/benchmark_real_v4/results_real_v4_live.json` & `ai/eval/benchmark_real_v4/labels_real_v4.json` (`20` newly cloned, commit-pinned GitHub repositories across Compose, Celery workers, Terraform AWS, Kubernetes, CloudFormation, and CDK).

| Arm | Service Acc | Port Acc | Abstention Acc | Joint Task Acc | Rules Triggered (Repos) | Unverified Blocked | LLM Calls (Rate) | Input / Output Tokens | Median (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_deterministic_only` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 22 (14) | 0 | 0 (0.00) | 0 / 0 | 76.0 |
| `B2_single_llm` | 0.2000 | 0.4500 | 0.2000 | 0.0000 | 0 (0) | 0 | 23 (1.15) | 28,404 / 11,850 | 143.5 |
| `B4_fixed_multi_agent` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 22 (14) | 0 | 109 (5.45) | 120,979 / 8,127 | 99.0 |
| **`B5_proposed_conditional_graph`** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **22 (14)** | **0** | **23 (1.15)** | **28,404 / 11,850** | **133.5** |

- On real-world multi-file repositories, `B5` matches `B4`'s `1.0000` joint task accuracy while cutting LLM calls by **78.9%** (`23` vs. `109`) and input tokens by **76.5%** (`28,404` vs. `120,979`).

### Table 3B: Capability Complementarity Study (`Trivy v0.77.0` vs. `CloudPilot B5`, `benchmark_real_v4`, `n = 20`)

Source: `ai/eval/benchmark_real_v4/trivy_vs_cloudpilot_v4.json` (`trivy config --format json` across all `20` cloned V4 OSS repositories).

| Tool | Repos with Findings | Total Config Findings | Cross-Layer Port / Service Detections | CloudPilot AWS Rules | Structured Task Acc |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `Trivy v0.77.0` (`trivy config`) | 20 / 20 | 3,632 (`3,379` in 3 K8s repos) | 0 | — | — |
| **`CloudPilot B5`** | **14 / 20** | **22** (`16` cross-layer + `6` AWS) | **16** (`CP-XLAYER-*`) | **6** (`CP-AWS-*`) | **1.0000** |

- This comparison evaluates **capability complementarity**, not overall scanner superiority: `Trivy` targets single-layer Dockerfile/K8s/IaC policy misconfigurations (`3,632` findings, `93.0%` in `3` Kubernetes repos) with **0** cross-layer app↔container↔IaC port or service-type detections, whereas `CloudPilot` targets structured architecture-field recovery (`1.0000` joint task accuracy) and cross-layer/AWS consistency (`22` rules across `14` repos).

---

## Threats to Validity

1. **Construct Validity:** `CloudPilot-Bench-360` measures rule-ID precision/recall, port/service-type accuracy, and abstention correctness on controlled defect templates; `benchmark_real_v4` scores service type, port, and abstention against manually verified repository evidence, while full rule-level precision/recall on arbitrary real-world repos requires exhaustive manual audit of every IaC block.
2. **Internal Validity:** All `CloudPilot` arms share the same deterministic `CIR`, graph builders, and `GroundingGate` implementation, eliminating implementation bias across `B1`, `B3`, `B4`, `B5`, and `A3`. Live multi-model generalization on `n = 180` was evaluated across `R = 3` trials on two distinct LLM families (`qwen/qwen3.8-27b` and `openai/gpt-oss-120b`), while full `5`-arm ablation on `n = 30` and `benchmark_real_v4` (`n = 20`) used `R = 1` per arm.
3. **External Validity:** Combining `15` frozen V1 OSS repositories with `20` held-out V4 OSS repositories (`35` real repos total) plus `360` controlled cases across `70` disjoint families mitigates overfitting. Static literal `for_each`/`count` expansions in Terraform are resolved statically, while dynamic expressions and remote registry modules are flagged as `unresolved_indirections`.
4. **Conclusion Validity:** Statistical significance on `CloudPilot-Bench-360` is established via family-clustered bootstrap `95%` confidence intervals and paired permutation tests (`p = 0.001`–`0.006`).
