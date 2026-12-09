# T10 Real V4 Block Audit

*Table 10: Real-repository block-level audit (42 triggered findings + 38 stratified non-finding files).*

| Metric | Value | 95% Wilson CI | Sample Frame |
| :--- | :--- | :--- | :--- |
| Triggered Findings Precision | 1.0 (42/42) | [0.9162, 1.0] | All 42 triggered finding instances across 20 repos |
| Sample-Conditioned Recall | 1.0 (42/42) | [0.9162, 1.0] | 42 TP + 38 sampled non-triggered infra files |
| Sample False-Positive Rate | 0.0 (0/38) | [0.0, 0.0918] | 38 non-triggered infra/container files |
