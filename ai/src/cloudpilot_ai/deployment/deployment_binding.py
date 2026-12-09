"""Shared names and deployment inputs used by CI and IaC generators."""

from __future__ import annotations

import re
from dataclasses import dataclass

from cloudpilot_ai.contracts import ArchitecturePlan, Component, ComponentType


def health_path(component: Component) -> str:
    value = str(component.config.get("health_check_path") or "/")
    if not re.fullmatch(r"/[A-Za-z0-9._~/%-]{0,1023}", value):
        raise ValueError("Invalid ALB health-check path")
    return value


@dataclass(frozen=True)
class EcsBinding:
    service: str
    repository: str
    architecture: str
    health_path: str | None
    namespace: str
    build_context: str

    @property
    def cluster(self) -> str:
        return f"{self.service}-cluster"

    @property
    def platform(self) -> str:
        return "linux/arm64" if self.architecture == "ARM64" else "linux/amd64"

    @property
    def tf_image_tag(self) -> str:
        return f"image_tag_{self.namespace}"

    @property
    def tf_image_digest(self) -> str:
        return f"image_digest_{self.namespace}"

    def image_parameter(self, logical_id: str) -> str:
        return f"{logical_id}ImageTag"

    def image_digest_parameter(self, logical_id: str) -> str:
        return f"{logical_id}ImageDigest"


def ecs_bindings(plan: ArchitecturePlan) -> dict[str, EcsBinding]:
    components = {component.id: component for component in plan.components}
    result = {}
    namespaces = set()
    for component in plan.components:
        if component.type != ComponentType.ECS_SERVICE:
            continue
        repositories = [
            dep for dep in component.depends_on if components[dep].type == ComponentType.ECR
        ]
        if len(repositories) > 1:
            raise ValueError(f"ECS service {component.id} must declare one ECR image repository")
        albs = [
            components[dep]
            for dep in component.depends_on
            if components[dep].type == ComponentType.ALB
        ]
        if len(albs) > 1:
            raise ValueError(f"ECS service {component.id} has ambiguous ALB bindings")
        architecture = str(component.config.get("cpu_architecture") or "X86_64")
        if architecture not in {"ARM64", "X86_64"}:
            raise ValueError("Unsupported ECS CPU architecture")
        namespace = component.id.replace("-", "_")
        if namespace in namespaces:
            raise ValueError("ECS image variable name collision")
        namespaces.add(namespace)
        context = str(component.config.get("build_context") or ".")
        if context != "." and (
            not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", context)
            or any(part in {".", ".."} for part in context.split("/"))
            or context.startswith("-")
        ):
            raise ValueError("Invalid repository-relative Docker build context")
        result[component.id] = EcsBinding(
            service=component.id,
            repository=repositories[0] if repositories else component.id,
            architecture=architecture,
            health_path=health_path(albs[0]) if albs else None,
            namespace=namespace,
            build_context=context,
        )
    images: dict[str, tuple[str, str]] = {}
    for binding in result.values():
        spec = (binding.architecture, binding.build_context)
        if images.setdefault(binding.repository, spec) != spec:
            raise ValueError("Shared ECR repositories must use the same image build inputs")
    return result
