# Q1 Issue Register

| ID | Issue | Classification | Status | Resolution / Impact |
| :--- | :--- | :--- | :--- | :--- |
| ISS-01 | Original `results_360_live_30.json` reused gateway (`150` calls across all LLM arms) | **Measurement Bug** | **Fixed in Q1** | Re-ran `q1_live_30_corrected.json` with per-case gateway (`B4=11`, `B5=3`, `A3=1`, `B2=5` calls) |
| ISS-02 | `run_bench360_multimodel.py` earlier `561`/`1,080` cumulative usage | **Measurement Bug** | **Fixed (`c901cc4`)** | Re-ran per-case (`10.3 ± 8.4` Qwen, `22.7 ± 12.6` GPT-OSS) |
| ISS-03 | `static_for_each_keys` on `toset(["us-east-1a", "us-east-1b"])` parsed only 1st key | **Implementation Bug** | **Fixed** | Tracked paren/bracket depth in `parsers/terraform.py`, added `test_terraform_static_for_each_and_count_expansion` (`6 passed`), regenerated `parser_coverage_10_cases.json` (`["a", "b"]`) |
| ISS-04 | Full `n=180` live `B4_fixed_multi_agent` (~980 calls) blocked by Groq free-tier RPM/TPD quota | **Evaluation-Design Limitation** | **Unresolved (Quota)** | Ran live `n=180` for `B1, A3, B5` (`q1_live_180_b1_a3_b5.json`) + live `n=30` `B4` + offline `n=180` `B4` + real `n=20` `B4` |
| ISS-05 | Real-repo block audit used single annotator (`automated_evidence_check_v1`) + stratified 2-file/repo sample | **Evaluation-Design Limitation** | **Scoped** | Explicitly labeled sample-conditioned recall (`38` TN, `42` TP); dual human annotator kappa remains future work |
| ISS-06 | `n=180` Trials 2–3 Groq `LLM_UNAVAILABLE` throttling | **Reporting Issue** | **Fixed** | Separated throttled vs. unthrottled in Table 7 & Figure 6/8 |
