"""Phase 1 systematic repository inventory and sub_path-scoped snapshotter."""

from __future__ import annotations

import posixpath

from cloudpilot_ai.analysis.files import Kind, classify, in_non_service_dir, is_skipped
from cloudpilot_ai.analysis.snapshot import Snapshot, take_snapshot
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.models.inventory import (
    ArchLayer,
    FileInventoryEntry,
    FunctionalRole,
    ParseMode,
    RepositoryInventory,
)
from cloudpilot_ai.ports import FileListing, RepositoryGateway

_ROLE_BY_KIND: dict[Kind, tuple[FunctionalRole, ArchLayer, bool]] = {
    Kind.MANIFEST: (FunctionalRole.DEPENDENCY_MANIFEST, ArchLayer.APPLICATION, True),
    Kind.LOCKFILE: (FunctionalRole.LOCKFILE, ArchLayer.APPLICATION, False),
    Kind.DOCKERFILE: (FunctionalRole.CONTAINER_BUILD, ArchLayer.CONTAINERIZATION, True),
    Kind.COMPOSE: (FunctionalRole.CONTAINER_ORCHESTRATION, ArchLayer.ORCHESTRATION, True),
    Kind.ENV_EXAMPLE: (FunctionalRole.ENV_TEMPLATE, ArchLayer.CONFIGURATION, True),
    Kind.ENV_FILE: (FunctionalRole.ENV_SECRET, ArchLayer.SECURITY, True),
    Kind.CI: (FunctionalRole.CI_WORKFLOW, ArchLayer.CI_CD, True),
    Kind.TERRAFORM: (FunctionalRole.IAC_TERRAFORM, ArchLayer.INFRASTRUCTURE, True),
    Kind.K8S: (FunctionalRole.KUBERNETES_MANIFEST, ArchLayer.ORCHESTRATION, True),
    Kind.PLATFORM: (FunctionalRole.APP_CONFIG, ArchLayer.INFRASTRUCTURE, True),
    Kind.APP_CONFIG: (FunctionalRole.APP_CONFIG, ArchLayer.CONFIGURATION, True),
    Kind.ENTRY: (FunctionalRole.ENTRYPOINT, ArchLayer.APPLICATION, True),
    Kind.STATIC_INDEX: (FunctionalRole.STATIC_ASSET, ArchLayer.APPLICATION, True),
    Kind.SECRET_CANDIDATE: (FunctionalRole.SECRET_FILE, ArchLayer.SECURITY, True),
    Kind.INSTRUCTIONS: (FunctionalRole.DOCUMENTATION, ArchLayer.NON_RUNTIME, False),
    Kind.SOURCE: (FunctionalRole.APPLICATION_SOURCE, ArchLayer.APPLICATION, False),
}


class ScopedRepositoryGateway:
    """Wraps a RepositoryGateway to restrict listing and reading to `sub_path`."""

    def __init__(self, inner: RepositoryGateway, sub_path: str) -> None:
        self._inner = inner
        self._prefix = posixpath.normpath(sub_path.strip("/"))

    def _in_scope(self, path: str) -> bool:
        if self._prefix in ("", "."):
            return True
        return path == self._prefix or path.startswith(self._prefix + "/")

    def list_files(self) -> FileListing:
        listing = self._inner.list_files()
        filtered = [e for e in listing.entries if self._in_scope(e.path)]
        return FileListing(entries=filtered, truncated=listing.truncated)

    def read_file(self, path: str, max_bytes: int) -> bytes:
        if not self._in_scope(path):
            raise ValueError(f"path {path!r} is outside sub_path {self._prefix!r}")
        return self._inner.read_file(path, max_bytes)


def take_scoped_snapshot(
    repository: RepositoryGateway,
    *,
    budget: Budget,
    max_files: int,
    max_total_bytes: int,
    sub_path: str | None = None,
) -> Snapshot:
    """Take a bounded snapshot, honoring `sub_path` when provided."""
    gw: RepositoryGateway = (
        ScopedRepositoryGateway(repository, sub_path)
        if sub_path and sub_path.strip("/") not in ("", ".")
        else repository
    )
    return take_snapshot(
        gw,
        budget=budget,
        max_files=max_files,
        max_total_bytes=max_total_bytes,
    )


def _refine_role(path: str, kind: Kind) -> tuple[FunctionalRole, ArchLayer, bool, ParseMode]:
    lower = path.lower()
    name = path.rsplit("/", 1)[-1].lower()
    if in_non_service_dir(path) and kind not in {
        Kind.TERRAFORM,
        Kind.K8S,
        Kind.CI,
        Kind.COMPOSE,
    }:
        return FunctionalRole.TEST_OR_FIXTURE, ArchLayer.NON_RUNTIME, False, ParseMode.IGNORE
    if name in {"chart.yaml", "values.yaml", "values.yml"} or "/templates/" in lower:
        return (
            FunctionalRole.HELM_CHART,
            ArchLayer.ORCHESTRATION,
            True,
            ParseMode.DETERMINISTIC_PARSE,
        )
    if name == "cdk.json" or lower.endswith(".template.json"):
        return FunctionalRole.IAC_CDK, ArchLayer.INFRASTRUCTURE, True, ParseMode.DETERMINISTIC_PARSE
    if name in {"pulumi.yaml", "pulumi.yml"}:
        return (
            FunctionalRole.IAC_PULUMI,
            ArchLayer.INFRASTRUCTURE,
            True,
            ParseMode.DETERMINISTIC_PARSE,
        )
    if any(k in name for k in ("openapi", "swagger")) and lower.endswith(
        (".json", ".yaml", ".yml")
    ):
        return (
            FunctionalRole.API_SPEC,
            ArchLayer.API_CONTRACT,
            True,
            ParseMode.DETERMINISTIC_PARSE,
        )
    if lower.endswith(".proto"):
        return (
            FunctionalRole.API_SPEC,
            ArchLayer.API_CONTRACT,
            True,
            ParseMode.DETERMINISTIC_PARSE,
        )
    if name.endswith((".yaml", ".yml")) and any(
        k in lower for k in ("cloudformation", "cfn", "sam", "template.y")
    ):
        return (
            FunctionalRole.IAC_CLOUDFORMATION,
            ArchLayer.INFRASTRUCTURE,
            True,
            ParseMode.DETERMINISTIC_PARSE,
        )
    role, layer, has_infra = _ROLE_BY_KIND.get(
        kind, (FunctionalRole.OTHER, ArchLayer.NON_RUNTIME, False)
    )
    if kind in {Kind.INSTRUCTIONS, Kind.LOCKFILE}:
        return role, layer, has_infra, ParseMode.IGNORE
    return role, layer, has_infra, ParseMode.DETERMINISTIC_PARSE


def build_inventory(snapshot: Snapshot, *, sub_path: str | None = None) -> RepositoryInventory:
    """Build a structured Phase 1 inventory from a repository Snapshot."""
    entries: list[FileInventoryEntry] = []
    all_paths = sorted(set(snapshot.kinds) | set(snapshot.unreadable))
    for path in all_paths:
        kind = snapshot.kinds.get(path, classify(path))
        text = snapshot.files.get(path)
        size = len(text.encode("utf-8")) if text is not None else 0
        if is_skipped(path):
            entries.append(
                FileInventoryEntry(
                    path=path,
                    size_bytes=size,
                    file_type=posixpath.splitext(path)[1].lower() or "none",
                    functional_role=FunctionalRole.OTHER,
                    arch_layer=ArchLayer.NON_RUNTIME,
                    relevant_to_analysis=False,
                    parse_mode=ParseMode.IGNORE,
                    read=False,
                    skip_reason="skipped_binary_or_vendored",
                )
            )
            continue
        role, layer, has_infra, parse_mode = _refine_role(path, kind)
        entries.append(
            FileInventoryEntry(
                path=path,
                size_bytes=size,
                content_sha256=snapshot.hashes.get(path),
                file_type=posixpath.splitext(path)[1].lstrip(".").lower() or kind.value,
                functional_role=role,
                arch_layer=layer,
                has_infra_or_deploy_info=has_infra,
                relevant_to_analysis=parse_mode is not ParseMode.IGNORE,
                parse_mode=parse_mode,
                read=path in snapshot.files,
                skip_reason=None if path in snapshot.files else "not_read_or_over_budget",
            )
        )
    return RepositoryInventory(
        sub_path=sub_path,
        total_listed=snapshot.listed,
        total_read=len(snapshot.files),
        total_ignored=snapshot.skipped,
        truncated=snapshot.truncated,
        entries=entries,
    )
