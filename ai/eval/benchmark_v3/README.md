# Batch 2 — Benchmark V3 preparation tools

This package adds a schema and validator for *new* Benchmark V3 cases. It does not modify V1 or frozen V2 data, and it does not generate gold labels.

## Install
Extract from the repository root using:
```bash
unzip -n ~/Downloads/cloudpilot_batch2_changes.zip -d .
```

## Validate a proposed JSONL file
```bash
python ai/eval/benchmark_v3/validate_benchmark_v3.py ai/eval/benchmark_v3/cases.jsonl --report ai/eval/benchmark_v3/validation_report.json
```

Repository-level split leakage is rejected: one repository cannot appear in more than one split. Adjudicated/frozen entries must contain annotator IDs, rationale, and evidence.

## Important
Do not mark cases `adjudicated` or `frozen` without completing the annotation/review process. The validator checks structural requirements only; it does not verify that evidence supports the gold label.

## Read-only V2 inventory

Create a machine-readable inventory of V2 cases to plan V3 coverage:
```bash
python ai/eval/benchmark_v3/inventory_v2.py
```
This writes `v2_inventory.json` and `v2_inventory.csv`. It is a planning aid only; it does not change V2 or certify annotation quality.
