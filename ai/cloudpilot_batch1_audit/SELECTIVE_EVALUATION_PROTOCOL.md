# CloudPilot Selective Resolution Evaluation Protocol (provisional)

## Strategies
- D0 deterministic-only.
- L0 LLM-always on eligible cases.
- S1 missing/unresolved-only.
- S2 conflict-triggered.
- S3 evidence-aware selective policy.
- S4 tuned policy (threshold/config selected on development/validation only).
- Oracle: invokes only when the observed LLM result would correct a deterministic error; analysis upper bound only.

All strategies must operate on identical frozen cases and share the same model/prompt/context/validation configuration where applicable.

## Outcome table
For each case/task, record deterministic prediction D, gold Y, LLM invocation A, LLM candidate L, final prediction F, validation result, evidence validity, and costs.
- Rescue: D != Y and F == Y.
- Harmful intervention: D == Y and F != Y.
- Preserved correct: D == Y and F == Y.
- Unresolved: D != Y and F != Y.
- Correct abstention: no usable answer where evidence is insufficient (report separately; requires task-specific definition).
- Missed intervention: D != Y and policy did not call LLM.

## Metrics
### Prediction
- accuracy, macro-F1 and per-class precision/recall for service type;
- exact accuracy for each port semantics task;
- evidence validity/grounding rate.

### Selection/intervention
- call rate = calls / eligible cases;
- rescue rate = rescued deterministic errors / deterministic errors;
- harmful-intervention rate = harmful changes / correct deterministic predictions;
- intervention precision = rescues / all interventions that changed a result (report denominator and definitions);
- corrected errors per call;
- missed-intervention rate;
- coverage and abstention rate.

### Efficiency
- calls per repository/case;
- input/output tokens;
- median and p95 latency;
- cost per case;
- cost per rescue;
- total cost.

### Trade-offs
- risk/coverage curve;
- accuracy vs call-rate curve;
- cost vs accuracy curve;
- compare at matched call-rate/coverage where possible;
- sensitivity to pre-registered cost assumptions.

## Statistics
- Paired policy comparisons.
- Bootstrap confidence intervals clustered by repository, not by service case.
- Report raw case counts and repository counts.
- Avoid claims from tiny strata.
- Report test results once; no tuning on test.

## Logging schema (minimum)
experiment_id, policy, policy_version, case_id, repository, commit, task, gold, deterministic_prediction, deterministic_correct, eligible, selected, selection_reason, model/provider/version, prompt/config hash, llm_prediction, llm_abstained, response_valid, evidence_valid, final_prediction, final_correct, outcome_category, input_tokens, output_tokens, latency_ms, cost, error.

## Reproducibility
Save configuration, dependency lock/environment, model/provider metadata, prompt hashes, benchmark version/hash, raw result JSONL, aggregation script, and exact command. Preserve prior runs; never overwrite.
