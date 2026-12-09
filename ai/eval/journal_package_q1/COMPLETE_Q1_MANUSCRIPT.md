# CloudPilot: Deterministic Cross-Layer Repository Analysis with Safe, Selective LLM Assistance

## 1. Abstract
Deploying modern applications to cloud infrastructure requires semantic consistency across application source code, container definitions, and Infrastructure-as-Code (IaC) specifications, yet existing static scanners analyze configuration files in isolation. We present **CloudPilot**, a deterministic cross-layer analyzer with safe, selective LLM assistance. CloudPilot constructs a Cross-Layer Intermediate Representation (`CIR`) unifying application entrypoints, Docker/Compose, Terraform, CloudFormation, Kubernetes, and CDK, and routes ambiguous cases through a conditional multi-agent graph (`B5`) guarded by a deterministic `GroundingGate`. Across `n = 180` locked test cases (`CloudPilot-Bench-360`, `30` test families, `0` overlap with `40` dev/validation families), `B5` achieves `0.9796` micro-F1 (`p = 0.001` vs. deterministic `B1`, `p = 0.002` vs. single-LLM `B2` in offline replay) and maintains `0.9796` micro-F1 and `0.0000` unsupported findings across `R = 3` live trials on `qwen/qwen3.8-27b` (`0.9259 ± 0.0357` task acc) and `openai/gpt-oss-120b` (`0.9444 ± 0.0147` task acc). In a non-throttled live `n = 180` comparison on `Qwen3.8-27B`, `B5` reaches `0.9444` task accuracy (`0.4444` `C8` rescue, `20` LLM calls) vs. `0.9000` for `B1` (`p = 0.2524`, `NNI = 22.5`). In a `52`-proposal adversarial `GroundingGate` stress test, `B5` blocked or flagged `40/40` (`100.0%`, `95% CI [0.9124, 1.0]`) targeted unsupported or conflicting proposals (`0.0%` leaked) while accepting `12/12` (`100.0%`) valid proposals, whereas disabling the gate (`A3`) leaked `40/40` (`100.0%`). On `20` commit-pinned OSS repositories, `B5` achieves `1.0000` structured recovery accuracy (`95% CI [0.8389, 1.0]`); an audit verified `42/42` triggered findings (`1.0000` precision, `95% CI [0.9162, 1.0]`) and found no missed finding in a stratified sample of `38` non-triggered files (sample-conditioned, not exhaustive repository recall). On the same `20` repositories, `B5` reduces live calls by `78.9%` (`23` vs. `109`) and estimated cost by `45.8%–56.0%` vs. `B4`, and complements `Trivy v0.77.0` (`3,632` single-layer findings, `0` cross-layer detections vs. `CloudPilot`'s `16` cross-layer + `6` AWS rules).

## 2. Introduction & Evidence Hierarchy
Modern cloud deployments span heterogeneous artifacts where cross-layer mismatches cause silent runtime failures that single-file IaC linters miss. To avoid overclaiming autonomous LLM synthesis, we organize our evidence around five explicit tiers:
1. **Deterministic `CIR` foundation:** Delivers `0.9796` micro-F1 on `n = 180` controlled cases and `1.0000` structured recovery on `20` OSS repositories.
2. **Conditional `B5` efficiency:** Cuts live LLM calls by `72.7%` (`n = 30` pilot) and `78.9%` (`n = 20` real repos) relative to fixed `B4`.
3. **`GroundingGate` safety boundary:** Mitigates `40/40` targeted adversarial proposals (`Table 8`).
4. **Real-repository scope:** Structured architecture recovery plus single-annotator, sample-conditioned audit (`Table 9`, `Table 10`).
5. **Provider-availability sensitivity:** Separates throttled vs. unthrottled `C8` trials (`Table 6`, `Table 7`).

## 3. Problem Definition and Research Questions
- **RQ1:** Does `CIR` accurately recover cross-layer architecture facts and inconsistencies?
- **RQ2:** Does conditional `B5` preserve accuracy while reducing LLM calls, tokens, latency, and cost?
- **RQ3:** Does `B5` generalize across LLM families and trials, and how does provider availability affect `C8`?
- **RQ4:** Does `GroundingGate` block unsupported or conflicting LLM claims without rejecting valid grounded claims?
- **RQ5:** Does CloudPilot provide complementary coverage to single-layer scanners such as `Trivy`?

## 4. Background and Motivation
Single-layer IaC/container scanners such as `Trivy v0.77.0` excel at intra-file security policies (`DS-0026`, `KSV-*`) but did not detect cross-layer port or service-type mismatches in our evaluation (`Table 12`). Conversely, the evaluated single-LLM configuration `B2` achieved `0.0000` structured joint accuracy on the tested `n = 20` repositories (`Table 9` / `Table 13`) and `0.1000` task accuracy in the `n = 30` pilot (`Table 3`).

## 5. CloudPilot Architecture
See `q1_publication_figures/fig_01_architecture.pdf`. Source files enter `Snapshot`, feed deterministic `CIR` builders, execute deterministic rules (`B1`), optionally invoke `B5` LLM nodes when `CIR` evidence is incomplete/ambiguous, and pass every proposal through `GroundingGate` before emitting findings and AWS cost estimates.

## 6. CIR Design
`CloudPilotIR` (`src/cloudpilot_ai/models/cir.py`) normalizes `NormalizedService`, `ApiEndpoint`, `EnvBinding`, `IaCResource` (Terraform, CloudFormation, CDK, K8s, Helm), and `unresolved_indirections`.

## 7. Deterministic Analysis
Deterministic rules check cross-layer port alignment (`CP-XLAYER-*`), missing health checks, exposed secrets, and AWS architecture/HA/security heuristics (`CP-AWS-*`).

## 8. Conditional B5 Graph
See `q1_publication_figures/fig_02_b5_decision_graph.pdf`. In the non-throttled live `n = 180` evaluation (`Table 5`), `B5` routed **`160/180` (`88.9%`)** cases directly to `0`-call deterministic emission and invoked the LLM on **`20/180` (`11.1%`)** ambiguous/underspecified cases (`20` total calls).

## 9. GroundingGate
`verify_and_reconcile()` (`src/cloudpilot_ai/verification/verifier.py`) enforces file existence, line-bound checks, `CIR` component membership, and `CONFLICTING` preservation with dual `ClaimRecord` provenance. `A3_no_grounding_gate` sets `enable_grounding_gate=False`.

## 10. AWS Cost and Architecture Reasoning
`recommender.py` computes regional monthly AWS estimates across `27` SKUs per region (`us-east-1`, `eu-west-1`, `ap-southeast-1`, `pricing_as_of 2026-09-11`), with explicit fallback labeling.

## 11. Benchmark and Dataset Construction
See `Table 1` (`q1_publication_tables/t01_dataset_composition.md`). `CloudPilot-Bench-360` has `360` cases across `70` disjoint `family_id`s (`90` dev, `90` val across `40` families; `180` locked test across `30` families, `0` overlap). `benchmark_real_v4` has `20` commit-pinned OSS repos across `7` strata.

## 12. Experimental Protocol
All `7` execution modes remain strictly separated (`Q1_DATA_PROVENANCE.md`): (1) `n = 180` offline replay; (2) `n = 30` corrected live 5-arm pilot; (3) `n = 180` live `B1/A3/B5`; (4) `n = 180, R = 3` multi-model `B5`; (5) `n = 20` real repos + block audit; (6) `n = 52` adversarial `GroundingGate`; (7) `Trivy v0.77.0` complementarity.

## 13. Statistical Methodology
Uncertainty is quantified via **family-clustered bootstrap `95%` confidence intervals** (`2,000` replicates, `seed = 20261206`), **paired family-level permutation tests** (`2,000` replicates), **Wilson score `95%` binomial CIs**, and **Number Needed to Invoke LLM (`NNI`)** (`Table 14`).

## 14. Controlled Benchmark Results
See `Table 2`, `Figure 3`, and `Figure 4`. In offline `n = 180` replay, `B5` achieves `0.9796` micro-F1 and `1.0000` task accuracy (`p = 0.001` vs. `B1`, `p = 0.002` vs. `B2`) with `36` calls vs. `B4`'s `296`.

## 15. Live Full-Ablation Results
See `Table 3`, `Table 5`, and `Figure 5`. In the corrected `n = 30` pilot, `B5` achieves `0.9667` task accuracy with `3` calls vs. `B4`'s `0.9000` with `11` calls (`72.7%` reduction, `paired_perm_p = 0.047`; `B5` vs. `B2` `p = 0.0225`). In non-throttled live `n = 180` (`Qwen3.8-27B`), `B5` achieves `0.9444` task accuracy (`20` calls) vs. `A3` `0.9389` (`19` calls) and `B1` `0.9000` (`0` calls; `diff = +0.0444`, `95% CI [0.0, 0.1]`, `p = 0.2524`, `NNI = 22.5`). Live `n = 180` `B4` (~980 calls) was not run due to Groq free-tier quota.

## 16. Multi-Model and Throttling Results
See `Table 4`, `Table 7`, `Figure 6`, and `Figure 8`. Across `R = 3` trials on `n = 180`, `Qwen3.8-27B` achieves `0.9796` micro-F1 and `0.9259 ± 0.0357` task acc (`10.3 ± 8.4` calls), while `GPT-OSS-120B` achieves `0.9796` micro-F1 and `0.9444 ± 0.0147` task acc (`22.7 ± 12.6` calls), both with `0.0000` unsupported findings.

## 17. C8 Selective-Prediction Analysis
See `Table 6` and `Figure 7`. `C8` rescue decreased in trials with increasing `LLM_UNAVAILABLE` events (`0.1111`/`0.0556` Qwen; `0.5000`/`0.3333` GPT-OSS), consistent with provider throttling as the primary observed cause. In unthrottled `GPT-OSS-120B` Trial 1 (`0` errors), `B5` rescued `13/18` (`0.7222`), and the `5/18` misses were conservative abstentions on ambiguous `http:8081` cases. Safe abstention prevented unsupported findings in the tested provider-throttling cases, at the cost of reduced `C8` coverage.

## 18. GroundingGate Adversarial Results
See `Table 8` and `Figure 9`. Across `52` proposals (`40` adversarial + `12` valid), `GroundingGate` blocked or flagged **`40/40` (`100.0%`, `95% CI [0.9124, 1.0]`)** tested unsupported or conflicting proposals (`0.0%` leaked) and accepted **`12/12` (`100.0%`)** valid proposals (`0.0%` false rejection), whereas `A3` leaked `40/40` (`100.0%`).

## 19. Real-Repository Block-Level Audit
See `Table 9`, `Table 10`, `Figure 10`, and `Figure 11`. Across `20` pinned OSS repos, `B5` achieved `1.0000` (`95% CI [0.8389, 1.0]`) structured recovery accuracy. The single-annotator audit verified `42/42` triggered findings (`1.0000` precision, `95% CI [0.9162, 1.0]`) and found no missed finding in a stratified sample of `38` non-triggered files (`0.0000` sample FPR, `95% CI [0.0, 0.0918]`); this is sample-conditioned, not an exhaustive repository recall estimate.

## 20. Trivy Complementarity
See `Table 12` and `Figure 13`. `Trivy v0.77.0` reported `3,632` single-layer misconfigurations (`3,379` in `3` K8s repos) and `0` cross-layer detections; `CloudPilot B5` reported `16` cross-layer + `6` AWS rules across `14/20` repos.

## 21. Cost and Performance Analysis
See `Table 13` and `Figure 14`. Across `4` API price tiers on `n = 20` real repos, `B5` (`23` calls) reduces estimated LLM cost by `45.76%–56.00%` vs. `B4` (`109` calls), e.g., `$0.01279` vs. `$0.02907` (`$0.00064/repo` vs. `$0.00145/repo`) at the reference 27B tier.

## 22. Error Analysis & What `B5` Does Not Prove
We explicitly state what the evidence **does not** prove: (1) `B5` does not achieve a statistically significant task-accuracy improvement over `B1` in the live `n = 180` comparison (`+0.0444`, `p = 0.2524`); (2) live `n = 180` `B4` was not run due to quota; (3) `C8` coverage drops under provider throttling; (4) the `20`-repo audit is single-annotator and sample-conditioned; (5) `GroundingGate` was evaluated on `52` targeted synthetic proposals, not general hallucination immunity.

## 23. Threats to Validity
See `Table 15` (`q1_publication_tables/t15_threats_to_validity.md`).

## 24. Related Work
Positioned across IaC static analysis (`Trivy`, `Checkov`), cross-layer configuration verification, neuro-symbolic program analysis, and grounded multi-agent SE systems.

## 25. Discussion
`CIR` delivers the `0.9796` micro-F1 foundation; `B5` cuts live calls by `72.7%–78.9%` and cost by `45.8%–56.0%`; `GroundingGate` enforces a formal evidence boundary on targeted unsupported proposals; and safe abstention protects output integrity under throttling at the cost of `C8` coverage.

## 26. Practical Implications
Teams can run `CloudPilot` alongside `Trivy` in CI/CD at `<$0.001/repo` (`$0.00064/repo`) **under the measured benchmark workload and reference 27B-tier prices** to catch cross-layer port/service drift.

## 27. Limitations
(1) Full `n = 180` live `B4` exceeds free-tier Groq quota; (2) dynamic TF variables/expressions, remote registry modules, Helm Go-templates, and CDK synth remain `unresolved_indirection` (`Table 11`, `Figure 12`; note `ISS-03` multi-element `toset` was fixed and regression-tested); (3) real-repo block audit used a single annotator and `2`-file/repo stratified sample.

## 28. Reproducibility and Artifact Availability
All scripts, checksums, `16` tables, `15` vector figures, and self-contained artifacts are packaged in `eval/journal_package_q1/q1_artifact_package/` (`228` tests passing, `119` files lint/format clean).

## 29. Conclusion
CloudPilot demonstrates that pairing a deterministic cross-layer `CIR` with conditional `B5` routing and a strict `GroundingGate` preserves high accuracy (`0.9796` micro-F1; `1.0000` real-repo structured recovery), cuts live LLM calls by `72.7%–78.9%` (`n = 30` pilot & `n = 20` real repos), prevented unsupported findings in the tested provider-throttling and adversarial cases, and complements single-layer scanners like `Trivy`.
