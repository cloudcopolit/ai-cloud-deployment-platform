"""Phase 1 systematic repository file inventory models."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from cloudpilot_ai.contracts import Strict


class FunctionalRole(StrEnum):
    APPLICATION_SOURCE = "application_source"
    DEPENDENCY_MANIFEST = "dependency_manifest"
    LOCKFILE = "lockfile"
    ENTRYPOINT = "entrypoint"
    API_SPEC = "api_spec"
    APP_CONFIG = "app_config"
    CONTAINER_BUILD = "container_build"
    CONTAINER_ORCHESTRATION = "container_orchestration"
    KUBERNETES_MANIFEST = "kubernetes_manifest"
    HELM_CHART = "helm_chart"
    IAC_TERRAFORM = "iac_terraform"
    IAC_CLOUDFORMATION = "iac_cloudformation"
    IAC_CDK = "iac_cdk"
    IAC_PULUMI = "iac_pulumi"
    CI_WORKFLOW = "ci_workflow"
    DEPLOY_SCRIPT = "deploy_script"
    ENV_TEMPLATE = "env_template"
    ENV_SECRET = "env_secret"  # noqa: S105
    SECRET_FILE = "secret_file"  # noqa: S105
    STATIC_ASSET = "static_asset"
    TEST_OR_FIXTURE = "test_or_fixture"
    DOCUMENTATION = "documentation"
    OTHER = "other"


class ArchLayer(StrEnum):
    APPLICATION = "application"
    CONFIGURATION = "configuration"
    API_CONTRACT = "api_contract"
    CONTAINERIZATION = "containerization"
    ORCHESTRATION = "orchestration"
    INFRASTRUCTURE = "infrastructure"
    CI_CD = "ci_cd"
    SECURITY = "security"
    NON_RUNTIME = "non_runtime"


class ParseMode(StrEnum):
    DETERMINISTIC_PARSE = "deterministic_parse"
    LLM_CANDIDATE = "llm_candidate"
    IGNORE = "ignore"


class FileInventoryEntry(Strict):
    path: str
    size_bytes: int = Field(ge=0)
    content_sha256: str | None = None
    file_type: str
    functional_role: FunctionalRole
    arch_layer: ArchLayer
    dependencies: list[str] = Field(default_factory=list)
    has_infra_or_deploy_info: bool = False
    relevant_to_analysis: bool = True
    parse_mode: ParseMode = ParseMode.DETERMINISTIC_PARSE
    read: bool = False
    skip_reason: str | None = None


class RepositoryInventory(Strict):
    sub_path: str | None = None
    total_listed: int = Field(ge=0)
    total_read: int = Field(ge=0)
    total_ignored: int = Field(ge=0)
    truncated: bool = False
    entries: list[FileInventoryEntry] = Field(default_factory=list)
