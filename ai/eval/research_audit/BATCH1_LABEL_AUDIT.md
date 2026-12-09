# Batch 1: V1 label and artifact audit

## Repository pins and service paths

All 15 cloned V1 repositories match the exact SHA recorded in `eval/benchmark_v2/benchmark_v1_commits.json`. All labeled service paths exist in their pinned clones.

- **Delivery-Plus0/delivery-plus** — commit `0d2fa8a27090`; services=12; missing service paths=none
- **fastapi/full-stack-fastapi-template** — commit `b1125d883948`; services=2; missing service paths=none
- **heroku/nodejs-getting-started** — commit `8b8dec11fcf0`; services=1; missing service paths=none
- **mdn/beginner-html-site** — commit `6cf801f2ce32`; services=1; missing service paths=none
- **spring-projects/spring-petclinic** — commit `500158f73241`; services=1; missing service paths=none
- **dockersamples/example-voting-app** — commit `63e9150ca17a`; services=3; missing service paths=none
- **pallets/flask** — commit `d086db856be1`; services=0; missing service paths=none
- **expressjs/express** — commit `1c6f1b0fe400`; services=0; missing service paths=none
- **heroku/python-getting-started** — commit `561bc55e4aaf`; services=1; missing service paths=none
- **brocoders/nestjs-boilerplate** — commit `9620f159eefe`; services=1; missing service paths=none
- **vercel/commerce** — commit `f7521d57d29f`; services=1; missing service paths=none
- **GoogleCloudPlatform/microservices-demo** — commit `38e7348eb289`; services=11; missing service paths=none
- **testdrivenio/fastapi-tdd-docker** — commit `16433b6621e9`; services=1; missing service paths=none
- **gothinkster/golang-gin-realworld-example-app** — commit `626c372d2594`; services=1; missing service paths=none
- **mdn/todo-react** — commit `d28218cfb353`; services=1; missing service paths=none

## Delivery Plus port semantic conflict

At the pinned commit `0d2fa8a27090beecd39d16472a1412dcf64df775`:

| Service | `.env.example` | `loadConfig()` fallback |
|---|---:|---:|
| `delivery-service` | `PORT=3009` | `3008` |
| `driver-service` | `PORT=3008` | `3009` |

The V1 `labels.yaml` comment explicitly says the ports are sourced from each service's `.env.example`. Under that interpretation, the existing labels (delivery=3009, driver=3008) are internally consistent. Under a different interpretation—application fallback when `PORT` is unset—the values reverse. This is **not a label correction yet**. The benchmark needs a single explicit port target definition and annotations must distinguish configured/example port from fallback default.

## V2 freeze/review metadata

- 18 annotations and 18 decisions; case IDs match exactly.
- Review decisions report `completed`, top-level annotations report `human_review_completed_frozen`.
- Every individual annotation remains `draft_pending_human_review` (18/18).
- All three artifacts named in the freeze manifest have SHA-256 values that match the actual files.
- Decision notes for 17 accepted deterministic cases are generic; individual annotation rationales/evidence are present in the annotation artifact, but the decision file alone does not show case-specific adjudication notes.

Recommendation: **do not edit the frozen artifacts in place**. Treat the status inconsistency as a metadata/provenance warning and address it through a new version or a separate validation report. Preserve the freeze hashes.

## Test execution

The full project test suite was attempted in the available runtime. Collection fails because `langgraph` is not installed. This is an environment/dependency limitation, not evidence that the project tests fail. The new standalone evaluator tests pass.

## Action items

1. Decide and document the port label target: example-configured value, application fallback, container listener, or host-published port.
2. Keep V1/V2 immutable; if any label changes, create a versioned correction with source evidence and change log.
3. Use V1/V2 as development/regression data, not the held-out test set.
4. Benchmark V3 must include a meaningful ambiguous/unresolved subset and repository-level splits.
5. Use the new `eval/selective_eval.py` for intervention outcomes once experiment records are emitted.
