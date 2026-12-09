# T03 Live 30 Corrected Pilot

*Table 3: Corrected stratified live 5-arm pilot (n=30, per-case gateway, Groq qwen/qwen3.8-27b).*

| Arm | n | Micro-F1 | Task Acc (95% CI) | C8 Rescue | C9 Abstain | Calls | In/Out Tok | Med/p95 ms |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| B1_deterministic_only | 30 | 1.0 | 0.9 [0.7, 1.0] | 0.0 | 1.0 | 0 | 0/0 | 6.0/11.2 |
| B2_single_llm | 30 | 0.0 | 0.1 [0.0, 0.3] | 0.0 | 1.0 | 5 | 1144/2019 | 528.5/5317.0 |
| B4_fixed_multi_agent | 30 | 1.0 | 0.9 [0.7667, 1.0] | 0.3333 | 1.0 | 11 | 2604/954 | 628.5/1864.75 |
| A3_no_grounding_gate | 30 | 1.0 | 0.9333 [0.8, 1.0] | 0.3333 | 1.0 | 1 | 283/89 | 6.0/519.6 |
| B5_proposed_conditional_graph | 30 | 1.0 | 0.9667 [0.9, 1.0] | 0.6667 | 1.0 | 3 | 774/268 | 7.0/1158.7 |
