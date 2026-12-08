# Benchmark Integrity, Ground Truth & Generalization Scope

## 1. Benchmark Metadata & Leakage Controls

Machine-readable metadata lives in `ai/eval/research_protocol/benchmark_metadata.json` and is validated by `audit_benchmark_integrity()` (`ai/src/cloudpilot_ai/evaluation/benchmark_integrity.py`).

- **Inclusion criteria:** Public GitHub repositories with pinned commit SHAs, real application/infrastructure manifests (Dockerfile, Compose, Terraform, CFN, K8s, CDK), and inspectable open-source licenses.
- **Exclusion criteria:** Empty/doc-only repositories, repos requiring proprietary binaries for static parsing, and repos embedded as hidden prompt few-shot examples.
- **Data-leakage audit:** `audit_benchmark_integrity()` scans `ai/src/cloudpilot_ai/**/*.py` and `ai/src/cloudpilot_ai/aws/**/*.json` for mentions of benchmark repository names and reports all hits explicitly in `leakage_findings` rather than ignoring them.
- **Limitations:** `benchmark_real_v4` has `n=20` pinned repositories (small sample size; Python and Terraform/ECS are over-represented relative to .NET/Ruby/non-AWS), so all reports must include Student-t 95% confidence intervals and small-sample warnings.

## 2. Ground-Truth Annotation Protocol

Schema: `AnnotationManifest` and `ExpertLabelRecord` in `ai/src/cloudpilot_ai/evaluation/schemas.py`, template in `ai/eval/research_protocol/annotation_manifest_template.json`.

- **Label creation:** Every label cites explicit `evidence_paths` at the pinned `commit_sha`.
- **Reviewer & disagreement protocol:** Target protocol is dual independent review by experienced cloud engineers (`>= 3` years AWS/IaC experience), with disagreements resolved by a third adjudicator and recorded in `disagreement_notes` (`adjudication_status`: `unreviewed` | `single_annotator` | `agreed` | `adjudicated`).
- **Explicit status semantics (`LabelStatus`):**
  - `present`: Feature/port/service confirmed in repository files.
  - `not_present`: Confirmed absent after inspecting relevant manifests.
  - `not_evaluated`: Intentionally excluded from the offline run (e.g., live AWS apply/drift) — **never** conflated with `not_present` or `pass`.
  - `ambiguous`: Conflicting or incomplete evidence in repo; expected system behavior is abstention / `MissingInfo`.
  - `unsupported`: Outside CloudPilot's supported AWS deployment scope.
- **Current status (disclosed transparently):** `expert_review_complete = false`. Multi-expert blind adjudication is pending; no expert labels are fabricated.

## 3. Generalization Matrix (`SupportLevel`)

Parsing success is **never** equated with deployment support. Each category is classified as `supported`, `partially_supported`, `analyzed_not_deployable`, `unsupported`, or `not_evaluated` in `benchmark_metadata.json`:

| Category | Support Level | Scope Boundary |
|---|---|---|
| Single HTTP container + PostgreSQL | `supported` | Full automated OpenTofu plan/apply/staging/promotion |
| Monorepo | `partially_supported` | Multi-service analysis works; automated deploy is single HTTP service + Postgres |
| Multi-service | `analyzed_not_deployable` | Plans/IaC generated; staging digest promotion & deploy-runner reject >1 ECR repo |
| Private repositories | `partially_supported` | GitHub App token path implemented; excluded from public benchmark |
| Serverless (Lambda/SAM) | `partially_supported` | Templates/costs generated; automated deploy-runner targets ECS |
| Event-driven (Celery/Redis/Kafka/SQS) | `analyzed_not_deployable` | Detected & sized; not yet module-backed in deploy-runner |
| Kubernetes / EKS | `analyzed_not_deployable` | Parsed into CIR for diagnostics; no automated EKS provisioning |
| Multi-database | `analyzed_not_deployable` | Detected & sized; automated stack supports single RDS PostgreSQL |
| Existing infrastructure (TF/CFN/CDK) | `analyzed_not_deployable` | Audited in CIR; no automated state import |
| Multi-region | `unsupported` | Single-region `ArchitecturePlan` only |
| Non-AWS workloads | `unsupported` | AWS-only pricing, policy corpus, and IaC |
| Unsupported frameworks | `not_evaluated` | Triggers `MissingInfo` / unsupported blockers |
