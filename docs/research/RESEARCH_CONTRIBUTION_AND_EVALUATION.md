# CloudPilot Research Contribution & Evaluation Methodology

## 1. Core Research Contribution

CloudPilot's contribution is **not** a single prompt or wrapper around an LLM, but a **contract-enforced, cross-layer deployment synthesis architecture** combining eight tightly coupled mechanisms:

1. **Unified Cross-Layer CIR:** Normalizes application manifests, Dockerfiles, Compose, Terraform, CloudFormation, and Kubernetes into one typed intermediate representation for cross-layer reasoning.
2. **Selective LLM Invocation:** Runs deterministic parsers and rules first, invoking LLMs only on unresolved or ambiguous nodes (quantified via `analyze_selective_tradeoff()`).
3. **Grounded Architecture Synthesis:** Ties compute sizing (`_calculate_fargate_sizing`), database selection, and cost estimates to explicit workload parameters and versioned AWS price tables.
4. **Provenance-Pinned Policy Retrieval:** Supports deterministic BM25, vector, and hybrid retrieval over SHA-256-pinned official AWS documentation chunks.
5. **Citation Enforcement & GroundingGate:** Rejects unverified claims and unknown policy citations before they reach users or downstream generators.
6. **Architecture Guardrails:** Deterministically audits generated plans for security/reliability invariants (encryption, private networking, least-privilege IAM).
7. **Analysis-to-IaC/CI/CD Binding:** Propagates exact service names, repositories, architectures (`ARM64`/`X86_64`), health paths, and immutable `@sha256` image digests across Terraform, CloudFormation, and GitHub Actions.
8. **Deployment Verification & Approval Controls:** Enforces deterministic preflight checks, plan-hash-bound human approvals, staging-to-production digest promotion, and isolated OpenTofu execution.

## 2. Baselines, Ablations & Statistical Rigor

- **Unified matrix (`ai/src/cloudpilot_ai/evaluation/ablations.py`):** Evaluates `full_cloudpilot` against `reference_iac_baseline`, `simple_llm_baseline`, `deterministic_only`, `always_invoke_llm`, `bm25_only_rag`, `vector_only_rag`, `hybrid_rag`, and isolated `*_UNSAFE_EVAL_ONLY` ablations (`no_cir`, `no_grounding_gate`, `no_deterministic_rules`, `no_policy_guardrails`, `no_deployment_binding`) under identical repos, prompts, budgets, and models.
- **Statistics (`ai/src/cloudpilot_ai/evaluation/statistics.py`):** Reports `n`, mean, median, std, Student-t 95% CIs, paired Cohen's `d`, exact two-sided sign test and McNemar's p-values, per-category stratification, outlier sensitivity analysis, and explicit small-sample warnings (`n < 30`).
- **Cost & Latency (`CostLatencyRecord`):** Records provider/model, call counts, prompt/completion tokens, retries, fallback providers, wall-clock/retrieval/ingestion latencies, estimated API cost, and AWS cost.
- **Reproducibility (`ReproducibilityManifest`):** Records branch, commit, repo SHAs, benchmark/corpus/price versions, decoding settings, seeds, package versions, config SHA-256, and output artifact SHA-256s while rejecting any secret-like keys or token patterns.

## 3. Implemented Evidence vs. Future Work

| Area | Implemented & Verified Now | Future / Pending Empirical Work |
|---|---|---|
| Deterministic analyzers, CIR, GroundingGate, guardrails, IaC/CI/CD binding | Yes (offline unit + safeguard validation + unconfounded 20-repo offline runner) | Larger multi-language real-world corpus (`n >= 50`) |
| Offline CIR/GroundingGate ablations, stats (Holm-Bonferroni), reproducibility manifest | Yes (3 isolated offline arms + real repo-derived IaC validation) | Full multi-provider live LLM ablation sweep across all 13 arms |
| Deployment-success protocol (8 stages) | Formal schema + preflight + Docker backend tests | Live funded AWS sandbox trial (deploy, health, rollback, drift) |
| Ground-truth & human evaluation | Schemas, blind protocol, kappa/alpha scripts (`uncollected_no_participants`) | Multi-expert blind adjudication & experienced engineer user study |

> **Current Research Status:** Evaluation framework is **approved with conditions**; empirical evidence is **partially verified** (offline static/sandbox evaluation complete; live AWS trials, expert ground-truth adjudication, and human evaluation remain future empirical work).
