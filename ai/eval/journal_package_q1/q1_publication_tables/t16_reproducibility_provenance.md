# T16 Reproducibility Provenance

*Table 16: Reproducibility and artifact provenance.*

| Artifact | Script / Source | Verification |
| :--- | :--- | :--- |
| Controlled Offline n=180 | eval/benchmark_240/results_360_test_offline.json | SHA-256 verified |
| Corrected Live n=30 & n=180 | eval/journal_package_q1/run_q1_live_ablation.py | Per-case gateway |
| Block Audit, GG52, Parser10 | eval/journal_package_q1/run_q1_audits_and_stress.py | Seeded / pinned clones |
| Stats & Cost Sensitivity | eval/journal_package_q1/run_q1_stats_and_cost.py | Seed=20261206, 2000 reps |
