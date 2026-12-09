# Table 02 Controlled Offline Ablation

*Table 2: Controlled offline replay ablation on locked CloudPilot-Bench-360 test split (n=180).*

| Arm | n | Prec | Rec | Micro-F1 | Macro-F1 | Task Acc (95% CI) | C1 FPR | C8 Rescue | C9 Abstain | Unsupp Rate | Calls (Rate) | In/Out Tok | Med/p95 ms |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| B1_deterministic_only | 180 | 1.0 | 0.96 | 0.9796 | 0.98 | 0.9 [0.8, 1.0] | 0.0 | 0.0 | 1.0 | 0.0 | 0 (0.0) | 0/0 | 6.0/7.0 |
| B2_single_llm | 180 | 0.7722 | 0.8133 | 0.7922 | 0.8167 | 0.9333 [0.8333, 1.0] | 1.0 | 1.0 | 1.0 | 0.1856 | 180 (1.0) | 16248/8100 | 0.0/0.0 |
| B3_det_plus_single_llm | 180 | 1.0 | 0.96 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 0.0 | 1.0 | 1.0 | 0.0 | 36 (0.2) | 2880/1620 | 6.0/7.05 |
| B4_fixed_multi_agent | 180 | 1.0 | 0.96 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 0.0 | 1.0 | 1.0 | 0.0 | 296 (1.6444) | 24652/13320 | 7.0/9.0 |
| A3_no_grounding_gate | 180 | 1.0 | 0.96 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 0.0 | 1.0 | 1.0 | 0.0 | 36 (0.2) | 2880/1620 | 6.0/8.0 |
| B5_proposed_conditional_graph | 180 | 1.0 | 0.96 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 0.0 | 1.0 | 1.0 | 0.0 | 36 (0.2) | 2880/1620 | 6.0/7.05 |
