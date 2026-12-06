# CloudPilot: Deterministic Cross-Layer Repository Analysis with Safe, Selective LLM Assistance

## 1. Abstract
Deploying modern applications to cloud infrastructure requires semantic consistency across application source code, container definitions, and Infrastructure-as-Code (IaC) specifications, yet existing static scanners analyze configuration files in isolation. We present **CloudPilot**, a deterministic cross-layer analyzer with safe, selective LLM assistance. CloudPilot constructs a Cross-Layer Intermediate Representation (`CIR`) unifying application entrypoints, Docker/Compose, Terraform, CloudFormation, Kubernetes, and CDK, and routes ambiguous cases through a conditional multi-agent graph (`B5`) guarded by a deterministic `GroundingGate`. Across `n = 180` locked test cases (`CloudPilot-Bench-360`, `30` test families, `0` overlap with `40` dev/validation families), `B5` achieves `0.9796` micro-F1 (`p = 0.001` vs. deterministic `B1`, `p = 0.002` vs. single-LLM `B2` in offline replay) and maintains `0.9796` micro-F1 and `0.0000` unsupported findings across `R = 3` live trials on `qwen/qwen3.8-27b` (`0.9259 ± 0.0357` task acc) and `openai/gpt-oss-120b` (`0.9444 ± 0.0147` task acc). In a non-throttled live `n = 180` comparison on `Qwen3.8-27B`, `B5` reaches `0.9444` task accuracy (`0.4444` `C8` rescue, `20` LLM calls) vs. `0.9000` for `B1` (`NNI = 22.5`). In a `52`-proposal adversarial `GroundingGate` stress test, `B5` mitigates `40/40` (`100.0%`, `95% CI [0.9124, 1.0]`) unsupported or conflicting proposals (`0.0%` leaked) while accepting `12/12` (`100.0%`) valid proposals, whereas disabling the gate (`A3`) leaks `40/40` (`100.0%`). On `20` commit-pinned OSS repositories, `B5` achieves `1.0000` structured recovery accuracy (`95% CI [0.8389, 1.0]`), `1.0000` precision across `42` triggered findings (`95% CI [0.9162, 1.0]`, `38` sampled non-findings), reduces live calls by `78.9%` (`23` vs. `109`) and estimated cost by `45.8%–56.0%` vs. `B4`, and complements `Trivy v0.77.0` (`3,632` single-layer findings, `0` cross-layer detections vs. `CloudPilot`'s `16` cross-layer + `6` AWS rules).

## 2. Introduction
Modern cloud deployments span heterogeneous artifacts: application servers bind ports and read environment variables, Dockerfiles/Compose files expose and map ports, and Terraform/Kubernetes/CloudFormation manifests provision load balancers, security groups, and databases. Mismatches across these layers cause silent runtime failures that single-file IaC linters cannot see. Conversely, unconstrained LLM pipelines hallucinate file paths, ports, and AWS resources and incur high token costs when run unconditionally. CloudPilot resolves this tension through deterministic `CIR` extraction, conditional `B5` invocation, and strict `GroundingGate` verification.

## 3. Problem Definition and Research Questions
- **RQ1:** Does `CIR` accurately recover cross-layer architecture facts and inconsistencies?
- **RQ2:** Does conditional `B5` preserve accuracy while reducing LLM calls, tokens, latency, and cost?
- **RQ3:** Does `B5` generalize across LLM families and trials, and how does provider throttling affect `C8`?
- **RQ4:** Does `GroundingGate` block unsupported or conflicting LLM claims without rejecting valid grounded claims?
- **RQ5:** Does CloudPilot provide complementary coverage to single-layer scanners such as `Trivy`?

## 4. Background and Motivation
Single-layer scanners (`Trivy`, `Checkov`, `tfsec`) excel at intra-file security policies (e.g., `DS-0026`, `KSV-*`) but lack a unified cross-layer graph linking Flask/FastAPI/Express/Spring code to `EXPOSE` directives and `aws_lb_target_group` ports. Pure LLM approaches (`B2_single_llm`) fail on multi-file repositories (`0.0000` structured joint accuracy on `n = 20` OSS repos; `0.1000` on `n = 30` live pilot).

## 5. CloudPilot Architecture
See `q1_publication_figures/fig_01_architecture.pdf`. Source files enter `Snapshot` (`max_files`, byte budget), feed deterministic `CIR` builders, execute deterministic cross-layer and AWS rules (`B1`), optionally invoke `B5` LLM nodes when `CIR` evidence is incomplete/ambiguous, and pass every proposal through `GroundingGate` before emitting findings and AWS cost estimates.

## 6. CIR Design
`CloudPilotIR` (`src/cloudpilot_ai/models/cir.py`) normalizes `NormalizedService` (framework, listener port, epistemic status, Docker/Compose/K8s bindings), `ApiEndpoint`, `EnvBinding`, `IaCResource` (Terraform, CloudFormation, CDK, K8s, Helm), and `unresolved_indirections`.

## 7. Deterministic Analysis
Deterministic rules check cross-layer port alignment (`CP-XLAYER-*`), missing health checks, exposed secrets, and AWS architecture/HA/security heuristics (`CP-AWS-*`).

## 8. Conditional B5 Graph
See `q1_publication_figures/fig_02_b5_decision_graph.pdf`. `B5` routes cases with sufficient `CIR` evidence directly to deterministic emission (`0` LLM calls), invoking LLM reasoning only on ambiguous/underspecified cases (`C8`/`C9` or unresolved real-repo services).

## 9. GroundingGate
`verify_and_reconcile()` (`src/cloudpilot_ai/verification/verifier.py`) enforces three invariants: (1) every proposal cites at least one snapshot file with valid line bounds and `CIR` `resource_id`; (2) `affected_components` exist in `CIR`; (3) disagreements with deterministic rules are preserved as `CONFLICTING` with dual `ClaimRecord` provenance rather than overwriting static facts. `A3_no_grounding_gate` explicitly sets `enable_grounding_gate=False`.

## 10. AWS Cost and Architecture Reasoning
`recommender.py` computes regional monthly AWS estimates from refreshed AWS Price List JSONs (`us-east-1`, `eu-west-1`, `ap-southeast-1`, `pricing_as_of 2026-09-11`, `27` SKUs each including DynamoDB and Secrets Manager), with explicit fallback labeling (`price_table` vs. fallback).

## 11. Benchmark and Dataset Construction
See `Table 1` (`t01_dataset_composition.md`). `CloudPilot-Bench-360` comprises `360` controlled cases across `70` disjoint `family_id`s (`90` development, `90` validation across `40` families; `180` locked test across `30` families, `18` per category `C1–C10`, `0` overlap). `benchmark_real_v4` comprises `20` commit-pinned OSS repositories across `7` strata.

## 12. Experimental Protocol
All `7` execution modes are strictly separated (`Q1_DATA_PROVENANCE.md`): (1) `n = 180` offline 6-arm replay; (2) `n = 30` corrected live 5-arm pilot (`q1_live_30_corrected.json`); (3) `n = 180` live `B1/A3/B5` (`q1_live_180_b1_a3_b5.json`); (4) `n = 180, R = 3` multi-model `B5` (`Qwen3.8-27B` & `GPT-OSS-120B`); (5) `n = 20` live real repos + block-level audit; (6) `n = 52` adversarial `GroundingGate`; (7) `Trivy v0.77.0` complementarity.

## 13. Statistical Methodology
Uncertainty is quantified via **family-clustered bootstrap `95%` confidence intervals** (`2,000` replicates, resampling `family_id`s with replacement, `seed = 20261206`), **paired family-level permutation tests** (`2,000` replicates), **Wilson score `95%` binomial CIs** for proportions, and **Number Needed to Invoke LLM (`NNI`)**.

## 14. Controlled Benchmark Results
See `Table 2` and `Figure 3`/`Figure 4`. In offline `n = 180` replay, `B5` achieves `0.9796` micro-F1 and `1.0000` task accuracy (`p = 0.001` vs. `B1`, `p = 0.002` vs. `B2`) with `36` calls vs. `B4`'s `296` (`87.8%` reduction).

## 15. Live Full-Ablation Results
See `Table 3`, `Table 5`, and `Figure 5`. In the corrected `n = 30` 5-arm pilot, `B5` achieves `0.9667` task accuracy with `3` calls vs. `B4`'s `0.9000` with `11` calls (`72.7%` call reduction, `paired_perm_p = 0.047`; `B5` vs. `B2` `p = 0.0225`). In non-throttled live `n = 180` (`Qwen3.8-27B`), `B5` achieves `0.9444` task accuracy (`20` calls) vs. `A3` `0.9389` (`19` calls) and `B1` `0.9000` (`0` calls; `NNI = 22.5`). Full `n = 180` live `B4` (~`980` calls) was not run due to Groq free-tier RPM/TPD quota.

## 16. Multi-Model and Throttling Results
See `Table 4`, `Table 7`, and `Figure 6`/`Figure 8`. Across `R = 3` trials on `n = 180`, `Qwen3.8-27B` achieves `0.9796` micro-F1 and `0.9259 ± 0.0357` task accuracy (`10.3 ± 8.4` calls), while `GPT-OSS-120B` achieves `0.9796` micro-F1 and `0.9444 ± 0.0147` task accuracy (`22.7 ± 12.6` calls), both with `0.0000` unsupported findings.

## 17. C8 Selective-Prediction Analysis
See `Table 6` and `Figure 7`. On `C8` (`18` cases/trial), throttling (`LLM_UNAVAILABLE`) drove `C8` rescue down in Trials 2–3 (`0.1111`/`0.0556` Qwen; `0.5000`/`0.3333` GPT-OSS), whereas unthrottled Trial 1 achieved `0.7222` (`13/18`) on `GPT-OSS-120B` and `0.6667` (`12/18`, `12/12` non-throttled) on `Qwen3.8-27B`. Under throttling, `B5` safely abstained (`selective_risk = 0.0` in throttled Qwen trials) rather than emitting ungrounded claims.

## 18. GroundingGate Adversarial Results
See `Table 8` and `Figure 9`. Across `52` proposals (`40` adversarial across `10` modes + `12` valid controls), `GroundingGate` (`B5`) blocked or flagged **`40/40` (`100.0%`, `95% CI [0.9124, 1.0]`)** adversarial proposals (`32` blocked `UNSUPPORTED`, `8` flagged `CONFLICTING`, `0.0%` leaked) and accepted **`12/12` (`100.0%`, `95% CI [0.7575, 1.0]`)** valid proposals (`0.0%` false rejection). `A3` leaked `40/40` (`100.0%`).

## 19. Real-Repository Block-Level Audit
See `Table 9`, `Table 10`, `Figure 10`, and `Figure 11`. Across `20` pinned OSS repos, `B5` achieved `1.0000` (`95% CI [0.8389, 1.0]`) structured recovery accuracy. Auditing all `42` triggered finding instances (`22` unique rule-repo pairs) plus a stratified sample of `38` non-triggered infra/container files yielded `1.0000` precision (`42/42`, `95% CI [0.9162, 1.0]`), `1.0000` sample-conditioned recall, and `0.0000` sample FPR (`95% CI [0.0, 0.0918]`).

## 20. Trivy Complementarity
See `Table 12` and `Figure 13`. `Trivy v0.77.0` (`trivy config --format json`) reported `3,632` single-layer misconfigurations (`3,379` in `3` Kubernetes repos) and `0` cross-layer detections; `CloudPilot B5` reported `16` cross-layer + `6` AWS rules across `14/20` repos.

## 21. Cost and Performance Analysis
See `Table 13` and `Figure 14`. Across `4` API pricing tiers on `benchmark_real_v4` (`n = 20`), `B5` (`23` calls) reduces estimated LLM cost by **`45.8%–56.0%`** vs. `B4` (`109` calls), e.g., `$0.01279` vs. `$0.02907` (`$0.00064/repo` vs. `$0.00145/repo`) at the Groq 27B tier and `$0.26296` vs. `$0.48484` at the Frontier API tier.

## 22. Error Analysis
See `eval/research_audit/ERROR_ANALYSIS.md`. Primary `C8` failures fall into two distinct classes: (1) provider `LLM_UNAVAILABLE` throttling causing safe abstention, and (2) conservative abstention on ambiguous `http:8081` cases (`5/18` in `GPT-OSS-120B` Trial 1).

## 23. Threats to Validity
See `Table 15`. We explicitly bound construct validity (structured recovery + sampled block audit), internal validity (throttled vs. unthrottled separation + adversarial gate test), external validity (no live `n = 180` `B4` due to quota; unresolved dynamic TF/Helm/CDK indirections), and conclusion validity (family-clustered bootstrap & permutation tests).

## 24. Related Work
Positioned at the intersection of IaC static analysis (`Trivy`, `Checkov`), cross-layer configuration verification, neuro-symbolic program analysis, and grounded multi-agent SE systems.

## 25. Discussion
`CIR` delivers the `0.9796` micro-F1 foundation; `B5` cuts live calls by `72.7%–78.9%` and cost by `45.8%–56.0%`; `GroundingGate` enforces a formal evidence boundary (`100.0%` adversarial mitigation in tested modes); and safe abstention prevents hallucinations during provider throttling at the cost of `C8` coverage.

## 26. Practical Implications
Teams can run `CloudPilot` alongside `Trivy` in CI/CD at `<$0.001/repo` (27B-tier pricing) to catch cross-layer port/service drift without sacrificing single-layer policy coverage.

## 27. Limitations
(1) Full `n = 180` live `B4` (~980 calls) exceeds free-tier Groq RPM/TPD quota; (2) `terraform.py` multi-element `toset([...])` regex extracted only the first key in `parser_indirection_stress.json` (`ISS-03`); (3) dynamic TF expressions, remote registry modules, Helm Go-templates, and CDK synth remain `unresolved_indirection` (`Table 11`); (4) real-repo block audit used a single annotator and stratified `2`-file/repo non-finding sample.

## 28. Reproducibility and Artifact Availability
All scripts, checksums, `16` tables, `15` vector figures, and audit logs are archived in `eval/journal_package_q1/` (`commit: 1dd978e`, `227` tests passing, `115` files lint/format clean).

## 29. Conclusion
CloudPilot demonstrates that pairing a deterministic cross-layer `CIR` with conditional `B5` routing and a strict `GroundingGate` preserves high accuracy (`0.9796` micro-F1; `1.0000` real-repo structured recovery), cuts LLM calls by `72.7%–78.9%`, enforces `0.0000` unsupported findings, and complements single-layer scanners like `Trivy`.
