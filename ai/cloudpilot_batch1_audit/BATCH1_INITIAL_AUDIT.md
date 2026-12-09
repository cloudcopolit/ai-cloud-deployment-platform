# CloudPilot Batch 1 — Initial Audit

## Scope
Inspected the uploaded `current.zip` archive. The archive contains the project source (`src/`), tests (`tests/`), tools (`tools/`), evaluation artifacts (`eval/`), benchmark clones, and `pyproject.toml`. Root Git metadata was not included, so the project's branch, commit, and original working-tree state cannot be established from this archive.

## Reproducibility / environment
- Python runtime in inspection environment: 3.13.5
- `pytest -q` was attempted.
- Test collection failed because `langgraph` is missing from the inspection environment. Five modules failed collection; this is an environment/dependency issue and **not** a test result about the code.
- The package declares Python >=3.12. The inspection runtime is Python 3.13; the project's intended environment should be reproduced before interpreting test results.
- The benchmark clone for Delivery Plus was checked at the pinned commit in its included Git metadata. Its working tree was clean.

## Confirmed benchmark V2 issues
- 18 cases, all real-repository cases.
- 6 repositories total.
- 13/18 cases come from Delivery Plus; these are clustered within one repository.
- 17 `accept_deterministic`, 1 `skip`.
- 0 cases marked for LLM invocation.
- Every case's `annotation_status` is `draft_pending_human_review`, while the top-level review/freeze artifacts say review completed/frozen. This status inconsistency must be reconciled.
- The freeze-manifest SHA-256 hashes for the three listed artifacts were verified against the uploaded archive and match.
- Human-review decision notes are generic (“Human-reviewed case; deterministic result accepted.”), so the artifact alone does not provide case-specific review rationale. This does not prove review did not occur; it means review depth is not auditable from the notes.

## V1 Delivery/Driver port-label conflict
At the pinned Delivery Plus commit, the label file describes values sourced from `.env.example`:
- delivery-service `.env.example`: PORT=3009; application fallback default: 3008.
- driver-service `.env.example`: PORT=3008; application fallback default: 3009.

Therefore the existing labels are not simply wrong in one direction. The target semantics need to be explicitly defined. If the task is “example-configured port,” the `.env.example` values are the labels. If it is “application fallback default,” the config defaults are the labels. These should not be conflated, and host-published ports should be separate from container/listener ports.

## Current evaluation gap
The existing evaluator scores service paths, frameworks associated with paths, data stores, ports, and deployment recommendations. It does not evaluate the central selective-resolution question:
- service-type prediction;
- invocation-selection quality;
- deterministic-to-LLM rescue;
- harmful intervention;
- call rate/coverage/abstention;
- evidence validation;
- tokens, latency, and cost.

## Recommended Batch 1 corrections
1. Preserve V1 and V2 byte-for-byte as historical artifacts.
2. Add a label semantics document, especially for ports and service types.
3. Audit all V1 labels against pinned source commits; record corrections in a new version, never silently mutate the original.
4. Reconcile V2 top-level and per-case review status; retain original frozen files.
5. Design V3 with repository-disjoint development/validation/test splits.
6. Expand the evaluator before policy implementation.
7. Reproduce the project's declared dependency environment and rerun tests.

## No code changes made yet
This is a source/benchmark audit only. The uploaded archive is an inspection copy. No project source or benchmark artifacts have been modified.
