# T02 Controlled Offline Ablation

*Table 2: Controlled offline replay ablation on locked Bench-360 test split (n=180).*

| Arm | n | Micro-F1 | Macro-F1 | Task Acc (95% CI) | C8 Rescue | C9 Abstain | Unsupp | Calls | Med/p95 ms |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| B1_deterministic_only | 180 | 0.9796 | 0.98 | 0.9 [0.8, 1.0] | 0.0 | 1.0 | 0.0 | 0 | 6.0/7.0 |
| B2_single_llm | 180 | 0.7922 | 0.8167 | 0.9333 [0.8333, 1.0] | 1.0 | 1.0 | 0.1856 | 180 | 0.0/0.0 |
| B3_det_plus_single_llm | 180 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 1.0 | 1.0 | 0.0 | 36 | 6.0/7.05 |
| B4_fixed_multi_agent | 180 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 1.0 | 1.0 | 0.0 | 296 | 7.0/9.0 |
| A3_no_grounding_gate | 180 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 1.0 | 1.0 | 0.0 | 36 | 6.0/8.0 |
| B5_proposed_conditional_graph | 180 | 0.9796 | 0.98 | 1.0 [1.0, 1.0] | 1.0 | 1.0 | 0.0 | 36 | 6.0/7.05 |
