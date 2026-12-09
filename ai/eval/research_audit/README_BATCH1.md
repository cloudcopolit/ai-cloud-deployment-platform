# CloudPilot Batch 1 research audit tools

These are additive files. They do not modify the current analyzer, frozen V1/V2 labels, benchmark artifacts, or prior evaluation results.

## Files

- `eval/research_audit/audit_project.py`: checks V1 clone HEADs against pinned commits, service path existence, V2 freeze artifact hashes, and V2 review-status consistency.
- `eval/research_audit/project_audit.json`: audit output generated from the uploaded project snapshot.
- `eval/research_audit/BATCH1_LABEL_AUDIT.md`: findings and port-label semantic issue.
- `eval/selective_eval.py`: stdlib-only evaluator for selective-resolution JSONL experiment records.
- `tests/test_selective_eval.py`: evaluator tests.

## Run audit from project root

```bash
python ai/eval/research_audit/audit_project.py --project-root .
```

It writes `ai/eval/research_audit/project_audit.json`.

## Run evaluator tests

```bash
cd ai
source .venv/bin/activate
python -m pytest tests/test_selective_eval.py -q
```

## Evaluate an experiment JSONL

Each JSONL record requires `case_id`, `repository`, `task`, `policy`, `gold`, `deterministic_prediction`, and `final_prediction`. Optional fields include `llm_called`, `llm_prediction`, `abstained`, `evidence_valid`, `latency_ms`, `input_tokens`, `output_tokens`, and `cost_usd`.

```bash
python ai/eval/selective_eval.py experiments/selective_results.jsonl --out experiments/selective_metrics.json
```

Metrics are grouped by policy and task. Confidence intervals use repository-cluster bootstrap, not case-level bootstrap.
