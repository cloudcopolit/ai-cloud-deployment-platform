# Table 10 Cost Tokens Latency

*Table 10: Cost, token, call, and latency comparison on benchmark_real_v4 (n=20, reference $0.20/1M in, $0.60/1M out).*

| Arm | Structured Acc | Total Calls | Calls/Repo | Input Tok | Output Tok | Est LLM Cost (20 repos) | Median ms |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| B1_deterministic_only | 1.0 | 0 | 0.0 | 0 | 0 | $0.00000 | 76.0 |
| B2_single_llm | 0.0 | 23 | 1.15 | 28404 | 11850 | $0.01279 | 143.5 |
| B4_fixed_multi_agent | 1.0 | 109 | 5.45 | 120979 | 8127 | $0.02907 | 99.0 |
| B5_proposed_conditional_graph | 1.0 | 23 | 1.15 | 28404 | 11850 | $0.01279 | 133.5 |
