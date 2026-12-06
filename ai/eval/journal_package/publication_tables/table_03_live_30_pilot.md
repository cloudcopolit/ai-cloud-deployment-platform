# Table 03 Live 30 Pilot

*Table 3: Stratified live 5-arm pilot on n=30 (3 per C1-C10, R=1, Groq qwen/qwen3.8-27b).*

| Arm | n | Micro-F1 | Task Acc (95% CI) | C8 Rescue | C9 Abstain | Unsupp Rate | Calls (Rate) | In/Out Tok | Med/p95 ms |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| B1_deterministic_only | 30 | 1.0 | 0.9 [0.7, 1.0] | 0.0 | 1.0 | 0.0 | 0 (0.0) | 0/0 | 29.0/34.1 |
| B2_single_llm | 30 | 0.0 | 0.1 [0.0, 0.3] | 0.0 | 1.0 | 0.0 | 147 (4.9) | 43157/47984 | 2.0/886.35 |
| B4_fixed_multi_agent | 30 | 1.0 | 0.9 [0.7, 1.0] | 0.0 | 1.0 | 0.0 | 150 (5.0) | 43588/48355 | 34.5/1030.1 |
| A3_no_grounding_gate | 30 | 1.0 | 0.9 [0.7, 1.0] | 0.0 | 1.0 | 0.0 | 150 (5.0) | 43588/48355 | 31.0/33.0 |
| B5_proposed_conditional_graph | 30 | 1.0 | 0.9 [0.7, 1.0] | 0.0 | 1.0 | 0.0 | 150 (5.0) | 43588/48355 | 30.0/35.0 |
