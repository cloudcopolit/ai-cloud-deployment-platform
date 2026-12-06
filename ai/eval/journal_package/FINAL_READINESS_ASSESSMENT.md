# Final Journal Submission-Readiness Assessment

## Issue Classification Summary

| Issue | Classification | Status | Details |
| :--- | :--- | :--- | :--- |
| Cumulative `gw.usage()` (`561` / `1,080` calls) | **Measurement Bug** | **Fixed (`c901cc4`)** | Per-case gateway instantiation yields true `10.3 ± 8.4` (Qwen) and `22.7 ± 12.6` (GPT-OSS) calls |
| Missing `.env` path in intermediate check | **Implementation Bug** | **Fixed (`c901cc4`)** | Loads `ROOT.parent / ".env"` and validates `GROQ_API_KEY` |
| Omitted `C8` & throttled vs. unthrottled split | **Reporting Issue** | **Fixed** | Added Table 4, Table 5, `ERROR_ANALYSIS.md`, and risk-coverage (`Figure 6`) |
| Benign `A3` vs. `B5` (`0.0` unsupported) lacked causal proof | **Evaluation-Design Limitation** | **Fixed** | Added `32`-proposal adversarial `GroundingGate` test (`Table 6`: `100%` mitigated vs `100%` leaked) |
| Offline vs. live & `Trivy` framing conflation | **Reporting Issue** | **Fixed** | Separated all `6` execution modes; framed `Trivy` as capability complementarity (`Table 9`) |
| `n=30, R=1` 5-arm live pilot & Groq RPM throttling on `B4` `n=180` | **Evaluation-Design Limitation** | **Documented** | Explicit in Table 3 & Table 11; full `n=180` `B4` live repeat blocked by free-tier Groq RPM quota |
| Real-world `n=20` labels cover structured fields, not full IaC blocks | **Unresolved Concern (for Q1)** | **Scoped** | Scoped as structured recovery + manual audit of `22` triggered rules (`Table 8`) |

## Submission-Readiness Verdict
- **Q2 Journal (e.g., *Information and Software Technology* / *Journal of Systems and Software* or *ICSME 2027*):** **Ready after writing the full manuscript** using `manuscript_results.md`, `publication_tables/`, and `publication_figures/`. All measurement bugs are fixed, execution modes are cleanly separated, `0` train/test leakage is verified, and `GroundingGate` + `C8` throttling are rigorously analyzed.
- **Top Q1 Journal (e.g., *EMSE* / *TOSEM* / *TSE*):** **Ready only after two additional experiments** if targeting top Q1 empirical standards: (1) repeating `B4` vs. `B5` vs. `A3` live on all `n = 180` cases under a non-throttled/paid API quota, and (2) expanding real-world block-level manual annotation (including sampled non-findings for recall) beyond `20` repositories.
