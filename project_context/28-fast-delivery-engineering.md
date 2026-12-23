# Fast-delivery engineering protocol (owner request, Dec 22, 2026)

Goal: implement every feature fast **and** at the highest quality. Speed comes from moving slow checks to the end of each batch, not from dropping them. Quality is enforced at the batch gate; during development only fast, local, targeted checks run.

## 1. Three loops

| Loop | When | What runs | Budget |
|---|---|---|---|
| **Inner** | after each change | only what the change touches: affected tests (`pytest path/to/test_x.py -x -q`, `--lf`; `vitest related <files> --run`), `ruff check --fix` + `ruff format` on changed files, `mypy` on changed modules, `tsc --incremental --noEmit`, `eslint` on changed files | seconds |
| **Middle** | end of a workstream (WS) or a coherent feature | the touched package's full tests (`pytest -n auto` with pytest-xdist), migration up/down if migrations changed, frontend build only if routes/deps changed, contract tests between packages | minutes |
| **Outer = batch gate** | end of every batch, once | full backend/AI/frontend suites with coverage gates, full lint and types, Playwright E2E + axe, dockerfile-bench (GitHub Actions), security scans, real AWS E2E (owner-approved), **all GitHub workflows green on the PR to `dev`**, then the batch report (`23`) | as long as needed |

## 2. What we do not do during a batch

- Wait for CI after a push, or watch pipelines.
- Open a PR per change (one PR per batch).
- Run full suites or E2E after every edit.
- Re-run checks for code that did not change.
- Stop work while a long command runs: start it in the background and continue with independent work.
- Let red accumulate: an inner-loop failure is fixed immediately (fix-forward), before the next change.

Pushes to `feat/fix-gaps` are frequent (backup and visibility), and CI on that branch may be red mid-batch. WS0 sets workflows so heavy jobs run on PRs to `dev` (plus manual dispatch), with `concurrency: cancel-in-progress` and path filters, so pushes do not queue long pipelines.

## 3. Use the tools built in

- Independent commands in parallel (lint + tests + type check in one round).
- Long runs (full suite, bench, builds) in the background while coding the next piece.
- Scripts added in WS0, used every time:
  - `scripts/dev/quick-check.sh`: runs the inner loop on files changed since the last commit (or a given base).
  - `scripts/dev/gate.sh`: runs the full outer loop locally (everything except GitHub-only jobs) and prints one PASS/FAIL table.
- Test speed: pytest-xdist, reused test database, fixture LLM provider (no network), golden files, fakes over mocks.
- Task list for workstreams; batch report at the end.

## 4. Quality bar that never moves (even when fast)

- **Clean architecture:** pure domain/core (no clock, randomness, env or network inside; inputs passed in), ports and adapters for AWS, Git providers, LLMs, registries, executors; backend modules per domain in `backend/app/modules/*`; AI logic in `cloudpilot_ai`; no business logic in routers or React components.
- **Typed contracts:** Pydantic on the backend, generated OpenAPI types + zod on the frontend; versioned tool envelopes (`15`); no untyped dicts crossing boundaries.
- **Deterministic generators** (Dockerfile, IaC): golden tests, seeded shuffles, purity scan.
- **Tests with the code:** each feature lands with behavior tests (unit + one integration path); property tests for generators; coverage gates stay (backend 90%).
- **Safety rules from SKILL.md:** plan-hash approvals, envelopes, no repo code execution in analysis, no secrets anywhere.
- **Reversible migrations**, feature flags for incomplete user-visible features, ADR for new infrastructure, docs and the plugin updated in the same batch.
- **Small, readable units:** no dead code, no commented-out code, clear names, errors typed and surfaced to the UI with request ids.

## 5. Definition of done

- **Feature:** code + tests + types + docs, inner loop green, behind a flag if incomplete.
- **Workstream:** middle loop green.
- **Batch:** outer gate fully green (every workflow on the PR), acceptance criteria measured, batch report written (`23`), owner approves the merge.
