# Reproducibility Report

- **Repository:** `ai-cloud-deployment-platform/ai` (`branch: research/ai-subsystem-v2`, `commit: c901cc4`)
- **Python Environment:** Python `3.12` (`~/ai-agents-lab/.venv`), `matplotlib 3.11.2`, `numpy 2.5.2`, `pytest`, `ruff`
- **External Scanner:** `trivy v0.77.0` (`~/.local/bin/trivy`)

## Verification Commands & Observed Results
1. **Unit & Integration Test Suite:**
   - Command: `PYTHONPATH=src:. pytest -q`
   - Result: **`227 passed in 41.68s`** (exit code `0`)
2. **Lint & Formatting:**
   - Command: `ruff check ... && ruff format --check ...` (`113` files)
   - Result: **All checks passed, `113` files already formatted** (exit code `0`)
3. **Journal Statistical & Adversarial Analyses:**
   - Command: `PYTHONPATH=src:. python3 eval/journal_package/run_missing_journal_analyses.py`
   - Result: Exit code `0`; generated `provenance_audit.json`, `c8_detailed_analysis.json`, `grounding_gate_32_adversarial.json`, `parser_indirection_stress.json`, `real_v4_cost_and_audit.json`.

## Raw File SHA-256 Checksums
See `eval/journal_package/corrected_results/provenance_audit.json` for the complete SHA-256 checksum table covering all `12` primary input/output artifacts.
