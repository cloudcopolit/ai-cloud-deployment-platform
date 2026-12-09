#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "========== VERIFY ALL PINNED BENCHMARK CLONES =========="
python tools/verify_benchmark.py

echo
echo "========== RUN EVALUATION (ONLY AFTER PIN CHECK) =========="
python eval/run_eval.py --repos eval/benchmark_clones --labels eval/labels.yaml
