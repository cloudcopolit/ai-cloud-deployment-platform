# Data Provenance & Integrity Audit

**Branch:** `research/ai-subsystem-v2` · **Baseline Commit:** `c901cc4` · **Audit Date:** `2026-12-06`

## 1. Execution-Mode Separation
All evaluations are strictly separated and never pooled across modes:
1. **Offline Controlled Replay (`n = 180`):** `eval/benchmark_240/results_360_test_offline.json` (`B1, B2, B3, B4, A3, B5` on locked test split).
2. **Live Stratified Pilot (`n = 30`, `R = 1`):** `eval/benchmark_240/results_360_live_30.json` (`3` cases per category `C1–C10`, Groq `qwen/qwen3.8-27b`).
3. **Live Multi-Model Evaluation (`n = 180`, `R = 3`):** `eval/benchmark_240/results_360_live_multimodel_r3.json` (`B5` across `qwen/qwen3.8-27b` and `openai/gpt-oss-120b`, per-case gateway instantiation).
4. **Live Held-Out OSS Repositories (`n = 20`):** `eval/benchmark_real_v4/results_real_v4_live.json` (`20` commit-pinned GitHub repos across `7` strata).
5. **Deterministic Adversarial `GroundingGate` Stress Tests (`n = 16` & `n = 32`):** `eval/research_audit/grounding_gate_adversarial.json` and `eval/journal_package/corrected_results/grounding_gate_32_adversarial.json`.
6. **`Trivy v0.77.0` Complementarity (`n = 20`):** `eval/benchmark_real_v4/trivy_vs_cloudpilot_v4.json` (`trivy config --format json`).

## 2. Phase 1 Integrity Checks (10 / 10 Verified)
1. **Number Regeneration:** Every metric in `publication_tables/` is directly computed from raw JSONs listed in `raw_data_manifest.json`.
2. **Per-Case Gateway Accounting:** Fixed in commit `c901cc4` (`eval/run_bench360_multimodel.py` instantiates `_groq_gateway(model_id)` per case, eliminating the prior `561` / `1,080` cumulative-usage bug).
3. **Retry & Failed-Call Accounting:** `ambiguity_resolver:LLM_UNAVAILABLE` errors are preserved in `c8_details` and counted explicitly in `ERROR_ANALYSIS.md` and Table 5.
4. **`C8` Denominators:** `cases_360.jsonl` test split contains exactly `18` cases per category `C1–C10` (`180` total).
5. **`A3` Bypass Verification:** `src/cloudpilot_ai/baselines/arms.py:206` passes `enable_grounding_gate=(arm != "A3_no_grounding_gate")`, and `src/cloudpilot_ai/verification/verifier.py:68` bypasses all location/resource/component/conflict checks when `False`.
6. **Real-Repo Traceability:** All `20` V4 repositories are pinned in `eval/benchmark_real_v4/manifest.json` and `labels_real_v4.json`.
7. **`Trivy` Reproducibility:** Executed with `~/.local/bin/trivy` (`Version: 0.77.0`), `trivy config --format json`, via `eval/benchmark_real_v4/compare_trivy.py`.
8. **Metadata Logging:** Model IDs, providers (`groq`), commit hashes (`461bc1d`, `c901cc4`), and timestamps are recorded in `MASTER_EXECUTION_LOG.md`.
9. **Zero Train/Test Leakage:** Verified in `corrected_results/provenance_audit.json`: `development` (`90` cases) + `validation` (`90` cases) span `40` `family_id`s; `test` (`180` cases) spans `30` `family_id`s; **`family_overlap_count = 0`**.
10. **Original Results Preserved:** No prior raw files were deleted; new journal analyses are isolated in `eval/journal_package/corrected_results/`.
