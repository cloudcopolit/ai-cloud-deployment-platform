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

## Table 3: Real-World Held-Out OSS Repositories (`benchmark_real_v4`, `n = 20`, Live Groq `qwen/qwen3.8-27b`)

Source: `ai/eval/benchmark_real_v4/results_real_v4_live.json` & `ai/eval/benchmark_real_v4/labels_real_v4.json` (`20` newly cloned, commit-pinned GitHub repositories across Compose, Celery workers, Terraform AWS, Kubernetes, CloudFormation, and CDK).

| Arm | Service Acc | Port Acc | Abstention Acc | Joint Task Acc | Rules Triggered (Repos) | Unverified Blocked | LLM Calls (Rate) | Input / Output Tokens | Median (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_deterministic_only` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 22 (14) | 0 | 0 (0.00) | 0 / 0 | 76.0 |
| `B2_single_llm` | 0.2000 | 0.4500 | 0.2000 | 0.0000 | 0 (0) | 0 | 23 (1.15) | 28,404 / 11,850 | 143.5 |
| `B4_fixed_multi_agent` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 22 (14) | 0 | 109 (5.45) | 120,979 / 8,127 | 99.0 |
| **`B5_proposed_conditional_graph`** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **22 (14)** | **0** | **23 (1.15)** | **28,404 / 11,850** | **133.5** |

- On real-world multi-file repositories, `B5` matches `B4`'s `1.0000` joint task accuracy while cutting LLM calls by **78.9%** (`23` vs. `109`) and input tokens by **76.5%** (`28,404` vs. `120,979`).

---

## Threats to Validity

1. **Construct Validity:** `CloudPilot-Bench-360` measures rule-ID precision/recall, port/service-type accuracy, and abstention correctness on controlled defect templates; `benchmark_real_v4` scores service type, port, and abstention against manually verified repository evidence, while full rule-level precision/recall on arbitrary real-world repos requires exhaustive manual audit of every IaC block.
2. **Internal Validity:** All `CloudPilot` arms share the same deterministic `CIR`, graph builders, and `GroundingGate` implementation, eliminating implementation bias across `B1`, `B3`, `B4`, `B5`, and `A3`. Live stochastic runs used `qwen/qwen3.8-27b` (`temperature=0` / structured output) in `R = 1` trial per setting; multi-seed / multi-provider variance remains a future extension.
3. **External Validity:** Combining `15` frozen V1 OSS repositories with `20` held-out V4 OSS repositories (`35` real repos total) plus `360` controlled cases across `70` disjoint families mitigates overfitting, though Terraform dynamic `for_each`/`count` expressions and remote registry modules are flagged as `unresolved_indirections` rather than evaluated statically.
4. **Conclusion Validity:** Statistical significance on `CloudPilot-Bench-360` is established via family-clustered bootstrap `95%` confidence intervals and paired permutation tests (`p = 0.001`–`0.006`).
