# CloudPilot Benchmark V3 Protocol (provisional)

## Purpose
V3 is designed to evaluate selective LLM resolution, not to maximize deterministic analyzer accuracy. Deterministic analysis is a baseline and a first-stage system; its unresolved/error cases are expected to motivate LLM use.

## Benchmark unit
A case is a repository snapshot + service scope + task. Cases are grouped by repository. Repository is the split and bootstrap unit to prevent leakage.

## Tasks (separate labels)
1. Service role/type: HTTP/API, web/static, worker, other, unknown (taxonomy must be mapped to existing contracts before annotation).
2. Listener port semantics, kept distinct:
   - effective configured application listener;
   - application fallback/default;
   - container declaration (e.g., EXPOSE);
   - host-published port;
   - not applicable / unknown.
   The primary task must select one semantics and define it before annotation. Secondary port semantics may be scored separately.
3. Optional evidence-grounding task: whether the proposed evidence supports the predicted task label.

## Case strata
- clear deterministic evidence;
- missing explicit value but inferable from source/config/framework;
- distributed cross-file evidence;
- conflicting signals;
- multiple service candidates/shared files;
- monorepo context;
- worker vs HTTP ambiguity;
- static site vs runnable service;
- framework-default cases;
- insufficient evidence / unanswerable;
- misleading/distractor evidence;
- truncated or inaccessible repository snapshot.

Report real repositories and controlled synthetic fixtures separately. Synthetic cases can be used for targeted stress tests, not as a substitute for real-repository generalization.

## Target size
Pilot first. Provisional target: 60–100 service/task cases from at least 25 distinct repositories, with enough ambiguous cases to estimate intervention effects. This is a planning target, not a statistical guarantee. If collection is difficult, prioritize repository diversity and adjudication quality over raw case count.

## Split
- Development: policy/feature development.
- Validation: threshold/configuration selection.
- Test: final frozen evaluation.
Split by repository. Do not use test repositories for policy design, prompt changes, candidate-selection changes, or threshold tuning.

## Annotation
Each case includes:
- repository URL/name;
- full commit SHA;
- service path;
- task and target semantics;
- gold label;
- evidence path + exact line range + excerpt;
- evidence class (explicit/configured/default/inferred/absent/conflicting);
- rationale;
- annotation source/reviewer;
- disagreement and adjudication record;
- case status.

Annotators establish ground truth without seeing policy/model outputs. Two annotators are preferred where feasible; adjudicate disagreements. A generic “reviewed” note is not sufficient provenance.

## Invocation labels
Do not use a subjective gold label “LLM should be called” as the primary truth. The research outcome is empirical: whether a policy's invocation on a case improved or harmed the result and what it cost. Cases may be tagged as ambiguous/LLM-relevant for stratified analysis, but this tag must have operational criteria and be independently reviewed.

## Freeze
Version every benchmark release. Store raw annotations, adjudicated labels, commit pins, file hashes, split IDs, and changelog. Never edit frozen benchmark files in place.
