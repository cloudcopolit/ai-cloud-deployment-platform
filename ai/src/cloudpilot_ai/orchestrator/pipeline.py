"""The steps of one analysis job, in order (ADR-090, 06 §3.4).

Steps are thin: they call the Communication Module, validate contracts and decide what runs
next. There is no repository-inspection logic here (enforced by test_orchestrator_has_no_
repository_logic). Pipeline:

    start ┬ analyze_repo ──┬ validate report ┬ not deployable ────────── save: BLOCKED
          └ discover_infra ┘                 └ architect ─ validate plan ─ save: SUCCESS

A failure on the way skips the rest and saves the report, if there is one already.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError

from cloudpilot_ai.contracts import (
    AnalysisReport,
    AnalysisRequest,
    ArchitecturePlan,
    ErrorCode,
    ErrorInfo,
    JobStatus,
    Stage,
)
from cloudpilot_ai.errors import AgentError
from cloudpilot_ai.orchestrator.comm import CommunicationModule
from cloudpilot_ai.trace import as_agent_error, status_for


@dataclass
class JobState:
    outcome: JobStatus = JobStatus.SUCCESS
    report: AnalysisReport | None = None
    infra: dict[str, Any] | None = None
    plan: ArchitecturePlan | None = None
    fatal: AgentError | None = None
    warnings: list[ErrorInfo] = field(default_factory=list)


def _revalidate[Contract: BaseModel](
    model: BaseModel, cls: type[Contract], stage: Stage
) -> Contract:
    """Contracts are re-validated at the orchestrator boundary; invalid output is an error,
    never silently repaired (06 §2)."""
    try:
        return cls.model_validate(model.model_dump(mode="python"))
    except ValidationError as exc:
        errors = exc.errors()
        loc = errors[0]["loc"] if errors else ()
        raise AgentError.of(
            ErrorCode.SCHEMA_VALIDATION_FAILED,
            f"{cls.__name__} failed contract validation.",
            stage=stage,
            field=".".join(str(p) for p in loc) or None,
            reason=errors[0]["type"] if errors else None,
        ) from None


def run_pipeline(
    comm: CommunicationModule, request: AnalysisRequest, *, source_analysis_id: UUID, region: str
) -> JobState:
    """Raises only when the job cannot even start or its result cannot be saved."""
    comm.budget.check(Stage.FETCH_REPOSITORY)
    comm.tracer.sink.job_started()
    state = JobState()
    try:
        _analyze(comm, request, state)
        if state.report and state.report.is_deployable and comm.has_architect:
            _architect(comm, state, state.report, source_analysis_id, region)
    except AgentError as exc:
        state.fatal = exc
    _save(comm, state)
    return state


def _analyze(comm: CommunicationModule, request: AnalysisRequest, state: JobState) -> None:
    # both only read, so neither waits for the other (06 §3.2 step 2)
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="pipeline") as pool:
        analysis = pool.submit(copy_context().run, comm.analyze, request)
        discovery = pool.submit(copy_context().run, comm.discover)
    state.infra, warning = discovery.result()
    state.warnings += [warning] if warning else []
    try:
        state.report = analysis.result()
    except Exception as exc:
        raise as_agent_error(exc, "analysis") from None
    comm.budget.check(Stage.VALIDATE_REPORT)
    state.report = _revalidate(state.report, AnalysisReport, Stage.VALIDATE_REPORT)


def _architect(
    comm: CommunicationModule,
    state: JobState,
    report: AnalysisReport,
    source_analysis_id: UUID,
    region: str,
) -> None:
    try:
        plan = comm.architect(report, source_analysis_id=source_analysis_id, region=region)
    except Exception as exc:
        raise as_agent_error(exc, "architecture") from None
    state.plan = _revalidate(plan, ArchitecturePlan, Stage.VALIDATE_PLAN)


def _save(comm: CommunicationModule, state: JobState) -> None:
    if state.report is not None:  # also what a failure left behind (e.g. architecture failed)
        comm.tracer.sink.report_ready(state.report)
    if state.fatal is not None:
        state.outcome = status_for(state.fatal)
    elif state.report is not None and not state.report.is_deployable:
        state.outcome = JobStatus.BLOCKED
    elif state.plan is not None:
        comm.tracer.sink.plan_ready(state.plan)
