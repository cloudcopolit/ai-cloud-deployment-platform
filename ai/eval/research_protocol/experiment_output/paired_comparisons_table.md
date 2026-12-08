# Isolated Paired Statistical Comparisons (Offline benchmark_real_v4, n=20)

All arms execute inside the same `run_comprehensive_analysis` pipeline with identical snapshots, file budgets, detectors, verifiers, and scoring; only `enable_cir` or `enable_grounding_gate` varies.

| Comparison | n | Baseline Mean | Proposed Mean | Mean Diff | Cohen's d | Sign Test p | Holm-Bonf p | McNemar p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| service_accuracy:det_vs_no_grounding_gate | 20 | 1.0 | 1.0 | 0.0 | 0.0 | 1.0 | 1.0 | 1.0 |
| service_accuracy:det_vs_no_cir_isolated | 20 | 1.0 | 1.0 | 0.0 | 0.0 | 1.0 | 1.0 | 1.0 |
| cir_diagnostic_findings:det_vs_no_cir_isolated | 20 | 0.0 | 2.1 | 2.1 | 0.865716 | 0.000122 | 0.000366 | None |
