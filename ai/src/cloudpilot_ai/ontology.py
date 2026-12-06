"""Shared vocabulary between the analyzer and the evaluation harness.

Two things live here because both the runtime package and ``eval/`` need them and they used
to be re-implemented inside evaluation scripts:

1. **Service-type normalization.** The analyzer's internal ``ServiceType`` (``api``, ``web``,
   ``worker``...) is not the benchmark label vocabulary (``http``, ``static_site``,
   ``worker``...). ``to_benchmark_service_type`` is the single, tested mapping.
2. **Port semantics.** ``DetectedService.port`` is a single integer, but the repository
   evidence behind it can mean different things (an application fallback, an
   environment-configured value, a Dockerfile ``EXPOSE``, a Compose container target, a
   published host port...). They are not interchangeable. ``PortKind`` names them and
   ``classify_port_source`` maps the analyzer's existing free-text ``port_source`` onto them
   without changing any detector or contract field.

Nothing here reads benchmark gold labels or influences a runtime decision about calling an LLM.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from cloudpilot_ai.contracts import ServiceType

# ───────────────────────── service-type normalization ─────────────────────────
#: Benchmark labels the normalization can emit for known analyzer types.
BENCHMARK_SERVICE_TYPES: frozenset[str] = frozenset(
    {"http", "static_site", "worker", "cron", "database", "other"}
)


def to_benchmark_service_type(
    service_type: ServiceType | str | None,
    *,
    static_site: bool = False,
    strict: bool = False,
) -> str | None:
    """Map an internal service type (plus its static-site flag) to a benchmark label.

    ``api`` -> ``http``; ``web`` -> ``static_site`` when ``static_site`` else ``http``;
    ``worker`` -> ``worker``. ``cron``, ``database`` and ``other`` keep their value. ``None``
    stays ``None`` (no service found). An unrecognized value is returned unchanged for
    backward compatibility with the historical evaluation script, or raises ``ValueError``
    when ``strict`` is true.
    """
    if service_type is None:
        return None
    value = service_type.value if isinstance(service_type, ServiceType) else str(service_type)
    if value == ServiceType.WORKER.value:
        return "worker"
    if value == ServiceType.API.value:
        return "http"
    if value == ServiceType.WEB.value:
        return "static_site" if static_site else "http"
    if value in {ServiceType.CRON.value, ServiceType.DATABASE.value, ServiceType.OTHER.value}:
        return value
    if strict:
        raise ValueError(f"unknown service type {value!r}")
    return value


def benchmark_type_of_detected_service(service: Mapping[str, object] | None) -> str | None:
    """Normalize a serialized ``DetectedService`` dict (``model_dump(mode="json")``)."""
    if service is None:
        return None
    metadata = service.get("metadata") or {}
    static = bool(metadata.get("static_site")) if isinstance(metadata, Mapping) else False
    raw = service.get("service_type")
    return to_benchmark_service_type(
        raw if isinstance(raw, (ServiceType, str)) or raw is None else str(raw),
        static_site=static,
    )


# ───────────────────────── port semantics ─────────────────────────
class PortKind(StrEnum):
    """What a port number *means*. Distinct kinds must never be treated as equal evidence."""

    APPLICATION_FALLBACK = "application_fallback"  # `process.env.PORT || 3000` style default
    ENV_CONFIGURED = "env_configured"  # value in .env / .env.example
    ENV_OVERRIDE = "env_override"  # a runtime environment variable that overrides a default
    APP_CONFIG = "app_config"  # framework config file, e.g. server.port in application.yml
    CONTAINER_LISTENER = "container_listener"  # bind flag in the container start command
    DOCKERFILE_EXPOSE = "dockerfile_expose"  # EXPOSE: documentation, not proof of a listener
    COMPOSE_CONTAINER_TARGET = "compose_container_target"  # container side of a Compose mapping
    COMPOSE_PUBLISHED_HOST = "compose_published_host"  # host side of a Compose mapping
    FRAMEWORK_DEFAULT = "framework_default"  # documented default of the framework
    USER_ANSWER = "user_answer"  # supplied by the person, not inferred
    LLM_SUGGESTION = "llm_suggestion"  # proposed by a model and directive-verified
    UNKNOWN = "unknown"


def classify_port_source(source: str | None) -> PortKind:
    """Map the analyzer's free-text ``port_source`` to a :class:`PortKind`.

    The strings are produced in ``analysis/detect_infra.py``, ``detect_lang.py``,
    ``assemble.py`` and ``ambiguity.py``. Compose ports are always the *container target*
    side: ``_compose_ports`` keeps the right-hand side of ``HOST:CONTAINER``.
    """
    if not source:
        return PortKind.UNKNOWN
    text = source.strip().lower()
    if text.startswith("answered by the user"):
        return PortKind.USER_ANSWER
    if text.startswith("suggested by "):
        return PortKind.LLM_SUGGESTION
    if text.startswith("expose in "):
        return PortKind.DOCKERFILE_EXPOSE
    if text.startswith("cmd in ") or text == "start script":
        return PortKind.CONTAINER_LISTENER
    if text.startswith("ports in "):
        return PortKind.COMPOSE_CONTAINER_TARGET
    if text.startswith("port in "):
        return PortKind.ENV_CONFIGURED
    if text.startswith("server.port in "):
        return PortKind.APP_CONFIG
    if text.startswith("listen call in "):
        return PortKind.APPLICATION_FALLBACK
    if text.endswith(" default"):
        return PortKind.FRAMEWORK_DEFAULT
    return PortKind.UNKNOWN


#: Kinds that can be the port an application actually binds inside its container.
LISTENER_CANDIDATE_KINDS: frozenset[PortKind] = frozenset(
    {
        PortKind.APPLICATION_FALLBACK,
        PortKind.ENV_CONFIGURED,
        PortKind.ENV_OVERRIDE,
        PortKind.APP_CONFIG,
        PortKind.CONTAINER_LISTENER,
        PortKind.FRAMEWORK_DEFAULT,
        PortKind.USER_ANSWER,
    }
)


def port_kinds_are_comparable(a: PortKind, b: PortKind) -> bool:
    """Two port values may only be compared as the *same quantity* when their kinds match.

    Example: Delivery Plus ``.env.example`` says 3009 for delivery-service (ENV_CONFIGURED)
    while the application fallback in source is 3008 (APPLICATION_FALLBACK). The numbers differ
    because the quantities differ, not because one is wrong.
    """
    return a is b and a is not PortKind.UNKNOWN


# ───────────────────────── epistemic provenance & protocol ontology ─────────────────────────
class EpistemicStatus(StrEnum):
    """Distinguishes verified facts from inferences, conflicts, and runtime unknowns."""

    FACT_DIRECT = "fact_direct"
    FACT_STATIC_INFERRED = "fact_static_inferred"
    TOOL_VALIDATED = "tool_validated"
    EVIDENCE_SUPPORTED_UNVERIFIED = "evidence_supported_unverified"
    LLM_INFERRED = "llm_inferred"
    CONFLICTING = "conflicting"
    REQUIRES_RUNTIME_VALIDATION = "requires_runtime_validation"
    REQUIRES_CLOUD_ACCESS = "requires_cloud_access"
    UNCERTAIN = "uncertain"
    UNSUPPORTED = "unsupported"


class ProtocolKind(StrEnum):
    HTTP = "http"
    HTTPS = "https"
    GRPC = "grpc"
    WS = "ws"
    WSS = "wss"
    TCP = "tcp"
    UDP = "udp"
    POSTGRES = "postgres"
    MYSQL = "mysql"
    REDIS = "redis"
    MONGODB = "mongodb"
    AMQP = "amqp"
    KAFKA = "kafka"
    UNKNOWN = "unknown"


class PortCategory(StrEnum):
    APP_LISTENER = "app_listener"
    CONTAINER_TARGET = "container_target"
    HOST_PUBLISHED = "host_published"
    SERVICE_PORT = "service_port"
    TARGET_PORT = "target_port"
    LB_LISTENER = "lb_listener"
    DOCKERFILE_EXPOSE = "dockerfile_expose"
    OUTBOUND_CLIENT = "outbound_client"
    UNKNOWN = "unknown"
