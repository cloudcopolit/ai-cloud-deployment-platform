# Q1 Reproducibility Report

- **Result-Generation Commits:** `c901cc4` (`r3` multi-model), `1dd978e` (`journal_package`), `fd430df` (`q1_live_30_corrected`, `q1_live_180_b1_a3_b5`, `real_repo_block_audit`)
- **Final Fix & Packaging Commit:** `af79b0f` (`ISS-03` multi-element `toset` fix, `228` tests, self-contained `q1_artifact_package/`)
- **Environment:** Python `3.12` (`~/ai-agents-lab/.venv`), `pytest`, `ruff`, `matplotlib 3.11.2`, `numpy 2.5.2`, `trivy v0.77.0`

## Regeneration Commands
1. `ruff check ... && ruff format --check ...` (`119` files clean)
2. `PYTHONPATH=src:. pytest -q` (`228 passed in 41.17s`)
3. `PYTHONPATH=src:. python3 eval/journal_package_q1/run_q1_live_ablation.py` (requires `GROQ_API_KEY`)
4. `PYTHONPATH=src:. python3 eval/journal_package_q1/run_q1_audits_and_stress.py`
5. `python3 eval/journal_package_q1/run_q1_stats_and_cost.py`
6. `python3 eval/journal_package_q1/generate_q1_tables_and_figures.py`
