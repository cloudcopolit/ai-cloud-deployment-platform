# Human Evaluation Protocol

Implemented in `ai/src/cloudpilot_ai/evaluation/human_eval.py` with template `ai/eval/research_protocol/human_eval_protocol.json`.

> **Current Data Status:** `status = "uncollected_no_participants"`. No participant ratings have been collected or fabricated.

## 1. Participant Criteria
- Experienced cloud/DevOps engineers with `>= 3` years of production AWS and IaC (Terraform/OpenTofu or CloudFormation) experience.
- Independent of CloudPilot's development team (no authors acting as blinded raters).

## 2. Anonymization & Blinding
- Repository names are replaced with opaque `repository_code` tokens (`REPO_01`..`REPO_N`).
- Candidate system outputs (e.g., Full CloudPilot vs. Simple LLM Baseline vs. Reference IaC) are presented under randomized `blinded_arm_code` labels (`ARM_A`, `ARM_B`, `ARM_C`).
- Rater identities are stored as anonymized `rater_id` strings (`RATER_01`..`RATER_K`).

## 3. Task Instructions & Rating Rubric
For each `(task_id, blinded_arm_code)` bundle (analysis summary, architecture plan, citations, cost estimate, IaC, and CI/CD workflow), raters score 7 dimensions on a **1–5 Likert scale** (`1 = Poor/Unsafe`, `5 = Production-ready/Accurate`):
1. `correctness`
2. `usefulness`
3. `clarity`
4. `trustworthiness`
5. `actionability`
6. `citation_quality`
7. `deployment_readiness`

Plus:
- `time_to_review_seconds` (wall-clock review duration)
- `willing_to_approve` (boolean: would the engineer approve this plan for staging/production?)
- `free_text_feedback` (qualitative issues, missing safeguards, or false claims)

## 4. Inter-Rater Agreement & Export
- **2 raters:** `compute_cohens_kappa()` on binary/categorical decisions (`willing_to_approve` and Likert items).
- **>= 2 raters:** `compute_krippendorffs_alpha_ordinal()` across all Likert dimensions.
- **Export:** `export_human_eval_csv()` and `HumanEvaluationSummary.model_dump_json()`.
