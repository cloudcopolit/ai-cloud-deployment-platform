"""CloudPilot AI contracts (v1.2) - Pydantic v2, Python 3.12.

v1.2 (additive, 2026-12-17): ArchitecturePlan.topology (multi-service routing, multi-server
scaling, Nginx reverse proxy) and ArchitecturePlan.deployment_safety (zero-downtime rolling /
blue-green / Nginx reload updates, health checks, rollback, DB migration safety), plus EC2 and
NGINX ComponentTypes. Plans written as v1.0/v1.1 still validate.
v1.1 (additive, 2026-10-25): AnalysisReport.recommendation, more DataStore engines
(queues, search, caches), Usage. Reports written as v1.0 still validate.

Shared by the backend and the AI layer. One definition, two consumers.
Explained in ai-contracts.md. Verified by the contract tests and self-check
(`python ai_contracts.py`).

Rules encoded here:
- strict: unknown fields rejected, assignment validated
- every detection carries evidence metadata + confidence; source excerpts are not part of reports
- NO secret values anywhere (env var NAMES only)
- an AgentResult is exactly one of result / error
- ArchitecturePlan.requires_human_approval is Literal[True]: an LLM cannot output False
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SCHEMA_VERSION = "1.2"


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        validate_assignment=True,
        str_strip_whitespace=True,
    )


Confidence = Annotated[float, Field(ge=0.0, le=1.0)]
ShortStr = Annotated[str, StringConstraints(max_length=255)]
Sha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
Region = Annotated[str, StringConstraints(pattern=r"^[a-z]{2}(-[a-z]+)+-\d$")]


# ───────────────────────── enums ─────────────────────────
class Severity(StrEnum):
    BLOCKER = "BLOCKER"
    WARNING = "WARNING"
    INFO = "INFO"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"


class ErrorCode(StrEnum):
    REPOSITORY_NOT_FOUND = "REPOSITORY_NOT_FOUND"
    GITHUB_UNAUTHORIZED = "GITHUB_UNAUTHORIZED"
    GITHUB_RATE_LIMITED = "GITHUB_RATE_LIMITED"
    REPOSITORY_TOO_LARGE = "REPOSITORY_TOO_LARGE"
    UNSUPPORTED_STACK = "UNSUPPORTED_STACK"
    REQUIRED_INFO_MISSING = "REQUIRED_INFO_MISSING"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_INVALID_OUTPUT = "LLM_INVALID_OUTPUT"
    SCHEMA_VALIDATION_FAILED = "SCHEMA_VALIDATION_FAILED"
    AWS_DISCOVERY_FAILED = "AWS_DISCOVERY_FAILED"
    STAGE_TIMEOUT = "STAGE_TIMEOUT"
    JOB_TIMEOUT = "JOB_TIMEOUT"
    JOB_CANCELLED = "JOB_CANCELLED"  # v1.1
    PERSISTENCE_FAILED = "PERSISTENCE_FAILED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class Stage(StrEnum):
    FETCH_REPOSITORY = "FETCH_REPOSITORY"
    ANALYZE = "ANALYZE"
    DISCOVER_INFRA = "DISCOVER_INFRA"
    VALIDATE_REPORT = "VALIDATE_REPORT"
    EVALUATE = "EVALUATE"
    ARCHITECT = "ARCHITECT"
    VALIDATE_PLAN = "VALIDATE_PLAN"
    PERSIST = "PERSIST"


class ServiceType(StrEnum):
    API = "api"
    WEB = "web"
    WORKER = "worker"
    CRON = "cron"
    DATABASE = "database"
    OTHER = "other"


class ComponentType(StrEnum):
    ECS_SERVICE = "ecs_service"
    EC2 = "ec2"
    NGINX = "nginx"
    LAMBDA = "lambda"
    ALB = "alb"
    RDS = "rds"
    ELASTICACHE = "elasticache"
    S3 = "s3"
    EFS = "efs"
    CLOUDFRONT = "cloudfront"
    ECR = "ecr"
    SECRETS_MANAGER = "secrets_manager"
    VPC = "vpc"
    ROUTE53 = "route53"
    CLOUDWATCH = "cloudwatch"
    SQS = "sqs"
    OTHER = "other"


class TopologyPattern(StrEnum):
    SINGLE_SERVER_NGINX = "single_server_nginx"
    MULTI_INSTANCE_HA = "multi_instance_ha"
    MULTI_SERVICE_ALB = "multi_service_alb"
    SERVERLESS = "serverless"
    STATIC_CDN = "static_cdn"


class RolloutStrategy(StrEnum):
    ROLLING = "rolling"
    BLUE_GREEN = "blue_green"
    CANARY = "canary"
    NGINX_RELOAD = "nginx_reload"
    IMMUTABLE_STATIC = "immutable_static"
    RECREATE = "recreate"


class Impact(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


# ───────────────────────── errors ─────────────────────────
class ErrorInfo(Strict):
    code: ErrorCode
    message: Annotated[str, StringConstraints(max_length=500)]  # safe to show and to log
    stage: Stage | None = None
    retryable: bool = False
    details: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict
    )  # scalars only
    correlation_id: str | None = None


T = TypeVar("T", bound=BaseModel)


class AgentResult(Strict, Generic[T]):
    """Exactly one of result / error."""

    ok: bool
    result: T | None = None
    error: ErrorInfo | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> AgentResult[T]:
        if self.ok and (self.result is None or self.error is not None):
            raise ValueError("ok=True requires result and no error")
        if not self.ok and (self.error is None or self.result is not None):
            raise ValueError("ok=False requires error and no result")
        return self


# ───────────────────────── evidence ─────────────────────────
class Evidence(Strict):
    file_path: Annotated[str, StringConstraints(max_length=1024)]
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    detector: ShortStr
    content_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

    @model_validator(mode="after")
    def _lines(self) -> Evidence:
        if self.line_start and self.line_end and self.line_end < self.line_start:
            raise ValueError("line_end < line_start")
        return self


class Detection(Strict):
    confidence: Confidence
    evidence: Annotated[list[Evidence], Field(max_length=10)] = Field(default_factory=list)


# ───────────────────────── request ─────────────────────────
class RepositoryRef(Strict):
    owner: ShortStr
    name: ShortStr
    branch: ShortStr
    commit_sha: Sha


class AnalysisRequest(Strict):
    """Orchestrator -> Analysis Agent. Never contains tokens: only opaque refs resolved inside the
    Communication Module.
    """

    job_id: UUID
    correlation_id: str
    repository: RepositoryRef
    github_installation_ref: str  # opaque
    sub_path: str | None = None
    user_answers: dict[str, str] = Field(default_factory=dict)  # answers to earlier missing_info
    limits_max_files: int = Field(default=2000, ge=1)
    limits_max_bytes: int = Field(default=20_000_000, ge=1)


# ───────────────────────── AnalysisReport ─────────────────────────
class Language(Detection):
    name: ShortStr
    version: ShortStr | None = None
    share_percent: float | None = Field(default=None, ge=0, le=100)


class Framework(Detection):
    name: ShortStr
    version: ShortStr | None = None
    kind: Literal["backend", "frontend", "fullstack", "worker", "test", "other"] = "other"


class DetectedService(Detection):
    name: ShortStr
    service_type: ServiceType
    language: ShortStr | None = None
    framework: ShortStr | None = None
    path: Annotated[str, StringConstraints(max_length=1024)] = "."
    port: int | None = Field(default=None, ge=1, le=65535)
    has_dockerfile: bool = False
    health_endpoint: ShortStr | None = None
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class Dependency(Strict):
    ecosystem: Literal[
        "pypi", "npm", "maven", "gradle", "go", "cargo", "nuget", "rubygems", "composer", "other"
    ]
    name: ShortStr
    version_spec: ShortStr | None = None
    dev_only: bool = False
    manifest_path: Annotated[str, StringConstraints(max_length=1024)]


class ConfigFile(Detection):
    path: Annotated[str, StringConstraints(max_length=1024)]
    kind: Literal[
        "dockerfile", "compose", "ci", "terraform", "env_example", "k8s", "build", "other"
    ]


class EntryPoint(Detection):
    path: Annotated[str, StringConstraints(max_length=1024)]
    command: ShortStr | None = None  # recorded, NEVER executed


class DataStore(Detection):
    engine: Literal[
        "postgresql",
        "mysql",
        "mariadb",
        "mongodb",
        "redis",
        "memcached",
        "sqlite",
        "dynamodb",
        "cassandra",
        "elasticsearch",
        "kafka",
        "rabbitmq",
        "nats",
        "s3",
        "minio",
        "sqs",
        "other",
    ]
    inferred_from: ShortStr


class EnvVar(Strict):
    name: Annotated[
        str, StringConstraints(pattern=r"^[A-Z_][A-Z0-9_]*$", max_length=128)
    ]  # NAME only, never a value
    required: bool = True
    referenced_in: ShortStr | None = None


class Finding(Strict):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=64)]
    severity: Severity
    message: Annotated[str, StringConstraints(max_length=500)]
    evidence: Annotated[list[Evidence], Field(max_length=10)] = Field(default_factory=list)
    suggested_action: Annotated[str, StringConstraints(max_length=500)] | None = None


class MissingInfo(Strict):
    key: ShortStr
    question: Annotated[str, StringConstraints(max_length=500)]
    required: bool = True


class UnsupportedTechnology(Strict):
    name: ShortStr
    reason: Annotated[str, StringConstraints(max_length=500)]


class DeploymentRecommendation(Strict):
    """How this repository should be deployed, and whether CloudPilot can automate it."""

    method: Literal["container", "static_site", "serverless", "unsupported"]
    reasoning: Annotated[str, StringConstraints(max_length=1000)]
    services: list[ShortStr] = Field(default_factory=list)  # DetectedService names it covers
    automated_by_cloudpilot: bool
    confidence: Confidence


class Usage(Strict):
    """Model usage of one agent run. Never contains prompts or outputs."""

    provider: ShortStr | None = None
    model: ShortStr | None = None
    calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)  # None = no price configured (unknown)
    latency_ms: int = Field(default=0, ge=0)
    mocked: bool = False  # True when no real provider was configured


class AnalysisMeta(Strict):
    analyzer_version: ShortStr
    files_scanned: int = Field(ge=0)
    files_skipped: int = Field(ge=0)
    skip_reasons: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False
    duration_ms: int = Field(ge=0)
    model: ShortStr | None = None


class AnalysisReport(Strict):
    schema_version: Literal["1.0", "1.1"] = "1.1"
    repository: RepositoryRef
    summary: Annotated[str, StringConstraints(max_length=1000)]
    languages: Annotated[list[Language], Field(max_length=50)] = Field(default_factory=list)
    frameworks: Annotated[list[Framework], Field(max_length=100)] = Field(default_factory=list)
    services: Annotated[list[DetectedService], Field(max_length=50)] = Field(default_factory=list)
    dependencies: Annotated[list[Dependency], Field(max_length=2000)] = Field(default_factory=list)
    config_files: Annotated[list[ConfigFile], Field(max_length=200)] = Field(default_factory=list)
    entry_points: Annotated[list[EntryPoint], Field(max_length=100)] = Field(default_factory=list)
    data_stores: Annotated[list[DataStore], Field(max_length=50)] = Field(default_factory=list)
    env_vars: Annotated[list[EnvVar], Field(max_length=500)] = Field(default_factory=list)
    blockers: Annotated[list[Finding], Field(max_length=100)] = Field(default_factory=list)
    warnings: Annotated[list[Finding], Field(max_length=200)] = Field(default_factory=list)
    missing_info: Annotated[list[MissingInfo], Field(max_length=50)] = Field(default_factory=list)
    unsupported: Annotated[list[UnsupportedTechnology], Field(max_length=50)] = Field(
        default_factory=list
    )
    recommendation: DeploymentRecommendation | None = None  # v1.1
    overall_confidence: Confidence
    meta: AnalysisMeta

    @model_validator(mode="after")
    def _severity_buckets(self) -> AnalysisReport:
        if any(b.severity != Severity.BLOCKER for b in self.blockers):
            raise ValueError("blockers[] may only contain severity=BLOCKER")
        if any(w.severity == Severity.BLOCKER for w in self.warnings):
            raise ValueError("warnings[] must not contain severity=BLOCKER")
        return self

    @property
    def is_deployable(self) -> bool:
        """Orchestrator gate: no blockers, no unsupported tech, no REQUIRED info missing."""
        return not (self.blockers or self.unsupported or any(m.required for m in self.missing_info))


# ───────────────────────── ArchitecturePlan ─────────────────────────
class Component(Strict):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
    type: ComponentType
    serves_service: ShortStr | None = None
    config: dict[str, str | int | float | bool | list[str] | None] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    rationale: Annotated[
        str, StringConstraints(min_length=1, max_length=500)
    ]  # every component must justify itself


class Assumption(Strict):
    statement: Annotated[str, StringConstraints(max_length=500)]
    impact: Impact
    confirmed_by_user: bool = False


class SecurityDesign(Strict):
    network_isolation: Annotated[str, StringConstraints(max_length=500)]
    encryption_at_rest: bool
    encryption_in_transit: bool
    secrets_strategy: Annotated[str, StringConstraints(max_length=500)]
    least_privilege_notes: Annotated[str, StringConstraints(max_length=1000)] | None = None
    public_endpoints: list[ShortStr] = Field(default_factory=list)


class PriceRateEvidence(Strict):
    region: str
    sku: str
    rate_code: str
    unit: str
    pricing_as_of: str
    source_url: str
    usd_per_unit: float = Field(ge=0, allow_inf_nan=False)
    upper_quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    snapshot_sha256: str | None = None


class CostEvidence(Strict):
    status: Literal["verified", "unknown"]
    design_chunk_id: str | None = None
    rates: list[PriceRateEvidence] = Field(default_factory=list)
    formula: str
    missing_inputs: list[str] = Field(default_factory=list)


class CostLine(Strict):
    component_id: str
    monthly_usd: float = Field(ge=0)
    basis: Annotated[str, StringConstraints(max_length=300)]
    pricing_source: Literal["price_table", "fallback", "fallback_baseline"] = "price_table"
    grounding: CostEvidence | None = None


class WorkloadProfile(Strict):
    """Workload parameters collected before Phase 2 to drive sizing, HA, and regional pricing."""

    expected_users: int = Field(default=1000, ge=1)
    peak_to_avg_ratio: float = Field(default=3.0, ge=1.0, le=100.0)
    region: Region = "us-east-1"
    monthly_data_growth_gb: float = Field(default=5.0, ge=0.0)
    availability_target: float = Field(default=99.9, ge=90.0, le=99.999)
    avg_requests_per_user_per_day: int = Field(default=10, ge=1)


class CostEstimate(Strict):
    currency: Literal["USD"] = "USD"
    monthly_total: float = Field(ge=0)
    lines: Annotated[list[CostLine], Field(max_length=200)] = Field(default_factory=list)
    pricing_as_of: str  # ISO date
    confidence: Confidence
    total_is_partial: bool = False

    @model_validator(mode="after")
    def _sum(self) -> CostEstimate:
        if abs(sum(line.monthly_usd for line in self.lines) - self.monthly_total) > 0.01:
            raise ValueError("monthly_total must equal the sum of lines")
        return self


class IngressRoute(Strict):
    """How external traffic reaches each service (ALB listener rule or Nginx location/server)."""

    priority: int = Field(ge=1, le=50000)
    match_type: Literal["path", "host", "host_and_path", "default"]
    host: ShortStr | None = None
    path_pattern: ShortStr = "/*"
    target_component_id: str
    target_port: int = Field(ge=1, le=65535)
    health_check_path: ShortStr = "/"
    strip_prefix: bool = False


class ServiceLink(Strict):
    """Internal service-to-service communication & network isolation."""

    source_component_id: str
    target_component_id: str
    protocol: Literal["http", "https", "grpc", "tcp", "sqs", "redis", "postgres", "mysql"]
    port: int | None = Field(default=None, ge=1, le=65535)
    discovery: Literal[
        "ecs_service_connect",
        "cloud_map_dns",
        "internal_alb",
        "localhost_upstream",
        "managed_endpoint",
        "queue",
    ]
    isolation_note: Annotated[str, StringConstraints(max_length=300)]


class ScalingSpec(Strict):
    """Multi-server / horizontal scaling & statelessness contract for a compute component."""

    component_id: str
    min_instances: int = Field(ge=1, le=1000)
    desired_instances: int = Field(ge=1, le=1000)
    max_instances: int = Field(ge=1, le=1000)
    availability_zones: int = Field(default=2, ge=1, le=6)
    placement_strategy: Literal[
        "spread_across_az",
        "auto_scaling_group",
        "single_host",
    ]
    scaling_metric: Literal[
        "cpu_utilization",
        "memory_utilization",
        "alb_request_count",
        "sqs_queue_depth",
        "none",
    ] = "cpu_utilization"
    target_value: float | None = Field(default=70.0, gt=0)
    scale_out_cooldown_sec: int = Field(default=60, ge=0, le=3600)
    scale_in_cooldown_sec: int = Field(default=300, ge=0, le=3600)
    stateless_required: bool = True
    session_state_store: Literal[
        "none_stateless",
        "redis_elasticache",
        "rds",
        "alb_sticky_sessions",
    ] = "none_stateless"
    shared_storage_note: Annotated[str, StringConstraints(max_length=400)] | None = None

    @model_validator(mode="after")
    def _bounds(self) -> ScalingSpec:
        if not (self.min_instances <= self.desired_instances <= self.max_instances):
            raise ValueError("must satisfy min_instances <= desired_instances <= max_instances")
        return self


class NginxUpstream(Strict):
    """Upstream pool managed by Nginx (local blue/green ports or multiple backend servers)."""

    name: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
    target_component_id: str
    backends: Annotated[list[ShortStr], Field(min_length=1, max_length=20)]
    load_balancing: Literal["round_robin", "least_conn", "ip_hash"] = "least_conn"
    max_fails: int = Field(default=3, ge=1, le=20)
    fail_timeout_sec: int = Field(default=30, ge=1, le=300)


class NginxProxySpec(Strict):
    """Reverse-proxy details when an app runs on a server (EC2/VM) or SPA container behind Nginx."""

    mode: Literal[
        "single_server_reverse_proxy",
        "multi_backend_load_balancer",
        "spa_container_proxy",
    ]
    listen_ports: Annotated[list[int], Field(min_length=1, max_length=4)] = Field(
        default_factory=lambda: [80, 443]
    )
    tls_termination: Literal["lets_encrypt_certbot", "acm_via_alb", "self_signed_dev", "none"]
    http_to_https_redirect: bool = True
    gzip_enabled: bool = True
    client_max_body_size: ShortStr = "10m"
    proxy_read_timeout_sec: int = Field(default=60, ge=5, le=600)
    static_asset_root: ShortStr | None = None
    upstreams: Annotated[list[NginxUpstream], Field(min_length=1, max_length=20)]
    zero_downtime_reload_cmd: ShortStr = "nginx -t && nginx -s reload"


class TopologyDesign(Strict):
    """Explicit runtime topology covering multi-service, multi-server, and reverse-proxy setups."""

    pattern: TopologyPattern
    summary: Annotated[str, StringConstraints(max_length=500)]
    multi_service: bool
    multi_server: bool
    ingress_routes: Annotated[list[IngressRoute], Field(max_length=50)] = Field(
        default_factory=list
    )
    service_links: Annotated[list[ServiceLink], Field(max_length=100)] = Field(default_factory=list)
    scaling: Annotated[list[ScalingSpec], Field(max_length=50)] = Field(default_factory=list)
    reverse_proxy: NginxProxySpec | None = None


class HealthCheckSpec(Strict):
    """Readiness/liveness probe gating traffic shift during deployments."""

    component_id: str
    protocol: Literal["HTTP", "HTTPS", "TCP"] = "HTTP"
    path: ShortStr | None = "/health"
    port: int = Field(ge=1, le=65535)
    interval_sec: int = Field(default=30, ge=5, le=300)
    timeout_sec: int = Field(default=5, ge=2, le=120)
    healthy_threshold: int = Field(default=2, ge=2, le=10)
    unhealthy_threshold: int = Field(default=3, ge=2, le=10)
    startup_grace_period_sec: int = Field(default=60, ge=0, le=600)

    @model_validator(mode="after")
    def _timing(self) -> HealthCheckSpec:
        if self.timeout_sec >= self.interval_sec:
            raise ValueError("timeout_sec must be strictly less than interval_sec")
        if self.protocol in {"HTTP", "HTTPS"} and (not self.path or not self.path.startswith("/")):
            raise ValueError("HTTP/HTTPS health checks require a path starting with '/'")
        return self


class RollbackSpec(Strict):
    """How a failed update automatically recovers without manual intervention."""

    automatic_rollback: bool = True
    mechanism: Literal[
        "ecs_circuit_breaker",
        "alb_target_group_revert",
        "nginx_upstream_revert",
        "lambda_alias_revert",
        "manual",
    ]
    failure_triggers: Annotated[list[ShortStr], Field(min_length=1, max_length=10)]
    max_rollback_time_sec: int = Field(default=180, ge=10, le=3600)


class DeploymentSafetyDesign(Strict):
    """Zero-downtime rollout, graceful draining, automatic rollback, and DB migration safety."""

    zero_downtime_capable: bool
    rollout_strategy: RolloutStrategy
    minimum_healthy_percent: int = Field(default=100, ge=0, le=100)
    maximum_percent: int = Field(default=200, ge=100, le=400)
    deregistration_delay_sec: int = Field(default=30, ge=0, le=3600)
    graceful_shutdown_timeout_sec: int = Field(default=30, ge=5, le=300)
    health_checks: Annotated[list[HealthCheckSpec], Field(max_length=50)] = Field(
        default_factory=list
    )
    rollback: RollbackSpec
    db_migration_policy: Literal[
        "expand_and_contract",
        "pre_deploy_backward_compatible",
        "not_applicable",
    ]
    pre_deploy_checks: Annotated[list[ShortStr], Field(max_length=15)] = Field(default_factory=list)
    operational_notes: Annotated[
        list[Annotated[str, StringConstraints(max_length=400)]], Field(max_length=10)
    ] = Field(default_factory=list)

    @model_validator(mode="after")
    def _zero_downtime_invariants(self) -> DeploymentSafetyDesign:
        if self.zero_downtime_capable:
            if self.rollout_strategy == RolloutStrategy.RECREATE:
                raise ValueError(
                    "zero_downtime_capable=True cannot use rollout_strategy='recreate'"
                )
            if self.rollout_strategy == RolloutStrategy.ROLLING and (
                self.minimum_healthy_percent < 100
                or self.maximum_percent <= self.minimum_healthy_percent
            ):
                raise ValueError(
                    "zero-downtime rolling updates require minimum_healthy_percent=100 "
                    "and maximum_percent > minimum_healthy_percent"
                )
            if (
                self.rollout_strategy != RolloutStrategy.IMMUTABLE_STATIC
                and self.deregistration_delay_sec < 10
            ):
                raise ValueError(
                    "zero-downtime updates require deregistration_delay_sec >= 10 for draining"
                )
        return self


class CacheLayerSpec(Strict):
    """Explicit caching layer configuration (ElastiCache Redis/Memcached or CloudFront CDN)."""

    component_id: str
    layer: Literal["in_memory_elasticache", "cdn_cloudfront"]
    engine: Literal["redis", "memcached", "cloudfront"]
    node_type: ShortStr | None = None
    num_nodes: int = Field(default=1, ge=1, le=20)
    multi_az: bool = False
    eviction_policy: Literal[
        "allkeys-lru", "volatile-lru", "allkeys-lfu", "noeviction", "ttl_based"
    ] = "allkeys-lru"
    default_ttl_sec: int = Field(default=300, ge=0, le=31_536_000)
    encryption_at_rest: bool = True
    encryption_in_transit: bool = True
    use_cases: Annotated[list[ShortStr], Field(min_length=1, max_length=8)]
    rationale: Annotated[str, StringConstraints(min_length=1, max_length=400)]

    @model_validator(mode="after")
    def _layer_invariants(self) -> CacheLayerSpec:
        if self.layer == "in_memory_elasticache" and self.engine not in {"redis", "memcached"}:
            raise ValueError("in_memory_elasticache requires engine 'redis' or 'memcached'")
        if self.layer == "cdn_cloudfront" and self.engine != "cloudfront":
            raise ValueError("cdn_cloudfront requires engine 'cloudfront'")
        if self.multi_az and self.engine == "redis" and self.num_nodes < 2:
            raise ValueError("multi_az Redis requires num_nodes >= 2")
        if self.multi_az and self.engine == "memcached":
            raise ValueError("Memcached does not support automatic Multi-AZ replication failover")
        return self


class CachingDesign(Strict):
    """Caching decision, active layers, invalidation strategy, and cache-aside guidance."""

    enabled: bool
    decision_rationale: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    layers: Annotated[list[CacheLayerSpec], Field(max_length=10)] = Field(default_factory=list)
    invalidation_strategy: Literal[
        "ttl_only",
        "write_through_or_event_invalidation",
        "versioned_assets_and_path_invalidation",
        "not_applicable",
    ] = "not_applicable"
    cache_aside_notes: Annotated[
        list[Annotated[str, StringConstraints(max_length=400)]], Field(max_length=8)
    ] = Field(default_factory=list)

    @model_validator(mode="after")
    def _enabled_consistency(self) -> CachingDesign:
        if self.enabled and not self.layers:
            raise ValueError("enabled=True requires at least one CacheLayerSpec")
        if not self.enabled and self.layers:
            raise ValueError("enabled=False must not include cache layers")
        return self


class StorageVolumeSpec(Strict):
    """Disk/storage choice, capacity, speed (IOPS/throughput), durability, and encryption."""

    component_id: str
    storage_kind: Literal[
        "ebs_gp3", "efs_shared", "s3_object", "fargate_ephemeral", "rds_gp3", "instance_store"
    ]
    mount_or_purpose: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    size_gb: int = Field(ge=1, le=65536)
    iops: int | None = Field(default=None, ge=100, le=64000)
    throughput_mbps: int | None = Field(default=None, ge=125, le=4000)
    encrypted: bool = True
    shared_across_instances: bool = False
    durability: Literal["persistent", "ephemeral"] = "persistent"
    rationale: Annotated[str, StringConstraints(min_length=1, max_length=400)]

    @model_validator(mode="after")
    def _storage_invariants(self) -> StorageVolumeSpec:
        if self.storage_kind in {"fargate_ephemeral", "instance_store"} and (
            self.durability != "ephemeral"
        ):
            raise ValueError(
                "fargate_ephemeral and instance_store must have durability='ephemeral'"
            )
        if self.storage_kind == "fargate_ephemeral" and not (21 <= self.size_gb <= 200):
            raise ValueError("AWS Fargate ephemeral storage must be between 21 and 200 GiB")
        if self.storage_kind in {"efs_shared", "s3_object"} and not self.shared_across_instances:
            raise ValueError("efs_shared and s3_object must set shared_across_instances=True")
        if (
            self.storage_kind in {"ebs_gp3", "fargate_ephemeral", "instance_store"}
            and self.shared_across_instances
        ):
            raise ValueError(
                "single-host EBS/ephemeral/instance_store volumes cannot set "
                "shared_across_instances=True"
            )
        return self


class MemorySizingSpec(Strict):
    """Allocated RAM, OOM headroom, and swap policy for a compute component."""

    component_id: str
    compute_kind: Literal["ecs_fargate", "ec2", "lambda"]
    allocated_memory_mib: int = Field(ge=128, le=131072)
    cpu_units_or_vcpu: ShortStr
    oom_headroom_note: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    swap_policy: Literal["disabled_container", "disabled_serverless", "ec2_zram_or_swap_optional"]
    rationale: Annotated[str, StringConstraints(min_length=1, max_length=400)]

    @model_validator(mode="after")
    def _memory_invariants(self) -> MemorySizingSpec:
        if self.compute_kind == "lambda" and not (128 <= self.allocated_memory_mib <= 10240):
            raise ValueError("AWS Lambda memory must be between 128 and 10240 MiB")
        return self


class StorageMemoryDesign(Strict):
    """Disk/storage layout, RAM sizing, and warnings about local disk writes."""

    volumes: Annotated[list[StorageVolumeSpec], Field(max_length=50)] = Field(default_factory=list)
    memory_profiles: Annotated[list[MemorySizingSpec], Field(max_length=50)] = Field(
        default_factory=list
    )
    local_disk_write_policy: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    local_disk_warnings: Annotated[
        list[Annotated[str, StringConstraints(max_length=400)]], Field(max_length=15)
    ] = Field(default_factory=list)
    summary: Annotated[str, StringConstraints(min_length=1, max_length=500)]


class ReleaseVersioningSpec(Strict):
    """Immutable release versioning and previous-version retention for instant rollback."""

    artifact_tagging: Literal[
        "git_sha_and_digest",
        "semver_and_digest",
        "lambda_immutable_version",
        "content_hashed_s3_versioning",
    ]
    forbid_mutable_latest_tag: bool = True
    versioned_runtime_unit: Literal[
        "ecs_task_definition_revision",
        "lambda_published_version_alias",
        "systemd_release_symlink_slot",
        "s3_versioned_manifest",
    ]
    retained_previous_versions: int = Field(default=5, ge=2, le=50)
    immutable_artifact_store: Literal[
        "ecr_immutable_tags", "s3_versioned_bucket", "lambda_versions"
    ]
    rollback_target_note: Annotated[str, StringConstraints(min_length=1, max_length=300)]

    @model_validator(mode="after")
    def _immutable_tag_guard(self) -> ReleaseVersioningSpec:
        if not self.forbid_mutable_latest_tag:
            raise ValueError(
                "production release versioning must forbid mutable ':latest' tags "
                "(forbid_mutable_latest_tag=True)"
            )
        return self


class RolloutAlarmSpec(Strict):
    """Live Amazon CloudWatch alarm watched during rollout to trigger automatic rollback."""

    alarm_name: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{1,63}$")]
    component_id: str
    namespace: Literal["AWS/ApplicationELB", "AWS/ECS", "AWS/Lambda", "AWS/EC2", "AWS/CloudFront"]
    metric_name: Literal[
        "HTTPCode_Target_5XX_Count",
        "TargetResponseTime",
        "UnHealthyHostCount",
        "CPUUtilization",
        "MemoryUtilization",
        "Errors",
        "Duration",
        "5xxErrorRate",
    ]
    statistic: Literal["Average", "Sum", "Maximum", "p95", "p99"] = "Average"
    comparison_operator: Literal["GreaterThanThreshold", "GreaterThanOrEqualToThreshold"] = (
        "GreaterThanThreshold"
    )
    threshold: float = Field(gt=0)
    period_sec: int = Field(default=60, ge=10, le=3600)
    evaluation_periods: int = Field(default=2, ge=1, le=10)
    triggers_rollback: bool = True
    rationale: Annotated[str, StringConstraints(min_length=1, max_length=300)]


class DeploymentManagerDesign(Strict):
    """Rollout controller, concurrency lock, release versioning, and live CloudWatch monitoring."""

    controller: Literal[
        "ecs_deployment_controller",
        "aws_codedeploy_blue_green",
        "aws_codedeploy_lambda_canary",
        "systemd_nginx_release_manager",
        "s3_cloudfront_release_manager",
    ]
    concurrency_lock: Literal[
        "cicd_environment_lock_no_cancel",
        "ecs_single_active_deployment",
        "codedeploy_deployment_group_lock",
        "host_flock_release_lock",
    ]
    versioning: ReleaseVersioningSpec
    rollout_alarms: Annotated[list[RolloutAlarmSpec], Field(min_length=1, max_length=25)]
    bake_time_sec: int = Field(default=120, ge=0, le=3600)
    alarm_rollback_enabled: bool = True
    post_deploy_verification: Annotated[list[ShortStr], Field(min_length=1, max_length=10)]
    summary: Annotated[str, StringConstraints(min_length=1, max_length=500)]

    @model_validator(mode="after")
    def _monitoring_invariants(self) -> DeploymentManagerDesign:
        if self.alarm_rollback_enabled and not any(
            a.triggers_rollback for a in self.rollout_alarms
        ):
            raise ValueError(
                "alarm_rollback_enabled=True requires at least one RolloutAlarmSpec with "
                "triggers_rollback=True"
            )
        return self


class ArchitecturePlan(Strict):
    schema_version: Literal["1.0", "1.1", "1.2"] = "1.1"
    source_analysis_id: UUID
    # v1.1: which deterministic pattern produced the plan (None: prototype template), and
    # whether CloudPilot can deploy it end to end (only priced, module-backed archetypes can)
    archetype: ShortStr | None = None
    automated: bool = False
    region: Region
    workload_profile: WorkloadProfile | None = None
    components: Annotated[list[Component], Field(min_length=1, max_length=100)]
    topology: TopologyDesign | None = None  # v1.2
    deployment_safety: DeploymentSafetyDesign | None = None  # v1.2
    caching: CachingDesign | None = None  # v1.2
    storage_and_memory: StorageMemoryDesign | None = None  # v1.2
    deployment_manager: DeploymentManagerDesign | None = None  # v1.2
    assumptions: list[Assumption] = Field(default_factory=list)
    security: SecurityDesign
    cost: CostEstimate
    risks: list[Finding] = Field(default_factory=list)
    requires_human_approval: Literal[True] = True  # an LLM can never output False

    @model_validator(mode="after")
    def _graph(self) -> ArchitecturePlan:
        ids = [c.id for c in self.components]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate component ids")
        known = set(ids)
        for c in self.components:
            missing = [d for d in c.depends_on if d not in known]
            if missing:
                raise ValueError(f"component {c.id} depends on unknown {missing}")
        for line in self.cost.lines:
            if line.component_id not in known:
                raise ValueError(f"cost line for unknown component {line.component_id}")
        if self.topology is not None:
            for r in self.topology.ingress_routes:
                if r.target_component_id not in known:
                    raise ValueError(
                        f"ingress route targets unknown component '{r.target_component_id}'"
                    )
            for link in self.topology.service_links:
                if link.source_component_id not in known or link.target_component_id not in known:
                    raise ValueError(
                        "service link references unknown component: "
                        f"{link.source_component_id} -> {link.target_component_id}"
                    )
            for spec in self.topology.scaling:
                if spec.component_id not in known:
                    raise ValueError(
                        f"scaling spec references unknown component '{spec.component_id}'"
                    )
            if self.topology.reverse_proxy is not None:
                for upstream in self.topology.reverse_proxy.upstreams:
                    if upstream.target_component_id not in known:
                        raise ValueError(
                            f"nginx upstream '{upstream.name}' targets unknown component "
                            f"'{upstream.target_component_id}'"
                        )
        if self.deployment_safety is not None:
            for hc in self.deployment_safety.health_checks:
                if hc.component_id not in known:
                    raise ValueError(
                        f"health check references unknown component '{hc.component_id}'"
                    )
        if self.caching is not None:
            for layer in self.caching.layers:
                if layer.component_id not in known:
                    raise ValueError(
                        f"cache layer references unknown component '{layer.component_id}'"
                    )
        if self.storage_and_memory is not None:
            for vol in self.storage_and_memory.volumes:
                if vol.component_id not in known:
                    raise ValueError(
                        f"storage volume references unknown component '{vol.component_id}'"
                    )
            for mem in self.storage_and_memory.memory_profiles:
                if mem.component_id not in known:
                    raise ValueError(
                        f"memory profile references unknown component '{mem.component_id}'"
                    )
        if self.deployment_manager is not None:
            for alarm in self.deployment_manager.rollout_alarms:
                if alarm.component_id not in known:
                    raise ValueError(
                        f"rollout alarm '{alarm.alarm_name}' references unknown component "
                        f"'{alarm.component_id}'"
                    )
        return self


if __name__ == "__main__":  # self-check: python ai_contracts.py
    import pydantic

    print("pydantic", pydantic.VERSION)
    sha = "c3d4e5f60718293a4b5c6d7e8f90123456789012"
    repo = RepositoryRef(owner="acme", name="demo-shop", branch="main", commit_sha=sha)
    meta = AnalysisMeta(
        analyzer_version="0.1.0", files_scanned=84, files_skipped=210, duration_ms=8120
    )
    ok = AnalysisReport(
        repository=repo, summary="FastAPI + PostgreSQL", overall_confidence=0.9, meta=meta
    )
    assert ok.is_deployable
    blocked = AnalysisReport(
        repository=repo,
        summary="x",
        overall_confidence=0.5,
        meta=meta,
        blockers=[Finding(code="NO_LISTEN_PORT", severity=Severity.BLOCKER, message="no port")],
    )
    assert not blocked.is_deployable
    for bad in (
        lambda: AnalysisReport(repository=repo, summary="x", overall_confidence=1.5, meta=meta),
        lambda: AnalysisReport.model_validate(
            {
                "repository": repo,
                "summary": "x",
                "overall_confidence": 0.5,
                "meta": meta,
                "nope": 1,
            }
        ),
        lambda: AgentResult[AnalysisReport](ok=True),
        lambda: EnvVar(name="lower_case"),
    ):
        try:
            bad()
        except Exception as e:
            assert isinstance(e, pydantic.ValidationError | ValueError)
        else:
            raise SystemExit("expected validation failure")
    plan = ArchitecturePlan(
        source_analysis_id=UUID("00000000-0000-0000-0000-000000000001"),
        region="eu-central-1",
        components=[
            Component(id="api", type=ComponentType.ECS_SERVICE, rationale="runs the API container")
        ],
        security=SecurityDesign(
            network_isolation="private subnets",
            encryption_at_rest=True,
            encryption_in_transit=True,
            secrets_strategy="Secrets Manager",
        ),
        cost=CostEstimate(
            monthly_total=30.0,
            lines=[CostLine(component_id="api", monthly_usd=30.0, basis="0.5 vCPU")],
            pricing_as_of="2026-10-01",
            confidence=0.6,
        ),
    )
    try:
        ArchitecturePlan.model_validate({**plan.model_dump(), "requires_human_approval": False})
    except pydantic.ValidationError:
        pass
    else:
        raise SystemExit("requires_human_approval=False must be rejected")
    print(AgentResult[AnalysisReport](ok=True, result=ok).model_dump_json()[:80], "...")
    print("contracts OK")
