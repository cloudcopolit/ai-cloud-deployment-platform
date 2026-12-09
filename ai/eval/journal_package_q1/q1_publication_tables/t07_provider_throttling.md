# T07 Provider Throttling

*Table 7: Provider-throttling vs. unthrottled C8 execution breakdown.*

| Model | Trial | Invoked | LLM_UNAVAILABLE | Abstained | Total Calls | p95 ms | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| qwen/qwen3.8-27b | 1 | 12 | 6 | 6 | 20 | 998.1 | Throttled |
| qwen/qwen3.8-27b | 2 | 2 | 16 | 16 | 6 | 1139.0 | Throttled |
| qwen/qwen3.8-27b | 3 | 1 | 17 | 17 | 5 | 616.95 | Throttled |
| openai/gpt-oss-120b | 1 | 18 | 0 | 5 | 36 | 1700.3 | Unthrottled |
| openai/gpt-oss-120b | 2 | 14 | 4 | 9 | 21 | 1145.95 | Throttled |
| openai/gpt-oss-120b | 3 | 6 | 12 | 12 | 11 | 927.45 | Throttled |
