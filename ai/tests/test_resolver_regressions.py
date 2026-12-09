"""Regression tests for service-candidate handling and resolver safeguards (Part 3.1)."""

from __future__ import annotations

import json

from cloudpilot_ai.analysis.assemble import _resolve_services
from cloudpilot_ai.analysis.facts import ServiceCandidate
from cloudpilot_ai.contracts import ServiceType

from tests.test_llm import FakeProvider, gateway
from tests.test_phase1_regressions import _facts
from tests.test_selective_policy import PolicyParams, run_policy


def test_duplicate_names_at_the_length_limit_stay_unique_and_within_255_chars() -> None:
    long_name = "x" * 255
    facts = _facts(
        {},
        [
            ServiceCandidate(root=f"s{i}", name=long_name, service_type=ServiceType.API)
            for i in range(3)
        ],
    )
    names = [s.name for s in _resolve_services(facts)]
    assert len(set(names)) == 3
    assert all(len(n) <= 255 for n in names)


def test_empty_name_falls_back_to_app_and_stays_unique() -> None:
    facts = _facts(
        {},
        [
            ServiceCandidate(root="a", name="", service_type=ServiceType.API),
            ServiceCandidate(root="b", name="", service_type=ServiceType.API),
        ],
    )
    assert [s.name for s in _resolve_services(facts)] == ["app", "app-2"]


def test_no_service_candidates_means_a_blocker_and_no_model_call() -> None:
    provider = FakeProvider("anthropic", [json.dumps({"services": []})])
    outcome = run_policy({"README.md": "# docs only\n"}, gateway(provider), PolicyParams())
    assert outcome.report.services == []
    assert outcome.plan.decisions == []
    assert provider.prompts == []
    assert {b.code for b in outcome.report.blockers} == {"NO_DEPLOYABLE_SERVICE"}


def test_answer_for_a_service_the_analyzer_never_found_is_ignored() -> None:
    answer = {
        "services": [
            {
                "path": "ghost",
                "kind": "http",
                "port": 80,
                "evidence_file": "Dockerfile",
                "reason": "x",
            }
        ]
    }
    files = {"Dockerfile": "FROM node:24-slim\nCOPY . .\nCMD node consumer.js\n"}
    outcome = run_policy(
        files, gateway(FakeProvider("anthropic", [json.dumps(answer)])), PolicyParams()
    )
    assert [s.path for s in outcome.report.services] == ["."]
    assert outcome.report.services[0].service_type is ServiceType.OTHER


def test_worker_answer_never_receives_a_port_even_with_directive_evidence() -> None:
    files = {
        "Dockerfile": "FROM node:24-slim\nCOPY . .\nCMD node consumer.js\n",
        "consumer.js": "require('kafkajs')\n",
        "bootstrap.yml": "port: 9090\n",  # a directive exists, but the answer says "worker"
    }
    answer = {
        "services": [
            {
                "path": ".",
                "kind": "worker",
                "port": 9090,
                "evidence_file": "bootstrap.yml",
                "reason": "x",
            }
        ]
    }
    outcome = run_policy(
        files, gateway(FakeProvider("anthropic", [json.dumps(answer)])), PolicyParams()
    )
    svc = outcome.report.services[0]
    assert svc.service_type is ServiceType.WORKER
    assert svc.port is None
    assert outcome.resolution is not None
    assert outcome.resolution.details[0].port_applied is False


def test_unknown_kind_answer_changes_nothing() -> None:
    files = {"Dockerfile": "FROM node:24-slim\nCOPY . .\nCMD node consumer.js\n"}
    answer = {
        "services": [
            {
                "path": ".",
                "kind": "unknown",
                "port": None,
                "evidence_file": "Dockerfile",
                "reason": "?",
            }
        ]
    }
    outcome = run_policy(
        files, gateway(FakeProvider("anthropic", [json.dumps(answer)])), PolicyParams()
    )
    assert outcome.report.services[0].service_type is ServiceType.OTHER
    assert outcome.resolution is not None
    assert outcome.resolution.details[0].reject_reason == "nothing_to_apply"
