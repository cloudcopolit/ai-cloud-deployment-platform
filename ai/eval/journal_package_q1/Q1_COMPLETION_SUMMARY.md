# Q1 Completion Summary (`Q1_COMPLETION_SUMMARY.md`)

Created the complete versioned Q1 package at `eval/journal_package_q1/` without modifying any prior raw artifacts:
- **Live Experiments Added:** Corrected `n=30` 5-arm pilot (`q1_live_30_corrected.json`: `B5` `0.9667` acc, `3` calls vs `B4` `0.9000`, `11` calls) + non-throttled `n=180` live `B1/A3/B5` (`q1_live_180_b1_a3_b5.json`: `B5` `0.9444` acc, `20` calls vs `B1` `0.9000`, `0` calls).
- **Audits & Stress Tests Added:** `20`-repo block-level audit (`42` TP + `38` sampled TN, `100%` precision, `95% CI [0.9162, 1.0]`), `52`-proposal `GroundingGate` (`40/40` mitigated, `95% CI [0.9124, 1.0]`), `10`-case parser/indirection evaluation, `4`-tier cost sensitivity (`45.8%–56.0%` savings), and family-clustered statistical reanalysis.
- **Deliverables Generated:** `16` publication tables (`.md`/`.csv`), `15` vector figures (`.pdf`/`.svg`/`.png`), `COMPLETE_Q1_MANUSCRIPT.md` (29 sections), `Q1_CLAIM_EVIDENCE_MATRIX.csv`, `Q1_DATA_PROVENANCE.md`, `Q1_REPRODUCIBILITY_REPORT.md`, `Q1_ISSUE_REGISTER.md`, `FINAL_Q1_READINESS_ASSESSMENT.md`, and `q1_artifact_package/`.
