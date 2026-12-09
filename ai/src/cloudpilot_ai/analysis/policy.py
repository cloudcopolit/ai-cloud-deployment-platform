"""Runtime policy: *when* may the analyzer ask an LLM? (research question, ADR-015 extension)

Deterministic analysis always runs first. This module then decides, per service candidate,
one of four actions, using only what the analyzer itself observed:

* ``accept_deterministic`` - nothing is unresolved; no model is needed.
* ``ask_llm``              - something is unresolved AND the repository contains evidence a
                             model could cite AND that evidence is not self-contradictory.
* ``ask_user``             - something is unresolved but a model cannot settle it: there is no
                             citable evidence, or the evidence disagrees with itself (for example
                             two different directive-backed ports, which is a question about
                             deployment intent, not about reading code).
* ``skip``                 - the candidate is not an application service worth asking about
                             (a static site).

Hard rules
----------
* The policy reads ``Facts`` only. It never receives, and must never be extended to read,
  benchmark ``expected_action``, ``should_call_llm`` or gold labels; those are evaluation
  targets. ``tests/test_selective_policy.py`` asserts the decision is independent of them.
* No numeric threshold is used, so there is nothing to tune on a test split. The parameters
  below are structural switches, listed in ``docs/SELECTIVE_POLICY.md``.
* ``PolicyMode.DETERMINISTIC_ONLY`` and ``PolicyMode.ALWAYS_LLM`` exist so the controlled
  experiment can run all three arms through the same code path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from cloudpilot_ai.analysis.ambiguity import (
    APPLY_FILL_UNRESOLVED,
    EXCERPT_CHARS,
    ApplyRule,
    _excerpt_files,
    evidenced_ports,
    unresolved_reason,
)
from cloudpilot_ai.analysis.candidate_selection import reportable_service_candidates
from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate

MAX_SERVICES_PER_CALL = 20  # same cap the resolver has always applied


class PolicyMode(StrEnum):
    DETERMINISTIC_ONLY = "deterministic_only"
    ALWAYS_LLM = "always_llm"
    SELECTIVE = "runtime_selective_llm"


class PolicyAction(StrEnum):
    ACCEPT_DETERMINISTIC = "accept_deterministic"
    ASK_LLM = "ask_llm"
    ASK_USER = "ask_user"
    SKIP = "skip"


@dataclass(frozen=True)
class PolicyParams:
    """Structural switches of the runtime policy. There are no tuned numeric thresholds."""

    mode: PolicyMode = PolicyMode.SELECTIVE
    #: How accepted model answers are applied. ``fill_unresolved_only`` is production (ADR-015).
    apply_rule: ApplyRule = APPLY_FILL_UNRESOLVED
    #: Do not call the model for a service with no citable excerpt file; ask the user instead.
    require_evidence_files: bool = True
    #: Escalate to the user when the excerpts declare more than one distinct port.
    escalate_conflicting_ports: bool = True
    max_services_per_call: int = MAX_SERVICES_PER_CALL

    @classmethod
    def legacy(cls) -> PolicyParams:
        """Behavior before the policy existed: call whenever anything is ambiguous."""
        return cls(require_evidence_files=False, escalate_conflicting_ports=False)

    @classmethod
    def deterministic_only(cls) -> PolicyParams:
        return cls(mode=PolicyMode.DETERMINISTIC_ONLY)

    @classmethod
    def always_llm(cls, apply_rule: ApplyRule = APPLY_FILL_UNRESOLVED) -> PolicyParams:
        return cls(mode=PolicyMode.ALWAYS_LLM, apply_rule=apply_rule)

    def describe(self) -> dict[str, object]:
        return {
            "mode": self.mode.value,
            "apply_rule": self.apply_rule,
            "require_evidence_files": self.require_evidence_files,
            "escalate_conflicting_ports": self.escalate_conflicting_ports,
            "max_services_per_call": self.max_services_per_call,
        }


@dataclass
class ServiceDecision:
    """One recorded decision. Holds codes and paths only: never file contents."""

    root: str
    name: str
    action: PolicyAction
    reason_code: str
    reason: str
    unresolved: str | None = None
    evidence_files: list[str] = field(default_factory=list)
    conflicting_ports: list[int] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "root": self.root,
            "name": self.name,
            "action": self.action.value,
            "reason_code": self.reason_code,
            "reason": self.reason,
            "unresolved": self.unresolved,
            "evidence_files": list(self.evidence_files),
            "conflicting_ports": list(self.conflicting_ports),
        }


@dataclass
class PolicyPlan:
    params: PolicyParams
    decisions: list[ServiceDecision] = field(default_factory=list)

    @property
    def llm_roots(self) -> list[str]:
        return [d.root for d in self.decisions if d.action is PolicyAction.ASK_LLM]

    @property
    def user_roots(self) -> dict[str, str]:
        return {d.root: d.reason for d in self.decisions if d.action is PolicyAction.ASK_USER}

    @property
    def will_call_llm(self) -> bool:
        return bool(self.llm_roots)


def _conflicting_ports(facts: Facts, files: list[str]) -> list[int]:
    ports: set[int] = set()
    for path in files:
        # Same window the model would see; evidence beyond it is invisible to the resolver too.
        ports |= evidenced_ports(facts.snapshot.files[path][:EXCERPT_CHARS])
    return sorted(ports) if len(ports) > 1 else []


def _decide_one(facts: Facts, svc: ServiceCandidate, params: PolicyParams) -> ServiceDecision:
    if svc.static_site:
        return ServiceDecision(
            root=svc.root,
            name=svc.name,
            action=PolicyAction.SKIP,
            reason_code="static_site",
            reason="Static sites have no listener or worker question to resolve.",
        )
    unresolved = unresolved_reason(svc)
    files = _excerpt_files(facts, svc)

    if params.mode is PolicyMode.DETERMINISTIC_ONLY:
        return ServiceDecision(
            root=svc.root,
            name=svc.name,
            action=PolicyAction.ACCEPT_DETERMINISTIC,
            reason_code="mode_deterministic_only",
            reason="Policy mode never calls a model; the deterministic result is kept.",
            unresolved=unresolved,
            evidence_files=files,
        )

    if params.mode is PolicyMode.SELECTIVE and unresolved is None:
        return ServiceDecision(
            root=svc.root,
            name=svc.name,
            action=PolicyAction.ACCEPT_DETERMINISTIC,
            reason_code="deterministic_resolved",
            reason="Deterministic analysis resolved type and port; no model needed.",
            evidence_files=files,
        )

    # From here the model is a candidate (selective: unresolved; always: every service).
    if params.require_evidence_files and not files:
        return ServiceDecision(
            root=svc.root,
            name=svc.name,
            action=PolicyAction.ASK_USER,
            reason_code="no_citable_evidence",
            reason="No Dockerfile, entry, platform or config file exists to cite; "
            "a model would only guess.",
            unresolved=unresolved,
        )
    if params.mode is PolicyMode.SELECTIVE and params.escalate_conflicting_ports:
        conflict = _conflicting_ports(facts, files)
        if conflict:
            return ServiceDecision(
                root=svc.root,
                name=svc.name,
                action=PolicyAction.ASK_USER,
                reason_code="conflicting_port_evidence",
                reason=f"Files declare several different ports {conflict}; choosing one is a "
                "deployment-intent question for the user.",
                unresolved=unresolved,
                evidence_files=files,
                conflicting_ports=conflict,
            )
    return ServiceDecision(
        root=svc.root,
        name=svc.name,
        action=PolicyAction.ASK_LLM,
        reason_code=unresolved or "mode_always_llm",
        reason=(
            "Deterministic analysis left this open and citable evidence exists."
            if unresolved
            else "Policy mode asks the model about every eligible service."
        ),
        unresolved=unresolved,
        evidence_files=files,
    )


def plan_resolution(facts: Facts, params: PolicyParams | None = None) -> PolicyPlan:
    """Decide, per reportable candidate, whether to ask a model, the user, or neither."""
    params = params or PolicyParams()
    plan = PolicyPlan(params=params)
    llm_count = 0
    for svc in reportable_service_candidates(facts):
        decision = _decide_one(facts, svc, params)
        if decision.action is PolicyAction.ASK_LLM:
            if llm_count >= params.max_services_per_call:
                decision = ServiceDecision(
                    root=svc.root,
                    name=svc.name,
                    action=PolicyAction.ASK_USER,
                    reason_code="over_call_service_cap",
                    reason="More ambiguous services than one bounded call may carry.",
                    unresolved=decision.unresolved,
                    evidence_files=decision.evidence_files,
                )
            else:
                llm_count += 1
        plan.decisions.append(decision)
    return plan
