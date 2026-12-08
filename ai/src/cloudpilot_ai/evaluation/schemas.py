"""Formal evaluation schemas: deployment success, failure taxonomy, ground truth, manifests."""

from __future__ import annotations

import hashlib
import json
import platform
import re
from collections import Counter
from datetime import UTC, datetime
from enum import StrEnum
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

_SECRET_KEY_RE = re.compile(
    r"(?i)(?:api[_-]?key|secret|token|password|credential|authorization|private[_-]?key)"
)
_SECRET_VALUE_RE = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|gsk_[A-Za-z0-9]{20,}|"
    r"sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_-]{20,})"
)


class StrictEvalModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FailureCategory(StrEnum):
    REPOSITORY_INGESTION_FAILURE = "repository_ingestion_failure"
    PARSER_FAILURE = "parser_failure"
    MISSING_EVIDENCE = "missing_evidence"
    CROSS_LAYER_INFERENCE_FAILURE = "cross_layer_inference_failure"
    HALLUCINATED_CLAIM = "hallucinated_claim"
    UNSUPPORTED_CITATION = "unsupported_citation"
    POLICY_RETRIEVAL_FAILURE = "policy_retrieval_failure"
    COST_ESTIMATION_FAILURE = "cost_estimation_failure"
    IAC_GENERATION_FAILURE = "iac_generation_failure"
    CICD_BINDING_FAILURE = "cicd_binding_failure"
    DEPLOYMENT_FAILURE = "deployment_failure"
    HEALTH_CHECK_FAILURE = "health_check_failure"
    ROLLBACK_FAILURE = "rollback_failure"
    DRIFT_FAILURE = "drift_failure"
    UNSUPPORTED_WORKLOAD = "unsupported_workload"


class LabelStatus(StrEnum):
    PRESENT = "present"
    NOT_PRESENT = "not_present"
    NOT_EVALUATED = "not_evaluated"
    AMBIGUOUS = "ambiguous"
    UNSUPPORTED = "unsupported"


class SupportLevel(StrEnum):
    SUPPORTED = "supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    ANALYZED_NOT_DEPLOYABLE = "analyzed_not_deployable"
    UNSUPPORTED = "unsupported"
    NOT_EVALUATED = "not_evaluated"


class CostLatencyRecord(StrictEvalModel):
    """Per-run LLM cost, token accounting, retries, fallback, and latency metrics."""

    llm_provider: str = "deterministic"
    llm_model: str = "none"
    llm_calls: int = Field(default=0, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    retries: int = Field(default=0, ge=0)
    fallback_providers: list[str] = Field(default_factory=list)
    wall_clock_latency_ms: float = Field(default=0.0, ge=0.0)
    retrieval_latency_ms: float = Field(default=0.0, ge=0.0)
    ingestion_latency_ms: float = Field(default=0.0, ge=0.0)
    estimated_api_cost_usd: float | None = Field(default=None, ge=0.0)
    aws_deployment_cost_usd: float | None = Field(default=None, ge=0.0)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class DeploymentEvaluationRecord(StrictEvalModel):
    """Machine-readable record for the 8-stage formal deployment-success protocol."""

    repository: str
    commit_sha: str
    environment: Literal["development", "staging", "production"] = "staging"
    artifact_valid: bool
    plan_valid: bool
    apply_success: bool
    service_reachable: bool
    health_success: bool
    smoke_test_success: bool
    rollback_attempted: bool = False
    rollback_success: bool | None = None
    drift_detected: bool | None = None
    deployment_success: bool
    cost_estimate_usd: float | None = Field(default=None, ge=0.0)
    actual_cost_usd: float | None = Field(default=None, ge=0.0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    llm_calls: int = Field(default=0, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    failure_category: FailureCategory | None = None
    notes: str = ""

    @model_validator(mode="after")
    def _enforce_deployment_success_definition(self) -> DeploymentEvaluationRecord:
        all_required_stages_passed = (
            self.artifact_valid
            and self.plan_valid
            and self.apply_success
            and self.service_reachable
            and self.health_success
            and self.smoke_test_success
            and self.drift_detected is not True
        )
        if self.deployment_success and not all_required_stages_passed:
            raise ValueError(
                "deployment_success=True requires artifact_valid, plan_valid, apply_success, "
                "service_reachable, health_success, smoke_test_success, and drift_detected!=True"
            )
        if self.rollback_attempted and self.rollback_success is None:
            raise ValueError("rollback_success must be set when rollback_attempted=True")
        if not self.deployment_success and self.failure_category is None:
            raise ValueError("failure_category is required when deployment_success=False")
        return self


class FailureEvent(StrictEvalModel):
    repository: str
    stage: str
    category: FailureCategory
    message: str = Field(max_length=500)
    arm: str = "full_cloudpilot"
    recoverable: bool = False


class FailureDistribution(StrictEvalModel):
    total_failures: int = Field(ge=0)
    counts_by_category: dict[str, int] = Field(default_factory=dict)
    rates_by_category: dict[str, float] = Field(default_factory=dict)


def summarize_failures(events: list[FailureEvent]) -> FailureDistribution:
    """Aggregate failure events by taxonomy category without dropping or coercing failures."""
    total = len(events)
    if total == 0:
        return FailureDistribution(total_failures=0)
    counts = Counter(e.category.value for e in events)
    sorted_counts = dict(sorted(counts.items()))
    rates = {cat: round(cnt / total, 4) for cat, cnt in sorted_counts.items()}
    return FailureDistribution(
        total_failures=total,
        counts_by_category=sorted_counts,
        rates_by_category=rates,
    )


class ExpertLabelRecord(StrictEvalModel):
    """Ground-truth annotation record supporting explicit not_present vs not_evaluated states."""

    repository: str
    commit_sha: str
    attribute: str
    status: LabelStatus
    value: str | int | float | bool | list[str] | None = None
    support_level: SupportLevel = SupportLevel.SUPPORTED
    annotator_ids: list[str] = Field(default_factory=list)
    adjudication_status: Literal["unreviewed", "single_annotator", "agreed", "adjudicated"] = (
        "unreviewed"
    )
    disagreement_notes: str = ""
    evidence_paths: list[str] = Field(default_factory=list)


class AnnotationManifest(StrictEvalModel):
    """Machine-readable ground-truth annotation manifest (never fabricates expert reviews)."""

    manifest_version: str = "1.0"
    benchmark_name: str
    labeling_protocol_doc: str = "docs/research/BENCHMARK_AND_GROUND_TRUTH.md"
    expert_review_complete: bool = False
    missing_expert_labels_note: str = (
        "Multi-expert blind adjudication has not been completed; unreviewed or single-author "
        "labels are marked explicitly and must not be reported as multi-expert consensus."
    )
    records: list[ExpertLabelRecord] = Field(default_factory=list)


def _assert_no_secrets(obj: Any, path: str = "root") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _SECRET_KEY_RE.search(str(k)):
                raise ValueError(f"Secret-like key '{k}' is forbidden in manifest at {path}")
            _assert_no_secrets(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_secrets(item, f"{path}[{idx}]")
    elif isinstance(obj, str) and _SECRET_VALUE_RE.search(obj):
        raise ValueError(f"Secret-like value pattern detected in manifest at {path}")


class ReproducibilityManifest(StrictEvalModel):
    """Complete, secret-free reproducibility manifest for offline or live evaluation runs."""

    schema_version: str = "1.1"
    timestamp_utc: str
    execution_mode: Literal["offline", "localstack", "aws_live"] = "offline"
    deployment_environment: str | None = None
    aws_region: str | None = None
    aws_account_class: str | None = None
    source_branch: str
    source_commit: str
    repository_commit_shas: dict[str, str] = Field(default_factory=dict)
    benchmark_version: str
    policy_corpus_version: str
    policy_corpus_commit: str | None = None
    aws_price_snapshot: str
    pricing_snapshot_sha256: str | None = None
    iac_tool_version: str | None = None
    provider_versions: dict[str, str] = Field(default_factory=dict)
    container_image_digest: str | None = None
    llm_provider: str
    llm_model: str
    prompt_version: str
    temperature: float | None = None
    decoding_settings: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    random_seed: int = 42
    python_version: str
    package_versions: dict[str, str] = Field(default_factory=dict)
    lockfile_hashes: dict[str, str] = Field(default_factory=dict)
    generated_artifact_hashes: dict[str, str] = Field(default_factory=dict)
    config_hash: str
    output_artifact_hashes: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_secret_free(self) -> ReproducibilityManifest:
        _assert_no_secrets(self.model_dump(mode="json"))
        return self


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_reproducibility_manifest(
    *,
    source_branch: str,
    source_commit: str,
    repository_commit_shas: dict[str, str],
    benchmark_version: str,
    policy_corpus_version: str,
    aws_price_snapshot: str,
    execution_mode: Literal["offline", "localstack", "aws_live"] = "offline",
    deployment_environment: str | None = None,
    aws_region: str | None = None,
    aws_account_class: str | None = None,
    policy_corpus_commit: str | None = None,
    pricing_snapshot_sha256: str | None = None,
    iac_tool_version: str | None = None,
    provider_versions: dict[str, str] | None = None,
    container_image_digest: str | None = None,
    lockfile_paths: dict[str, Path] | None = None,
    generated_artifacts: dict[str, Path] | None = None,
    llm_provider: str = "deterministic",
    llm_model: str = "none",
    prompt_version: str = "v1",
    temperature: float | None = 0.0,
    decoding_settings: dict[str, str | int | float | bool | None] | None = None,
    random_seed: int = 42,
    output_artifacts: dict[str, Path] | None = None,
    tracked_packages: tuple[str, ...] = (
        "pydantic",
        "langgraph",
        "PyYAML",
        "httpx",
        "chromadb",
        "scikit-learn",
    ),
) -> ReproducibilityManifest:
    """Build a secret-free ReproducibilityManifest with deterministic config & artifact hashes."""
    pkg_versions: dict[str, str] = {}
    for pkg in tracked_packages:
        try:
            pkg_versions[pkg] = importlib_metadata.version(pkg)
        except importlib_metadata.PackageNotFoundError:
            pkg_versions[pkg] = "not_installed"

    decoding = dict(decoding_settings or {})
    config_payload = {
        "execution_mode": execution_mode,
        "deployment_environment": deployment_environment,
        "aws_region": aws_region,
        "benchmark_version": benchmark_version,
        "policy_corpus_version": policy_corpus_version,
        "policy_corpus_commit": policy_corpus_commit,
        "aws_price_snapshot": aws_price_snapshot,
        "pricing_snapshot_sha256": pricing_snapshot_sha256,
        "llm_provider": llm_provider,
        "llm_model": llm_model,
        "prompt_version": prompt_version,
        "temperature": temperature,
        "decoding_settings": decoding,
        "random_seed": random_seed,
        "repository_commit_shas": dict(sorted(repository_commit_shas.items())),
    }
    config_hash = hashlib.sha256(
        json.dumps(config_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    def _hash_map(paths: dict[str, Path] | None) -> dict[str, str]:
        return {
            label: sha256_file(p)
            for label, p in sorted((paths or {}).items())
            if p.exists() and p.is_file()
        }

    return ReproducibilityManifest(
        timestamp_utc=datetime.now(UTC).isoformat(),
        execution_mode=execution_mode,
        deployment_environment=deployment_environment,
        aws_region=aws_region,
        aws_account_class=aws_account_class,
        source_branch=source_branch,
        source_commit=source_commit,
        repository_commit_shas=dict(sorted(repository_commit_shas.items())),
        benchmark_version=benchmark_version,
        policy_corpus_version=policy_corpus_version,
        policy_corpus_commit=policy_corpus_commit,
        aws_price_snapshot=aws_price_snapshot,
        pricing_snapshot_sha256=pricing_snapshot_sha256,
        iac_tool_version=iac_tool_version,
        provider_versions=dict(sorted((provider_versions or {}).items())),
        container_image_digest=container_image_digest,
        llm_provider=llm_provider,
        llm_model=llm_model,
        prompt_version=prompt_version,
        temperature=temperature,
        decoding_settings=decoding,
        random_seed=random_seed,
        python_version=platform.python_version(),
        package_versions=pkg_versions,
        lockfile_hashes=_hash_map(lockfile_paths),
        generated_artifact_hashes=_hash_map(generated_artifacts),
        config_hash=config_hash,
        output_artifact_hashes=_hash_map(output_artifacts),
    )
