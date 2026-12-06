# CloudPilot Journal Artifact Package (`eval/journal_package/`)

## Environment
- **Branch / Commit:** `research/ai-subsystem-v2` / `c901cc4`
- **Python:** `3.12` (`~/ai-agents-lab/.venv`) with `pytest`, `ruff`, `matplotlib 3.11.2`, `numpy 2.5.2`
- **External Tool:** `trivy v0.77.0` (`~/.local/bin/trivy`)

## Reproduction Commands
```bash
source ~/ai-agents-lab/.venv/bin/activate

# 1. Unit & integration tests + lint/format
ruff check src tests eval/benchmark_240 eval/benchmark_real_v4 eval/demo_phase2_4_e2e.py eval/eval_rag_policy.py eval/run_bench360_multimodel.py eval/eval_grounding_gate_adversarial.py
PYTHONPATH=src:. pytest -q

# 2. Statistical audit, C8 risk-coverage, 32-proposal GroundingGate, & SHA-256 manifest
PYTHONPATH=src:. python3 eval/journal_package/run_missing_journal_analyses.py

# 3. Generate all 11 tables (MD/CSV) and 10 vector figures (PDF/SVG/PNG)
python3 eval/journal_package/generate_tables_and_figures.py
```

## Directory Contents
- `corrected_results/` — Non-destructive journal statistical & adversarial outputs + SHA-256 checksums (`provenance_audit.json`, `c8_detailed_analysis.json`, `grounding_gate_32_adversarial.json`, `parser_indirection_stress.json`, `real_v4_cost_and_audit.json`).
- `publication_tables/` — `table_01` through `table_11` in `.md` and `.csv`.
- `publication_figures/` — `fig_01` through `fig_10` in `.pdf`, `.svg`, and `.png`.
- `raw_data_manifest.json`, `DATA_PROVENANCE.md`, `REPRODUCIBILITY_REPORT.md`, `manuscript_results.md`, `FINAL_READINESS_ASSESSMENT.md`.
