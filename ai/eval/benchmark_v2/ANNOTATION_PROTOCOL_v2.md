# Benchmark v2 annotation protocol

## Status and separation
These records are draft annotations for human review, not ground truth. Benchmark v2 is a separate extension. Do not edit `eval/labels.yaml`, the v1 label file, or the v1 baseline. Preserve the original v1 repository set, labels, and commit pins byte-for-byte.

## Unit of annotation
One case represents one deployable application service at one immutable repository commit. Monorepo roots and infrastructure components are not application services. A root-level filtering/negative-control case may be retained separately when it tests whether a non-service should be skipped. Synthetic fixtures must be stored and reported separately from real repositories.

## Evidence
Every real-repository case must include the full 40-character commit SHA, service path, repository-relative evidence paths, exact line ranges, and excerpts extracted from the pinned checkout. Do not invent excerpts or infer missing source content. Recheck all paths and line ranges before adjudication.

## Decision states
- `known`: evidence establishes a value.
- `uncertain`: evidence is conflicting, indirect, or leaves multiple plausible values.
- `missing`: a required value cannot be established from available repository evidence.
- `not_applicable`: the concept does not apply to this service/case.

## Port evidence kinds
`listener_binding` means application code binds a concrete listener.
`container_declaration` means a container-level declaration such as Docker EXPOSE; it does not prove an application listener.
`framework_default` means a documented framework default, with framework/version recorded in annotator notes and checked against authoritative documentation.
`environment_default` means launch/configuration code supplies a fallback that an environment variable may override.
`none` means no relevant port evidence exists.
`not_applicable` means there is no application listener concept for this case.

Multiple evidence kinds may be recorded together. `none` and `not_applicable` are exclusive and must not be combined with other kinds. Distinguish internal listener ports from host-published Compose ports. A development-server port is not automatically the production port of a static site.

## Expected action
- `accept_deterministic`: strong evidence supports the deterministic result; no model is needed.
- `ask_llm`: relevant repository evidence exists, but deterministic analysis cannot resolve it.
- `ask_user`: the missing decision depends on deployment intent or user-provided information.
- `skip`: the case is not a deployable service or the decision is not applicable.
`should_call_llm` must be true exactly when `expected_action` is `ask_llm`.

## Quality control
Have a second annotator review cases where practical. Reviewers verify commit pins, paths, line ranges, excerpts, service boundaries, and action labels. Adjudicate against source evidence, not model output. Keep a decision log. Do not score v2 until annotations are reviewed and approved. Report real repositories and synthetic fixtures as separate strata.

## Draft-specific cautions
The Spring Boot 8080 and Next.js 3000 values in this draft are framework-default hypotheses and require authoritative documentation checks matching the pinned framework versions before approval. Delivery Plus service ports are environment-overridable defaults; do not describe them as immutable runtime values. The API Gateway Compose mapping confirms host publication for 3000; absence of a mapping in the inspected Compose excerpt must not be interpreted as proof that a service is unreachable by every other means.
