"""Focused regression tests for Phase 1 resolver and assembly safeguards."""

from __future__ import annotations

from types import SimpleNamespace

from cloudpilot_ai.analysis.ambiguity import (
    AmbiguityAnswer,
    ServiceAnswer,
    _port_is_evidenced,
    resolve_with_llm,
)
from cloudpilot_ai.analysis.assemble import _resolve_services
from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate
from cloudpilot_ai.analysis.files import Kind
from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.contracts import ServiceType


class _FakeLLM:
    available = True

    def __init__(self, answer: AmbiguityAnswer) -> None:
        self.answer = answer

    def complete_json(self, **kwargs):
        return SimpleNamespace(
            data=self.answer,
            usage=SimpleNamespace(provider="test", model="fake"),
        )


def _facts(files: dict[str, str], services: list[ServiceCandidate]) -> Facts:
    snapshot = Snapshot(
        files=files,
        kinds={
            path: Kind.DOCKERFILE if path.endswith("Dockerfile") else Kind.APP_CONFIG
            for path in files
        },
        hashes={},
    )
    return Facts(
        snapshot=snapshot,
        repo_name="fixture",
        services={svc.root: svc for svc in services},
    )


def test_duplicate_name_suffix_does_not_collide_with_existing_name() -> None:
    facts = _facts(
        {},
        [
            ServiceCandidate(root="one", name="api", service_type=ServiceType.API),
            ServiceCandidate(root="two", name="api", service_type=ServiceType.API),
            ServiceCandidate(root="three", name="api-2", service_type=ServiceType.API),
        ],
    )

    names = [svc.name for svc in _resolve_services(facts)]

    assert names == ["api", "api-2", "api-3"]  # candidates are returned in root order
    assert len(names) == len(set(names))


def test_resolver_rejects_evidence_file_shown_only_for_another_service() -> None:
    services = [
        ServiceCandidate(root="service-a", name="a", dockerfile="service-a/Dockerfile"),
        ServiceCandidate(root="service-b", name="b", dockerfile="service-b/Dockerfile"),
    ]
    facts = _facts(
        {
            "service-a/Dockerfile": "FROM python:3.12\nCMD python app.py\n",
            "service-b/Dockerfile": "FROM node:22\nEXPOSE 8080\n",
        },
        services,
    )
    answer = AmbiguityAnswer(
        services=[
            ServiceAnswer(
                path="service-a",
                kind="http",
                port=8080,
                evidence_file="service-b/Dockerfile",
            )
        ]
    )

    result = resolve_with_llm(facts, _FakeLLM(answer))

    assert result["answers_applied"] == 0
    assert services[0].service_type is None
    assert services[0].port is None


def test_port_evidence_requires_a_port_directive_not_an_unrelated_number() -> None:
    assert _port_is_evidenced("EXPOSE 8080/tcp", 8080)
    assert _port_is_evidenced("PORT=8080", 8080)
    assert _port_is_evidenced("app.listen(8080)", 8080)
    assert _port_is_evidenced("server:\n  port: 8080", 8080)

    assert not _port_is_evidenced("const version = 8080;", 8080)
    assert not _port_is_evidenced("# example port: 8080", 8080)
    assert not _port_is_evidenced('print("8080")', 8080)


def test_resolver_does_not_apply_port_found_only_as_an_unrelated_number() -> None:
    svc = ServiceCandidate(
        root=".",
        name="api",
        service_type=ServiceType.API,
        dockerfile="Dockerfile",
    )
    facts = _facts({"Dockerfile": "FROM python:3.12\n# old example used 8080\n"}, [svc])
    answer = AmbiguityAnswer(
        services=[
            ServiceAnswer(
                path=".",
                kind="http",
                port=8080,
                evidence_file="Dockerfile",
            )
        ]
    )

    result = resolve_with_llm(facts, _FakeLLM(answer))

    assert result["answers_applied"] == 0
    assert svc.port is None


def test_port_evidence_rejects_unbound_port_variable() -> None:
    assert not _port_is_evidenced("const port = 8080;", 8080)
    assert not _port_is_evidenced("port = 8080  # used for metrics only", 8080)


def test_resolver_does_not_use_port_evidence_beyond_prompt_excerpt() -> None:
    svc = ServiceCandidate(
        root=".",
        name="api",
        service_type=ServiceType.API,
        dockerfile="Dockerfile",
    )
    # EXPOSE exists in the full file but falls outside the first 3,000 chars
    # actually supplied to the model.
    dockerfile = ("#" + " filler" * 500) + "\nEXPOSE 8080\n"
    facts = _facts({"Dockerfile": dockerfile}, [svc])
    answer = AmbiguityAnswer(
        services=[
            ServiceAnswer(
                path=".",
                kind="http",
                port=8080,
                evidence_file="Dockerfile",
            )
        ]
    )

    result = resolve_with_llm(facts, _FakeLLM(answer))

    assert result["answers_applied"] == 0
    assert svc.port is None
