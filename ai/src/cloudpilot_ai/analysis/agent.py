"""The Analysis Agent (06 §4): deterministic detectors first; the LLM only for ambiguity.

Every step is a traced task, so the dashboard shows which detector ran, how long it took
and what it found (counts only; never file contents).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from cloudpilot_ai.analysis.ambiguity import (
    ResolutionOutcome,
    resolve_with_llm_detailed,
)
from cloudpilot_ai.analysis.assemble import assemble
from cloudpilot_ai.analysis.detect_env import detect_env
from cloudpilot_ai.analysis.detect_infra import (
    detect_code_signals,
    detect_compose,
    detect_compose_hosts,
    detect_config_files,
    detect_dockerfiles,
    detect_files_outside_the_commit,
    detect_k8s_images,
    detect_loopback,
    detect_static,
)
from cloudpilot_ai.analysis.detect_lang import (
    detect_go,
    detect_jvm,
    detect_node,
    detect_other,
    detect_procfile,
    detect_python,
)
from cloudpilot_ai.analysis.facts import Facts
from cloudpilot_ai.analysis.policy import (
    PolicyAction,
    PolicyParams,
    PolicyPlan,
    plan_resolution,
)
from cloudpilot_ai.analysis.secrets import detect_secrets
from cloudpilot_ai.analysis.snapshot import take_snapshot
from cloudpilot_ai.analysis.topology import detect_topology
from cloudpilot_ai.contracts import AnalysisReport, AnalysisRequest, Stage
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.ports import LLMGateway, RepositoryGateway
from cloudpilot_ai.trace import RunScope

MAX_FILES_READ = 600
MAX_BYTES_READ = 12_000_000


@dataclass
class AnalysisOutcome:
    """Report plus policy and resolution information for evaluation."""

    report: AnalysisReport
    plan: PolicyPlan
    resolution: ResolutionOutcome | None
    facts: Facts
    llm_skipped_reason: str | None = None


def analyze_repository(
    request: AnalysisRequest,
    *,
    repository: RepositoryGateway,
    llm: LLMGateway | None,
    run: RunScope,
    budget: Budget,
    policy: PolicyParams | None = None,
) -> AnalysisReport:
    """Analyze one repository.

    ``policy=None`` preserves historical behavior by using the legacy policy.
    Pass a PolicyParams instance to use a specific resolution policy.
    """
    return analyze_repository_with_trace(
        request,
        repository=repository,
        llm=llm,
        run=run,
        budget=budget,
        policy=policy,
    ).report


def analyze_repository_with_trace(
    request: AnalysisRequest,
    *,
    repository: RepositoryGateway,
    llm: LLMGateway | None,
    run: RunScope,
    budget: Budget,
    policy: PolicyParams | None = None,
) -> AnalysisOutcome:
    """Run repository analysis and return the report plus policy diagnostics."""

    params = policy or PolicyParams.legacy()
    started = time.monotonic()

    # ------------------------------------------------------------------
    # 1. Read repository
    # ------------------------------------------------------------------
    with run.task(
        "read_repository",
        {"commit": request.repository.commit_sha[:12]},
    ) as task:
        snapshot = take_snapshot(
            repository,
            budget=budget,
            max_files=min(request.limits_max_files, MAX_FILES_READ),
            max_total_bytes=min(request.limits_max_bytes, MAX_BYTES_READ),
        )

        task.output = {
            "files_listed": snapshot.listed,
            "files_read": len(snapshot.files),
            "unreadable": len(snapshot.unreadable),
            "truncated": snapshot.truncated,
        }

    facts = Facts(
        snapshot=snapshot,
        repo_name=request.repository.name,
    )

    # ------------------------------------------------------------------
    # 2. Detect languages and frameworks
    # ------------------------------------------------------------------
    budget.check(Stage.ANALYZE)

    with run.task("detect_languages_and_frameworks") as task:
        for detector in (
            detect_python,
            detect_node,
            detect_jvm,
            detect_go,
            detect_other,
            detect_procfile,
        ):
            detector(facts)

        task.output = {
            "frameworks": sorted(facts.frameworks),
            "dependencies": len(facts.dependencies),
            "service_candidates": len(facts.services),
        }

    # ------------------------------------------------------------------
    # 3. Detect infrastructure and configuration
    # ------------------------------------------------------------------
    budget.check(Stage.ANALYZE)

    with run.task("detect_containers_and_config") as task:
        detect_dockerfiles(facts)
        detect_compose(facts)
        detect_k8s_images(facts)
        detect_static(facts)
        detect_config_files(facts)
        detect_files_outside_the_commit(facts)

        task.output = {
            "dockerfiles": sum(1 for service in facts.services.values() if service.dockerfile),
            "config_files": len(facts.config_files),
            "data_stores": sorted(facts.data_stores),
        }

    # ------------------------------------------------------------------
    # 4. Detect environment variables, ports, and health routes
    # ------------------------------------------------------------------
    budget.check(Stage.ANALYZE)

    with run.task("detect_env_ports_health") as task:
        detect_env(facts)
        detect_code_signals(facts)
        detect_compose_hosts(facts)
        detect_loopback(facts)
        detect_topology(facts, request.user_answers)

        task.output = {
            "env_var_names": len(facts.env_vars),
            "ports_found": sum(1 for service in facts.services.values() if service.port),
            "health_routes": sum(1 for service in facts.services.values() if service.health),
        }

    # ------------------------------------------------------------------
    # 5. Scan for secrets
    # ------------------------------------------------------------------
    budget.check(Stage.ANALYZE)

    with run.task("scan_for_secrets") as task:
        detect_secrets(facts)

        task.output = {
            "possible_secrets": sum(
                1 for finding in facts.blockers if finding.code == "SECRET_COMMITTED"
            ),
        }

    # ------------------------------------------------------------------
    # 6. Plan LLM resolution
    #
    # This is intentionally NOT a separate trace task.
    # The original trace sequence must remain compatible with the
    # analysis golden tests and existing dashboard consumers.
    # ------------------------------------------------------------------
    plan = plan_resolution(facts, params)

    facts.policy_decisions = [decision.as_dict() for decision in plan.decisions]

    facts.escalations.update(plan.user_roots)

    resolution: ResolutionOutcome | None = None
    skipped_reason: str | None = None
    model_used: str | None = None

    # ------------------------------------------------------------------
    # 7. Resolve ambiguity
    # ------------------------------------------------------------------
    with run.task("resolve_ambiguity_with_llm") as task:
        # Keep policy diagnostics inside the existing trace task.
        # This avoids introducing a new task into the trace sequence.
        task.output = {
            "policy": params.describe(),
            "decisions": len(plan.decisions),
            "llm_services": len(plan.llm_roots),
            "user_escalations": len(plan.user_roots),
            "actions": {
                action.value: sum(decision.action is action for decision in plan.decisions)
                for action in PolicyAction
            },
        }

        # No LLM configured or available.
        if llm is None or not llm.available:
            skipped_reason = "no LLM provider is configured (MOCKED-ONLY)"

        # Policy does not require an LLM call.
        elif not plan.will_call_llm:
            if not plan.user_roots:
                skipped_reason = "nothing ambiguous enough to need a model"
            else:
                skipped_reason = "policy escalated to the user instead of calling a model"

        # LLM resolution is required.
        if skipped_reason is not None:
            task.skipped = True

            task.output.update(
                {
                    "reason": skipped_reason,
                    "user_escalations": plan.user_roots,
                }
            )

        else:
            if llm is None:  # pragma: no cover - guarded by skipped_reason above
                raise RuntimeError("LLM resolution requested without a gateway")

            budget.check(Stage.ANALYZE)

            resolution = resolve_with_llm_detailed(
                facts,
                llm,
                [facts.services[root] for root in plan.llm_roots],
                apply_rule=params.apply_rule,
            )

            # Merge resolution details into policy diagnostics.
            task.output.update(resolution.summary)

            # Record model usage when supported.
            usage = getattr(llm, "usage", None)

            if callable(usage):
                run.usage = usage()

            if task.output.get("model"):
                model_used = str(task.output["model"])

    # ------------------------------------------------------------------
    # 8. Assemble final report
    # ------------------------------------------------------------------
    budget.check(Stage.VALIDATE_REPORT)

    with run.task("assemble_report") as task:
        report = assemble(
            facts,
            repository=request.repository,
            answers=request.user_answers,
            duration_ms=int((time.monotonic() - started) * 1000),
            model=model_used,
        )

        task.output = {
            "services": len(report.services),
            "blockers": len(report.blockers),
            "warnings": len(report.warnings),
            "missing_info": len(report.missing_info),
            "recommendation": (report.recommendation.method if report.recommendation else None),
        }

    # ------------------------------------------------------------------
    # 9. Return complete analysis outcome
    # ------------------------------------------------------------------
    return AnalysisOutcome(
        report=report,
        plan=plan,
        resolution=resolution,
        facts=facts,
        llm_skipped_reason=skipped_reason,
    )
