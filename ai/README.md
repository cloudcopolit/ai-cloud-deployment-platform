# AI layer (`cloudpilot_ai`)

The AI layer is one Python package, `cloudpilot_ai`, in `ai/src/`. It is a
**stateless library** (ADR-009): the backend worker imports it and calls its
public API; the package never imports the backend and never touches the
database. It receives everything it needs through *ports* (interfaces) that
the backend implements, and reports progress through an `EventSink`.

| Module | Status | Purpose |
|---|---|---|
| `contracts` | REAL | Pydantic v2 contracts shared with the backend (ADR-018): `AnalysisRequest`, `AnalysisReport`, `ArchitecturePlan`, `AgentResult`, `ErrorInfo`. Strict: unknown fields rejected. |
| `prototype` | SIMULATED, to be deleted | The earlier canned analyzer/architect. Replaced by the real orchestrator and agents (WORKLOG slices S2–S4). |

`WORKLOG.md` at the repository root tracks what is REAL, SIMULATED or MOCKED-ONLY.

## Rules

- Never import `app.*` (the backend). The backend depends on this package, not the reverse.
- Never execute code from an analyzed repository; parse text only.
- Never put secrets, tokens or source excerpts into contracts, events or logs. Env var **names** only.
- LLMs never authorize infrastructure changes; `ArchitecturePlan.requires_human_approval` is `Literal[True]`.

## How CI checks it

`ai/` is a single CI project (it has `pyproject.toml`). The [AI workflow](../.github/workflows/ai.yml)
discovers it with `.github/scripts/discover_ai_projects.py`, then from `ai/` runs
`pip install -e ".[dev]"`, `ruff check .`, `ruff format --check .`, `mypy .` (config in
[`mypy.ini`](mypy.ini)) and `pytest -m "not live_llm"`.

Tests are deterministic and offline: GitHub, LLM providers and AWS are replaced by fakes.
Tests that need a live model are marked `@pytest.mark.live_llm` and never run in CI.

## Phase 2–4 Pipeline Schemas & Semantics

- **`ArchitecturePlan` (`contracts.py`):** Canonical state with unique `Component.id`s, cycle-free `depends_on`, `CostEstimate` (`monthly_total == sum(lines)`), and `requires_human_approval: Literal[True]`. Each `CostLine` carries `pricing_source: "price_table" | "fallback"` so downstream consumers can flag fallback estimates.
- **`EditOperation` & `CanvasEvent` (`architecture/editor.py`):** Decoupled schemas for chat intent (`add_component`, `remove_component`, `update_config`, `connect`, `disconnect`, `replace_type`) and drag-and-drop canvas events (`resource_added`, `resource_removed`, `resource_updated`, `resources_connected`, `resources_disconnected`).
- **Merge & Conflict Rules:** Operations sort by `(timestamp_seq, source_rank)` where `canvas` (`1`) overrides `chat` (`0`) on same-timestamp ties. `remove_component` strips dangling `depends_on` edges and records a conflict note if it supersedes an earlier `update_config`; `connect` rejects self-loops and cycles via DFS; `CostEstimate` is recomputed after every merged batch.
- **`DeploymentArtifact` (`deployment/cfn_generator.py`):** Generates CloudFormation (`network_mode="managed" | "external"`) or SAM YAML across `container`, `static_site`, and `serverless` archetypes, plus non-executing CLI commands. `TemplateValidationResult.validator` reports `"cfn-lint"` when `cfn-lint` runs or `"builtin"` when falling back to the built-in YAML/DAG validator.

## Running the checks locally

```bash
cd ai
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]" -r requirements-dev.txt
ruff check . && ruff format --check . && mypy . && pytest -m "not live_llm"
```

Or, without a local Python 3.12, in the backend test image (see `Makefile`, target `check-ai`).
