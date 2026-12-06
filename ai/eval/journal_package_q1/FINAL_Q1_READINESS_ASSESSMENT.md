# Final Q1 Readiness Assessment (`FINAL_Q1_READINESS_ASSESSMENT.md`)

## 1. Completed vs. Blocked Q1 Acceptance Criteria

| Q1 Criterion | Status | Evidence / Notes |
| :--- | :--- | :--- |
| Full live `B4/B5/A3` on `n=180` | **Partial (Quota-Bounded)** | Completed `B1/A3/B5` live on `n=180` (`q1_live_180_b1_a3_b5.json`) + `B1/B2/B4/A3/B5` live on `n=30` (`q1_live_30_corrected.json`) + `B4/B5` live on `n=20` real repos; live `B4` on `n=180` (~980 calls) blocked by Groq free-tier RPM/TPD quota |
| Independent block-level real-repo audit | **Completed (Single-Annotator Stratified)** | Audited all `42` triggered finding instances + `38` sampled non-triggered files across `20` repos (`real_repo_audit_log.csv`); dual-annotator kappa remains future work |
| `C8` risk-coverage & provider-error analysis | **Completed** | Case-level & per-trial `R=3` separation of throttled vs. unthrottled trials + risk-coverage (`Table 6`, `Table 7`, `Figure 6`, `Figure 7`) |
| `GroundingGate` adversarial evaluation + CIs | **Completed (`n=52`)** | `40/40` (`100%`, `95% CI [0.9124, 1.0]`) mitigated by `B5` vs `40/40` leaked by `A3` (`Table 8`) |
| Exact statistical methodology & effect sizes | **Completed** | Family-clustered bootstrap `95%` CIs (`2,000` reps), paired permutation `p`-values, `NNI`, Wilson CIs (`Table 14`) |
| Reproducible tables (`16`) & vector figures (`15`) | **Completed** | All regenerated from raw JSONs (`q1_publication_tables/`, `q1_publication_figures/`) |
| Complete 29-section Q1 manuscript & Claim Matrix | **Completed** | `COMPLETE_Q1_MANUSCRIPT.md` + `Q1_CLAIM_EVIDENCE_MATRIX.csv` |

## 2. Remaining Issues by Category
- **Implementation Bug:** `ISS-03` — **Fixed** (multi-element `toset` paren/bracket depth fixed in `parsers/terraform.py` + regression test).
- **Measurement Bugs:** `ISS-01` & `ISS-02` — **Fixed** (per-case gateway accounting active across `r3`, `n=30`, and `n=180`).
- **Evaluation-Design Limitations:** `ISS-04` (Groq free-tier quota prevented live `n=180` `B4`); `ISS-05` (single annotator for block-level audit).
- **Reporting & Artifact Issues:** All resolved (`Q1_CLAIM_EVIDENCE_MATRIX.csv` expanded to 13 claims, manuscript wording tightened, and `q1_artifact_package/` self-contained with `cloudpilot_q1_artifact.tar.gz` + `SHA256SUMS.txt`).

## 3. Verdict
**`Q1-ready only with limitations` (and fully `Q2-ready` for *JSS* / *IST* / *ICSME 2027* right now).**
- **Target Venue Recommendation:** Submit immediately to **JSS** / **IST** (Q1/Q2) or **ICSME 2027** (Feb 26, 2027) / **ASE 2027** (Mar 10, 2027). Before submitting to **EMSE / TOSEM / TSE**, ideally run `B4` on `n = 180` under a paid/non-throttled API quota and add a second independent human annotator for `real_repo_audit_log.csv` to compute Cohen's kappa.
