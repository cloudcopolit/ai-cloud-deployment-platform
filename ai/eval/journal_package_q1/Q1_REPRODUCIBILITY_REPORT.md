# Q1 Reproducibility Report

- **Commit:** `1dd978eb91f15180f42576aabdc24cfb5891a906` (`research/ai-subsystem-v2`)
- **Environment:** Python `3.12` (`~/ai-agents-lab/.venv`), `pytest`, `ruff`, `matplotlib 3.11.2`, `numpy 2.5.2`, `trivy v0.77.0`

## Regeneration Commands
1. `ruff check ... && ruff format --check ...` (`115` files clean)
2. `PYTHONPATH=src:. pytest -q` (`227 passed in 41.01s`)
3. `PYTHONPATH=src:. python3 eval/journal_package_q1/run_q1_live_ablation.py` (requires `GROQ_API_KEY`)
4. `PYTHONPATH=src:. python3 eval/journal_package_q1/run_q1_audits_and_stress.py`
5. `python3 eval/journal_package_q1/run_q1_stats_and_cost.py`
6. `python3 eval/journal_package_q1/generate_q1_tables_and_figures.py`
