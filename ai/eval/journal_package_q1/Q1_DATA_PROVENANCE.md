# Q1 Data Provenance & Execution-Mode Audit

**Branch:** `research/ai-subsystem-v2` · **Result-Generation Commits:** `c901cc4`, `1dd978e`, `fd430df` · **Final Fix/Packaging Commit:** `af79b0f` · **Date:** `2026-12-06`

## 1. Strictly Separated Execution Modes
1. **Controlled Offline Replay (`n = 180`):** `eval/benchmark_240/results_360_test_offline.json` (`B1, B2, B3, B4, A3, B5` on locked `test` split).
2. **Corrected Live Stratified Pilot (`n = 30`, `R = 1`):** `eval/journal_package_q1/q1_corrected_results/q1_live_30_corrected.json` (`B1, B2, B4, A3, B5`, per-case gateway, Groq `qwen/qwen3.8-27b`, `1.2s` pacing). *Original buggy cumulative-call `results_360_live_30.json` is preserved untouched.*
3. **Non-Throttled Live `n = 180` (`B1, A3, B5`):** `eval/journal_package_q1/q1_corrected_results/q1_live_180_b1_a3_b5.json` (`qwen/qwen3.8-27b`, `2.0s` pacing).
4. **Live `n = 180` Multi-Model `R = 3` (`B5`):** `eval/benchmark_240/results_360_live_multimodel_r3.json` (`qwen/qwen3.8-27b` & `openai/gpt-oss-120b`).
5. **Live Real-Repository Evaluation (`n = 20`):** `eval/benchmark_real_v4/results_real_v4_live.json` + block-level audit `real_repo_block_level_results.json`.
6. **Deterministic Adversarial `GroundingGate` (`n = 52`):** `eval/journal_package_q1/q1_corrected_results/grounding_gate_52_adversarial.json`.
7. **`Trivy v0.77.0` Complementarity (`n = 20`):** `eval/benchmark_real_v4/trivy_vs_cloudpilot_v4.json`.

## 2. Phase 1 Verification Checklist (14 / 14 Verified)
- `B5` results trace to commit `1dd978e` (`c901cc4` for per-case `r3`).
- Per-case `_gw()` instantiation active in `run_bench360_multimodel.py` and `run_q1_live_ablation.py`.
- `C8` denominator verified (`18` cases/trial, `180` test cases = `10 × 18`).
- `A3` bypass verified (`arms.py:206`, `verifier.py:68`); `B5` enables `GroundingGate`.
- `20` real V4 repos pinned to 40-char commit SHAs in `eval/benchmark_real_v4/manifest.json`.
- Zero train/test leakage verified (`40` dev/val families vs `30` test families, `0` overlap).
- `Trivy` version `0.77.0` (`trivy config --format json`) recorded.
- Model/provider token prices dated `2026-12-06`; AWS Price List tables dated `2026-09-11`.
- Parser behavior verified across 10 constructs (`parser_coverage_10_cases.json`).
- Manual block-level audit backed by `real_repo_audit_log.csv` (`42` triggered findings + `38` sampled non-findings).
