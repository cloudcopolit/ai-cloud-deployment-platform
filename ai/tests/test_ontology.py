"""Service-type normalization and port-semantics contract (cloudpilot_ai.ontology)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from cloudpilot_ai.contracts import ServiceType
from cloudpilot_ai.ontology import (
    PortKind,
    benchmark_type_of_detected_service,
    classify_port_source,
    port_kinds_are_comparable,
    to_benchmark_service_type,
)

from tests.test_analysis_golden import analyze

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("service_type", "static_site", "expected"),
    [
        (ServiceType.API, False, "http"),
        (ServiceType.API, True, "http"),  # historical rule: api ignores the static flag
        (ServiceType.WEB, False, "http"),
        (ServiceType.WEB, True, "static_site"),
        (ServiceType.WORKER, False, "worker"),
        (ServiceType.WORKER, True, "worker"),
        (ServiceType.CRON, False, "cron"),
        (ServiceType.DATABASE, False, "database"),
        (ServiceType.OTHER, False, "other"),
        (None, False, None),
        ("api", False, "http"),  # string values from serialized reports
        ("web", True, "static_site"),
    ],
)
def test_every_supported_mapping(service_type, static_site, expected) -> None:
    assert to_benchmark_service_type(service_type, static_site=static_site) == expected


def test_unknown_values_pass_through_unless_strict() -> None:
    assert to_benchmark_service_type("lambda") == "lambda"  # backward compatible
    with pytest.raises(ValueError, match="unknown service type"):
        to_benchmark_service_type("lambda", strict=True)


def test_every_internal_service_type_has_a_defined_mapping() -> None:
    for member in ServiceType:
        assert to_benchmark_service_type(member, strict=True) is not None


def test_serialized_service_normalization_reads_static_flag_from_metadata() -> None:
    assert benchmark_type_of_detected_service(None) is None
    assert (
        benchmark_type_of_detected_service(
            {"service_type": "web", "metadata": {"static_site": True}}
        )
        == "static_site"
    )
    assert (
        benchmark_type_of_detected_service(
            {"service_type": "web", "metadata": {"static_site": False}}
        )
        == "http"
    )
    assert benchmark_type_of_detected_service({"service_type": "worker"}) == "worker"


def test_shared_mapping_matches_the_historical_pilot_function() -> None:
    """eval/run_v2_pilot.py keeps its own copy (it produced frozen results). Parity check."""
    source = (ROOT / "eval" / "run_v2_pilot.py").read_text()
    tree = ast.parse(source)
    wanted = {"normalized_service_type", "enum_value"}
    funcs: list[ast.stmt] = [
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted
    ]
    assert {f.name for f in funcs if isinstance(f, ast.FunctionDef)} == wanted
    namespace: dict[str, object] = {"Any": object}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "pilot", "exec"), namespace)  # noqa: S102
    legacy = namespace["normalized_service_type"]
    assert callable(legacy)
    for raw in ("api", "web", "worker", "cron", "database", "other", "weird"):
        for static in (False, True):
            service = {"service_type": raw, "metadata": {"static_site": static}}
            assert legacy(service) == benchmark_type_of_detected_service(service), (raw, static)
    assert legacy(None) is None


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        ("EXPOSE in Dockerfile", PortKind.DOCKERFILE_EXPOSE),
        ("CMD in svc/Dockerfile", PortKind.CONTAINER_LISTENER),
        ("start script", PortKind.CONTAINER_LISTENER),
        ("ports in docker-compose.yml", PortKind.COMPOSE_CONTAINER_TARGET),
        ("PORT in services/a/.env.example", PortKind.ENV_CONFIGURED),
        ("server.port in src/main/resources/application.properties", PortKind.APP_CONFIG),
        ("listen call in src/main.ts", PortKind.APPLICATION_FALLBACK),
        ("Spring Boot default", PortKind.FRAMEWORK_DEFAULT),
        ("answered by the user", PortKind.USER_ANSWER),
        ("suggested by groq/x from Dockerfile", PortKind.LLM_SUGGESTION),
        ("something new", PortKind.UNKNOWN),
        (None, PortKind.UNKNOWN),
        ("", PortKind.UNKNOWN),
    ],
)
def test_port_source_classification(source, kind) -> None:
    assert classify_port_source(source) is kind


def test_different_port_kinds_are_never_comparable() -> None:
    assert port_kinds_are_comparable(PortKind.ENV_CONFIGURED, PortKind.ENV_CONFIGURED)
    assert not port_kinds_are_comparable(PortKind.ENV_CONFIGURED, PortKind.APPLICATION_FALLBACK)
    assert not port_kinds_are_comparable(PortKind.UNKNOWN, PortKind.UNKNOWN)
    assert not port_kinds_are_comparable(
        PortKind.DOCKERFILE_EXPOSE, PortKind.COMPOSE_PUBLISHED_HOST
    )


def test_delivery_plus_style_env_vs_fallback_discrepancy_is_represented() -> None:
    """.env.example says 3009; the application fallback says 3008 (Delivery Plus delivery-service).

    The report carries ONE integer (the env-configured value wins on confidence) and names its
    kind, so a consumer can tell it is NOT the application fallback.
    """
    files = {
        "package.json": '{"name":"delivery","scripts":{"start:prod":"node dist/main"},'
        '"dependencies":{"@nestjs/core":"11.0.0"}}',
        "src/main.ts": "await app.listen(process.env.PORT ?? 3008);\n",
        ".env.example": "PORT=3009\n",
    }
    svc = analyze(files).services[0]
    assert svc.port == 3009
    assert svc.metadata["port_source"] == "PORT in .env.example"
    assert svc.metadata["port_kind"] == PortKind.ENV_CONFIGURED.value
    assert svc.metadata["port_kind"] != PortKind.APPLICATION_FALLBACK.value


def test_port_kind_is_absent_when_no_port_is_known() -> None:
    files = {
        "Worker/Worker.csproj": '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
        "<OutputType>Exe</OutputType></PropertyGroup></Project>",
        "Worker/Dockerfile": "FROM mcr.microsoft.com/dotnet/runtime:7.0\n"
        'ENTRYPOINT ["dotnet", "Worker.dll"]\n',
    }
    svc = analyze(files).services[0]
    assert svc.port is None
    assert svc.metadata["port_kind"] is None
