# CloudPilot Q1 Artifact Package

Reproduce all Q1 tables, figures, and audits from `ai/`:
```bash
PYTHONPATH=src:. pytest -q
PYTHONPATH=src:. python3 eval/journal_package_q1/run_q1_audits_and_stress.py
python3 eval/journal_package_q1/run_q1_stats_and_cost.py
python3 eval/journal_package_q1/generate_q1_tables_and_figures.py
# Live Groq runs (requires GROQ_API_KEY):
PYTHONPATH=src:. python3 eval/journal_package_q1/run_q1_live_ablation.py
```
