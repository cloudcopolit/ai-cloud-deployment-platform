"""Runtime selective policy: when may the analyzer ask a model? (all offline, fake providers)."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path

import cloudpilot_ai.analysis.policy as policy_module
import pytest
from cloudpilot_ai.analysis import analyze_repository_with_trace
from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate
from cloudpilot_ai.analysis.files import Kind
from cloudpilot_ai.analysis.policy import (
    PolicyAction,
    PolicyMode,
    PolicyParams,
    plan_resolution,
)
from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.contracts import ErrorCode, ServiceType
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.trace import Tracer

from tests import fixture_repos as repos
from tests.fakes import MemoryRepo, RecordingSink, request
from tests.test_llm import AMBIGUOUS, FakeProvider, gateway

WORKER_ANSWER = {
    "services": [
        {
            "path": ".",
            "kind": "worker",
            "port": None,
            "evidence_file": "Dockerfile",
            "reason": "no server",
        }
    ]
}


def run_policy(files, llm, params: PolicyParams | None):
    sink = RecordingSink()
    with Tracer(sink).run("ANALYSIS", {}) as run:
        return analyze_repository_with_trace(
            request(),
            repository=MemoryRepo(files),
            llm=llm,
            run=run,
            budget=Budget(seconds=30),
            policy=params,
        )


def hand_facts(files: dict[str, str], services: list[ServiceCandidate]) -> Facts:
    snapshot = Snapshot(
        files=files,
        kinds={
            path: Kind.DOCKERFILE if path.endswith("Dockerfile") else Kind.APP_CONFIG
            for path in files
        },
        hashes={},
    )
    return Facts(snapshot=snapshot, repo_name="fixture", services={s.root: s for s in services})


def only(plan, action: PolicyAction):
    return [d for d in plan.decisions if d.action is action]


# ───────────────────────── the four decisions ─────────────────────────
def test_high_confidence_deterministic_case_makes_no_call() -> None:
    provider = FakeProvider("anthropic", [json.dumps({"services": []})])
    outcome = run_policy(repos.FASTAPI_POSTGRES, gateway(provider), PolicyParams())
    assert provider.prompts == []
    assert outcome.resolution is None
    assert [d.action for d in outcome.plan.decisions] == [PolicyAction.ACCEPT_DETERMINISTIC]
    assert outcome.plan.decisions[0].reason_code == "deterministic_resolved"
    assert outcome.report.services[0].port == 8000


def test_ambiguous_service_type_is_sent_to_the_model_and_resolved() -> None:
    provider = FakeProvider("anthropic", [json.dumps(WORKER_ANSWER)])
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())
    decision = outcome.plan.decisions[0]
    assert decision.action is PolicyAction.ASK_LLM
    assert decision.reason_code == "unknown_service_type"
    assert decision.evidence_files  # recorded: what the model could cite
    assert len(provider.prompts) == 1
    assert outcome.report.services[0].service_type is ServiceType.WORKER
    assert outcome.resolution is not None
    detail = outcome.resolution.details[0]
    assert (detail.evidence_valid_type, detail.type_applied) == (True, True)
    assert detail.evidence_valid_port is None  # no port proposed: explicit, not "valid"
    assert outcome.report.services[0].metadata["port_kind"] is None


def test_missing_evidence_escalates_to_the_user_without_a_model_call() -> None:
    svc = ServiceCandidate(root="svc", name="svc", dockerfile="svc/Dockerfile")
    facts = hand_facts({}, [svc])  # Dockerfile is named but nothing is citable
    plan = plan_resolution(facts, PolicyParams())
    (decision,) = plan.decisions
    assert decision.action is PolicyAction.ASK_USER
    assert decision.reason_code == "no_citable_evidence"
    assert plan.will_call_llm is False
    assert "svc" in plan.user_roots


def test_legacy_params_keep_the_historical_call_even_without_evidence() -> None:
    svc = ServiceCandidate(root="svc", name="svc", dockerfile="svc/Dockerfile")
    plan = plan_resolution(hand_facts({}, [svc]), PolicyParams.legacy())
    assert plan.decisions[0].action is PolicyAction.ASK_LLM


def test_conflicting_port_evidence_escalates_instead_of_guessing() -> None:
    svc = ServiceCandidate(
        root=".", name="app", service_type=ServiceType.API, dockerfile="Dockerfile"
    )
    facts = hand_facts(
        {
            "Dockerfile": "FROM node:24\nEXPOSE 8080\n",
            "bootstrap.yml": "port: 9090\n",
        },
        [svc],
    )
    plan = plan_resolution(facts, PolicyParams())
    (decision,) = plan.decisions
    assert decision.action is PolicyAction.ASK_USER
    assert decision.reason_code == "conflicting_port_evidence"
    assert decision.conflicting_ports == [8080, 9090]


def test_one_consistent_port_is_not_a_conflict() -> None:
    svc = ServiceCandidate(
        root=".", name="app", service_type=ServiceType.API, dockerfile="Dockerfile"
    )
    facts = hand_facts(
        {"Dockerfile": "FROM node:24\nEXPOSE 8080\n", "bootstrap.yml": "port: 8080\n"}, [svc]
    )
    (decision,) = plan_resolution(facts, PolicyParams()).decisions
    assert decision.action is PolicyAction.ASK_LLM
    assert decision.reason_code == "http_service_without_port"


def test_escalation_becomes_a_question_for_the_person_in_the_report() -> None:
    files = {
        "Dockerfile": "FROM node:24-slim\nCOPY . .\nCMD node consumer.js\n",
        "consumer.js": "require('kafkajs')\n",
        "bootstrap.yml": "port: 9090\n",  # recognized as app config, no deterministic port
        "application.yaml": "port: 9091\n",
    }
    provider = FakeProvider("anthropic", [json.dumps(WORKER_ANSWER)])
    outcome = run_policy(files, gateway(provider), PolicyParams())
    assert provider.prompts == []
    assert [d.action for d in outcome.plan.decisions] == [PolicyAction.ASK_USER]
    assert [m.key for m in outcome.report.missing_info] == ["port:shop"]
    assert outcome.llm_skipped_reason == "policy escalated to the user instead of calling a model"


def test_static_sites_are_skipped() -> None:
    outcome = run_policy(repos.STATIC_SITE, gateway(FakeProvider("anthropic")), PolicyParams())
    assert {d.action for d in outcome.plan.decisions} == {PolicyAction.SKIP}


# ───────────────────────── failures never corrupt the prediction ─────────────────────────
def deterministic_view(report):
    return [(s.path, s.service_type, s.port) for s in report.services]


@pytest.mark.parametrize(
    "replies",
    [
        ["not json", "still not json"],  # malformed twice -> invalid output after repair
        ["", ""],  # empty responses
        ['{"services": [{"service": "x"}]}', '{"services": [{"service": "x"}]}'],  # wrong shape
    ],
)
def test_invalid_model_output_keeps_the_deterministic_prediction(replies) -> None:
    baseline = run_policy(AMBIGUOUS, None, PolicyParams()).report
    provider = FakeProvider("anthropic", list(replies))
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())
    assert deterministic_view(outcome.report) == deterministic_view(baseline)
    assert outcome.resolution is not None
    assert outcome.resolution.failure_code == ErrorCode.LLM_INVALID_OUTPUT.value
    assert [m.key for m in outcome.report.missing_info] == [m.key for m in baseline.missing_info]
    assert len(provider.prompts) == 2  # the first try plus exactly one repair


def test_provider_timeout_keeps_the_deterministic_prediction_and_asks_the_user() -> None:
    from cloudpilot_ai.llm.providers import ProviderError

    baseline = run_policy(AMBIGUOUS, None, PolicyParams()).report
    provider = FakeProvider("anthropic", [ProviderError("timeout", "slow")])
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())
    assert deterministic_view(outcome.report) == deterministic_view(baseline)
    assert outcome.resolution is not None
    assert outcome.resolution.failure_code == ErrorCode.LLM_UNAVAILABLE.value
    assert outcome.report.missing_info  # still unresolved, so the user is asked


def test_budget_exhaustion_keeps_the_deterministic_prediction() -> None:
    baseline = run_policy(AMBIGUOUS, None, PolicyParams()).report
    provider = FakeProvider("anthropic", [json.dumps(WORKER_ANSWER)])
    outcome = run_policy(AMBIGUOUS, gateway(provider, max_calls_per_job=0), PolicyParams())
    assert provider.prompts == []  # the budget stops the call before any provider is hit
    assert deterministic_view(outcome.report) == deterministic_view(baseline)
    assert outcome.resolution is not None
    assert outcome.resolution.failure_code == ErrorCode.LLM_UNAVAILABLE.value
    assert "budget" in (outcome.resolution.failure_message or "")


def test_answer_citing_an_unshown_file_is_recorded_invalid_and_not_applied() -> None:
    answer = {"services": [{**WORKER_ANSWER["services"][0], "evidence_file": "other/file.txt"}]}
    provider = FakeProvider("anthropic", [json.dumps(answer)])
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())
    assert outcome.resolution is not None
    detail = outcome.resolution.details[0]
    assert detail.evidence_valid_type is False
    assert detail.reject_reason == "evidence_file_not_shown_for_service"
    assert outcome.report.services[0].service_type is ServiceType.OTHER


@pytest.mark.parametrize("cited", ["./Dockerfile", "/Dockerfile", "../Dockerfile", "docker file"])
def test_evidence_path_must_match_a_shown_file_exactly(cited: str) -> None:
    answer = {"services": [{**WORKER_ANSWER["services"][0], "evidence_file": cited}]}
    provider = FakeProvider("anthropic", [json.dumps(answer)])
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())
    assert outcome.resolution is not None
    assert outcome.resolution.details[0].evidence_valid_type is False
    assert outcome.report.services[0].service_type is not ServiceType.WORKER


def test_missing_evidence_file_field_is_invalid() -> None:
    answer = {"services": [{**WORKER_ANSWER["services"][0], "evidence_file": None}]}
    provider = FakeProvider("anthropic", [json.dumps(answer)])
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())
    assert outcome.resolution is not None
    assert outcome.resolution.details[0].reject_reason == "no_evidence_file"


def test_answer_for_a_path_that_was_not_asked_about_is_ignored() -> None:
    answer = {"services": [{**WORKER_ANSWER["services"][0], "path": "ghost"}]}
    provider = FakeProvider("anthropic", [json.dumps(answer)])
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())
    assert outcome.resolution is not None
    reasons = {d.path: d.reject_reason for d in outcome.resolution.details}
    assert reasons["ghost"] == "path_not_requested"
    assert reasons["."] == "no_answer_for_service"  # the asked service got no answer
    assert outcome.report.services[0].service_type is ServiceType.OTHER


# ───────────────────────── modes ─────────────────────────
def test_deterministic_only_never_calls_even_when_a_model_is_available() -> None:
    provider = FakeProvider("anthropic", [json.dumps(WORKER_ANSWER)])
    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams.deterministic_only())
    assert provider.prompts == []
    assert outcome.resolution is None
    assert outcome.plan.decisions[0].reason_code == "mode_deterministic_only"
    assert outcome.report.services[0].service_type is ServiceType.OTHER


def test_always_llm_asks_about_a_service_the_deterministic_analysis_resolved() -> None:
    answer = {
        "services": [
            {
                "path": ".",
                "kind": "http",
                "port": 8000,
                "evidence_file": "Dockerfile",
                "reason": "uvicorn",
            }
        ]
    }
    provider = FakeProvider("anthropic", [json.dumps(answer)])
    outcome = run_policy(repos.FASTAPI_POSTGRES, gateway(provider), PolicyParams.always_llm())
    assert len(provider.prompts) == 1
    assert outcome.plan.decisions[0].action is PolicyAction.ASK_LLM
    assert outcome.plan.decisions[0].reason_code == "mode_always_llm"
    # production application rule: a model never overrides a deterministic finding
    assert outcome.report.services[0].port == 8000


GO_API_NO_PORT = {
    "Dockerfile": 'FROM golang:1.24\nWORKDIR /app\nCOPY . .\nCMD ["go", "run", "."]\n',
    "go.mod": "module example.com/server\n\ngo 1.24\n",
    "main.go": "package main\n\nfunc main() {}\n",
}


def test_harmful_intervention_is_possible_only_under_the_override_sensitivity_rule() -> None:
    answer = {
        "services": [
            {
                "path": ".",
                "kind": "worker",
                "port": None,
                "evidence_file": "main.go",
                "reason": "empty main",
            }
        ]
    }
    # production rule: the contradictory answer is rejected, deterministic API stays
    fill = run_policy(
        GO_API_NO_PORT, gateway(FakeProvider("anthropic", [json.dumps(answer)])), PolicyParams()
    )
    assert fill.report.services[0].service_type is ServiceType.API
    assert fill.resolution is not None
    assert fill.resolution.details[0].reject_reason == "contradicts_deterministic_type"

    # sensitivity arm: an evidence-validated model answer may replace the deterministic type
    override = run_policy(
        GO_API_NO_PORT,
        gateway(FakeProvider("anthropic", [json.dumps(answer)])),
        PolicyParams.always_llm(apply_rule="evidence_validated_override"),
    )
    assert override.report.services[0].service_type is ServiceType.WORKER


def test_override_rule_can_replace_a_deterministic_port_only_with_directive_evidence() -> None:
    files = dict(repos.FASTAPI_POSTGRES)
    good = {
        "services": [
            {
                "path": ".",
                "kind": "http",
                "port": 8000,
                "evidence_file": "Dockerfile",
                "reason": "x",
            }
        ]
    }
    outcome = run_policy(
        files,
        gateway(FakeProvider("anthropic", [json.dumps(good)])),
        PolicyParams.always_llm(apply_rule="evidence_validated_override"),
    )
    assert outcome.report.services[0].port == 8000  # unchanged: same value
    bad = {"services": [{**good["services"][0], "port": 9999}]}
    outcome = run_policy(
        files,
        gateway(FakeProvider("anthropic", [json.dumps(bad)])),
        PolicyParams.always_llm(apply_rule="evidence_validated_override"),
    )
    assert outcome.report.services[0].port == 8000  # 9999 has no directive: rejected
    assert outcome.resolution is not None
    assert outcome.resolution.details[0].evidence_valid_port is False


# ───────────────────────── independence from benchmark labels ─────────────────────────
FORBIDDEN = ("expected_action", "should_call_llm", "gold", "benchmark", "annotation_status")


def test_policy_signature_cannot_receive_benchmark_fields() -> None:
    assert list(inspect.signature(plan_resolution).parameters) == ["facts", "params"]
    assert not any(word in name for name in PolicyParams.__dataclass_fields__ for word in FORBIDDEN)


def test_policy_and_resolver_code_never_mentions_benchmark_labels() -> None:
    for module_name in (
        policy_module,
        __import__("cloudpilot_ai.analysis.ambiguity", fromlist=["x"]),
    ):
        tree = ast.parse(Path(inspect.getsourcefile(module_name) or "").read_text())
        for node in ast.walk(tree):  # strip docstrings: prose may explain the rule
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(
                node
            ):
                node.body = node.body[1:] or [ast.Pass()]
        code = ast.unparse(tree).lower()
        for word in FORBIDDEN:
            assert word not in code, (module_name.__name__, word)


def test_same_facts_give_the_same_plan() -> None:
    first = run_policy(AMBIGUOUS, None, PolicyParams()).plan.decisions
    second = run_policy(AMBIGUOUS, None, PolicyParams()).plan.decisions
    assert [d.as_dict() for d in first] == [d.as_dict() for d in second]


def test_service_cap_escalates_the_overflow_to_the_user() -> None:
    services = [
        ServiceCandidate(root=f"s{i}", name=f"s{i}", dockerfile=f"s{i}/Dockerfile")
        for i in range(3)
    ]
    files = {f"s{i}/Dockerfile": "FROM x\n" for i in range(3)}
    plan = plan_resolution(hand_facts(files, services), PolicyParams(max_services_per_call=2))
    assert len(only(plan, PolicyAction.ASK_LLM)) == 2
    assert only(plan, PolicyAction.ASK_USER)[0].reason_code == "over_call_service_cap"


def test_mode_values_match_the_evaluator_policy_names() -> None:
    assert {m.value for m in PolicyMode} == {
        "deterministic_only",
        "always_llm",
        "runtime_selective_llm",
    }


def test_http_413_failure_details_survive_resolution_without_corrupting_prediction() -> None:
    from cloudpilot_ai.llm.providers import ProviderError

    baseline = run_policy(AMBIGUOUS, None, PolicyParams()).report

    provider = FakeProvider(
        "groq",
        [
            ProviderError(
                "invalid_request",
                "request too large",
                status_code=413,
                request_bytes=123456,
            )
        ],
    )

    outcome = run_policy(AMBIGUOUS, gateway(provider), PolicyParams())

    assert deterministic_view(outcome.report) == deterministic_view(baseline)
    assert outcome.resolution is not None

    assert outcome.resolution.failure_code == ErrorCode.LLM_UNAVAILABLE.value
    assert outcome.resolution.failure_message
    assert outcome.resolution.failure_details == {
        "attempts": "groq:invalid_request:http=413:bytes=123456"
    }

    assert [m.key for m in outcome.report.missing_info] == [m.key for m in baseline.missing_info]
