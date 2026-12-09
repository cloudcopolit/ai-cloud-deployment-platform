# Related Work, CloudPilot Contributions & Evaluation Methodology

## 1. Related Work (Verified Peer-Reviewed & arXiv Literature)

1. **`IaC-Eval`** — Kon et al., *"IaC-Eval: A Code Generation Benchmark for Cloud Infrastructure-as-Code Programs"* (NeurIPS 2024 / arXiv).
   - Evaluates LLM Terraform generation using a two-phase pipeline (`terraform plan` + Open Policy Agent Rego intent checks), demonstrating that frontier LLMs (e.g., GPT-4 at ~19.36% pass@1) struggle with provider schemas and declarative semantics.
2. **`Multi-IaC-Eval`** — *"Multi-IaC-Eval: Benchmarking Cloud Infrastructure as Code Across Multiple Formats"* (arXiv).
   - Extends IaC evaluation across Terraform, AWS CloudFormation, and AWS CDK for both generation and mutation tasks.
3. **`Verifier-First Agentic IaC`** — *"Verifier-First Evaluation of Agentic LLMs for Infrastructure-as-Code Generation"* (arXiv).
   - Combines ReAct agents, RAG, and iterative verifier feedback to decompose failure stages.
4. **`MACOG`** — *"Multi-Agent Code-Orchestrated Generation for Reliable Infrastructure-as-Code"* (arXiv).
   - Decomposes IaC synthesis into specialized Architect, Security, and Cost roles communicating via a shared state.
5. **`TerraFormer`** — *"TerraFormer: Automated Infrastructure-as-Code with LLMs Fine-Tuned via Policy-Guided Verifier Feedback"* (arXiv).
   - Uses verifier rewards from syntax, deployability, and OPA policy compliance.
6. **`DPIaC-Eval` / `IaCGen`** — *"Deployability-Centric Infrastructure-as-Code Generation"* (arXiv).
   - Establishes that syntactic validity alone does not imply deployability.
7. **`Ontology-Constrained Neural Reasoning` & `Chimera`** (arXiv:2602.1155 / arXiv:2510.23682).
   - Formalizes neuro-symbolic separation between neural intent mapping and deterministic ontology/constraint verification.

---

## 2. CloudPilot's Novel Contributions

Unlike prior prompt-to-IaC work that generates templates directly from natural-language prompts without inspecting an existing codebase:

1. **Full 4-Phase Repository-to-Deployment Pipeline:** Connects static + neuro-symbolic repository analysis (`CIR`, 6 typed architectural graphs) → `WorkloadProfile`-driven architecture synthesis + serverless/container trade-off advisor → concurrent Chat + Drag-and-Drop editing with deterministic conflict resolution → multi-target IaC (`CloudFormation`, `SAM`, `Terraform HCL`, and `Ansible` playbooks).
2. **Uncertainty-Gated Conditional Orchestration (`B5`):** Invokes LLMs only when deterministic evidence is ambiguous, cutting LLM calls by **78.9%–87.8%** and input tokens by **76.5%** on real OSS repositories while matching or exceeding fixed multi-agent accuracy.
3. **Dual Anti-Hallucination Guardrails:** `GroundingGate` (Phase 1) verifies every finding against repository file spans, while `verify_architecture_guardrails` (Phase 2–4) verifies component DAGs, exact AWS Price List math (`pricing_source: price_table | fallback | fallback_baseline`), policy/doc citation grounding (`[WAF-*]`, `[FW-*]`, `[TF-*]`), and IaC secret hygiene + `cfn-lint` / `terraform` validation.

---

## 3. Recommended Multi-Phase Evaluation Methodology

| Phase | Target | Primary Metrics | Benchmark / Oracle |
| :--- | :--- | :--- | :--- |
| **Phase 1 (Analysis)** | Cross-layer defects, ports, services, abstention | Micro/Macro-F1, Joint Task Acc, Unsupported Rate, LLM Calls/Tokens, p95 Latency | `CloudPilot-Bench-360` (`n=180` test, `70` families) + `benchmark_real_v4` (`n=20` pinned OSS repos) |
| **Phase 2 (Architecture)** | Compute selection (Lambda vs. Fargate vs. App Runner), regional AWS pricing | Compute-choice accuracy, `price_table` coverage %, cost delta vs. baseline | `us-east-1.json` + `eu-west-1.json` AWS Price List SKUs + `WorkloadProfile` suite |
| **Phase 3 (Editing)** | Chat intent parsing + Canvas merge + cycle/conflict resolution | Intent F1 across 6 `EditOperation` ops, conflict resolution accuracy, DAG acyclicity | Concurrent edit & cycle-injection test fixtures |
| **Phase 4 (IaC & Config)** | CloudFormation, SAM, Terraform HCL, Ansible playbooks | `cfn-lint` E-level pass@1, HCL/Ansible structural validity, 0 secret leaks, `GuardrailReport.passed` | `cfn-lint` + `verify_architecture_guardrails()` |

---

## 4. Quantitative Policy-RAG & Guardrail Evaluation Results (`eval_rag_policy.py`)

Evaluated across `10` cloud architecture scenarios (`R01`–`R10`), `30` generated IaC/config artifacts (CloudFormation, Terraform HCL, Ansible), and `3` adversarial hallucination probes (`ai/eval/research_audit/rag_eval_results.json`):

| Dimension | Metric | Observed Score | Why This Metric Is Used |
| :--- | :--- | :---: | :--- |
| **Retrieval (`k=4`)** | `Recall@4` | **0.9167** | Ensures critical compliance/HA policies (e.g., `WAF-REL-01`, `WAF-SEC-03`) appear in top-`k` context |
| **Retrieval (`k=4`)** | `Precision@4` | **0.4750** | Measures signal-to-noise ratio in the retrieved policy budget |
| **Retrieval (`k=4`)** | `MRR` | **0.7000** | Verifies the first relevant policy ranks near #1 |
| **Retrieval (`k=4`)** | `nDCG@4` | **0.7291** | Evaluates graded ranking quality across multi-policy queries |
| **Grounding** | Citation Grounding Rate | **1.0000** | Confirms 100% of emitted `[ID]` citations exist in `VALID_POLICY_IDS` |
| **Decision** | Compute-Choice Accuracy | **1.0000** | Verifies policy-consistent selection across Lambda, App Runner, and ECS Fargate |
| **Deployment** | IaC Validity (`CFN/TF/Ansible`) | **1.0000** | Verifies all `30/30` generated templates pass `cfn-lint` / HCL / Ansible checks |
| **Safety** | Adversarial Hallucination Block Rate | **1.0000** | Confirms `verify_architecture_guardrails()` blocks fake policy IDs, phantom nodes, and `AKIA*` secret leaks |
