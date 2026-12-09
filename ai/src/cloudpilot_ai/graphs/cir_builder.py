"""Builds a normalized CloudPilotIR from a Snapshot, ArtifactCache, and Facts."""

from __future__ import annotations

import posixpath
import re
from functools import partial

from cloudpilot_ai.analysis.facts import Facts, directory_of
from cloudpilot_ai.analysis.files import Kind
from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.intelligence.cache import ArtifactCache
from cloudpilot_ai.intelligence.inventory import build_inventory
from cloudpilot_ai.intelligence.security import SENSITIVE_KEY
from cloudpilot_ai.models.cir import (
    ApiEndpoint,
    CloudPilotIR,
    EnvBinding,
    IaCResource,
    NormalizedService,
)
from cloudpilot_ai.ontology import EpistemicStatus, PortCategory, ProtocolKind, classify_port_source
from cloudpilot_ai.parsers import (
    ParsedComposeService,
    ParsedDockerfile,
    is_cloudformation_template,
    parse_cdk_or_pulumi,
    parse_cloudformation_file,
    parse_code_endpoints,
    parse_compose_file,
    parse_dockerfile,
    parse_helm_chart,
    parse_kubernetes_manifests,
    parse_openapi_endpoints,
    parse_proto_endpoints,
    parse_terraform_file,
)

_PARSER_VER = "2.0"

_URL_ENV_RE = re.compile(
    r"(?:https?|postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp|kafka)://([A-Za-z0-9_.-]+)(?::(\d{2,5}))?"
)
_ENV_DEFAULT_RE = re.compile(
    r"""(?:os\.(?:environ\.get|getenv)|process\.env\.([A-Z0-9_]+)\s*(?:\|\||\?\?))\s*\(?["']?([A-Z0-9_]+)?"""
)
_HELM_EXPR_RE = re.compile(r"\{\{\s*\.Values\.[\w.]+\s*\}\}")


def _port_category_from_source(source: str | None) -> PortCategory:
    if not source:
        return PortCategory.UNKNOWN
    pk = classify_port_source(source).value
    mapping = {
        "application_fallback": PortCategory.APP_LISTENER,
        "env_configured": PortCategory.APP_LISTENER,
        "app_config": PortCategory.APP_LISTENER,
        "container_listener": PortCategory.CONTAINER_TARGET,
        "dockerfile_expose": PortCategory.DOCKERFILE_EXPOSE,
        "compose_container_target": PortCategory.CONTAINER_TARGET,
        "compose_published_host": PortCategory.HOST_PUBLISHED,
        "framework_default": PortCategory.APP_LISTENER,
        "user_answer": PortCategory.APP_LISTENER,
        "llm_suggestion": PortCategory.APP_LISTENER,
    }
    return mapping.get(pk, PortCategory.UNKNOWN)


def build_cir(
    snapshot: Snapshot,
    facts: Facts,
    *,
    sub_path: str | None = None,
    cache: ArtifactCache | None = None,
) -> CloudPilotIR:
    """Normalize repository facts and parsed artifacts into a typed CloudPilotIR."""
    cache = cache or ArtifactCache()
    inventory = build_inventory(snapshot, sub_path=sub_path)

    dockerfiles: dict[str, ParsedDockerfile] = {}
    compose_services: dict[str, tuple[str, ParsedComposeService]] = {}
    iac_resources: list[IaCResource] = []
    endpoints: list[ApiEndpoint] = []
    unresolved_indirections: list[dict[str, str]] = []

    for path, text in sorted(snapshot.files.items()):
        sha = snapshot.sha(path)
        kind = snapshot.kinds.get(path, Kind.OTHER)
        lower = path.lower()
        name = path.rsplit("/", 1)[-1].lower()

        if kind is Kind.DOCKERFILE:
            dockerfiles[path] = cache.get_or_parse(
                path=path,
                content_sha256=sha,
                parser_version=_PARSER_VER,
                parse_fn=partial(parse_dockerfile, path, text),
            )
        elif kind is Kind.COMPOSE:
            parsed_comp = cache.get_or_parse(
                path=path,
                content_sha256=sha,
                parser_version=_PARSER_VER,
                parse_fn=partial(parse_compose_file, path, text),
            )
            for cname, cspec in parsed_comp.items():
                compose_services[cname] = (path, cspec)
                iac_resources.append(
                    IaCResource(
                        id=f"compose:{cname}",
                        provider="docker",
                        iac_source="compose",
                        resource_type="ComposeService",
                        logical_name=cname,
                        file_path=path,
                        attributes={
                            "image": cspec.image,
                            "build_context": cspec.build_context,
                            "ports": [p.__dict__ for p in cspec.ports],
                            "expose": cspec.expose_ports,
                            "environment_keys": sorted(cspec.environment),
                            "networks": cspec.networks,
                        },
                        depends_on=cspec.depends_on,
                    )
                )
        elif kind is Kind.TERRAFORM:
            tf_items = cache.get_or_parse(
                path=path,
                content_sha256=sha,
                parser_version=_PARSER_VER,
                parse_fn=partial(parse_terraform_file, path, text),
            )
            iac_resources.extend(tf_items)
            for res in tf_items:
                if "for_each" in res.attributes or res.resource_type == "module":
                    unresolved_indirections.append(
                        {
                            "kind": "terraform_indirection",
                            "file_path": path,
                            "resource_id": res.id,
                        }
                    )
        elif name in {"chart.yaml", "values.yaml", "values.yml"}:
            iac_resources.extend(parse_helm_chart(path, text))
        elif "/templates/" in lower and lower.endswith((".yaml", ".yml")):
            if _HELM_EXPR_RE.search(text):
                unresolved_indirections.append(
                    {
                        "kind": "helm_template",
                        "file_path": path,
                        "resource_id": f"helm:{path}",
                    }
                )
            else:
                iac_resources.extend(parse_kubernetes_manifests(path, text))
        elif kind is Kind.K8S:
            iac_resources.extend(parse_kubernetes_manifests(path, text))
        elif lower.endswith(".template.json") or name == "cdk.json":
            iac_resources.extend(parse_cdk_or_pulumi(path, text))
        elif is_cloudformation_template(text) and lower.endswith((".yaml", ".yml", ".json")):
            iac_resources.extend(parse_cloudformation_file(path, text))
        elif any(k in name for k in ("openapi", "swagger")) and lower.endswith(
            (".json", ".yaml", ".yml")
        ):
            endpoints.extend(parse_openapi_endpoints("repo", path, text))
        elif lower.endswith(".proto"):
            endpoints.extend(parse_proto_endpoints("repo", path, text))

    # Build NormalizedService list from Facts.services
    services: list[NormalizedService] = []
    for root, cand in sorted(facts.services.items()):
        svc_id = f"svc:{root}"
        df = dockerfiles.get(cand.dockerfile) if cand.dockerfile else None
        comp_tuple = compose_services.get(cand.compose_name) if cand.compose_name else None
        comp_spec = comp_tuple[1] if comp_tuple else None

        # Find K8s Deployment/StatefulSet matching service name
        k8s_workload: str | None = None
        k8s_ports: list[int] = []
        for res in iac_resources:
            if (
                res.iac_source == "kubernetes"
                and res.resource_type
                in {
                    "Deployment",
                    "StatefulSet",
                    "DaemonSet",
                }
                and (res.logical_name == cand.name or res.logical_name == posixpath.basename(root))
            ):
                k8s_workload = res.id
                spec_root = res.attributes.get("spec") or {}
                pod_spec = spec_root.get("template", {}).get("spec", {})
                for container in pod_spec.get("containers") or []:
                    if isinstance(container, dict):
                        for cp in container.get("ports") or []:
                            if isinstance(cp, dict) and str(cp.get("containerPort", "")).isdigit():
                                k8s_ports.append(int(cp["containerPort"]))

        # Scan endpoints in this service's directory
        svc_endpoints: list[ApiEndpoint] = []
        for path, text in sorted(snapshot.files.items()):
            in_svc = (root == "." and "/" not in path) or path.startswith(root.rstrip("/") + "/")
            if not in_svc:
                continue
            if snapshot.kinds.get(path) in {Kind.SOURCE, Kind.ENTRY}:
                svc_endpoints.extend(parse_code_endpoints(svc_id, path, text))
        endpoints.extend(svc_endpoints)

        # Extract internal / external service communication hints from env & compose
        external_urls: list[str] = []
        for path, text in sorted(snapshot.files.items()):
            in_svc = (root == "." and "/" not in path) or path.startswith(root.rstrip("/") + "/")
            if in_svc and snapshot.kinds.get(path) in {
                Kind.ENV_EXAMPLE,
                Kind.ENV_FILE,
                Kind.APP_CONFIG,
            }:
                for um in _URL_ENV_RE.finditer(text):
                    host = um.group(1)
                    if host not in {"localhost", "127.0.0.1", "0.0.0.0"}:  # noqa: S104
                        external_urls.append(um.group(0)[:120])

        epistemic = EpistemicStatus.UNCERTAIN
        if cand.port is not None:
            if cand.port_source and cand.port_source.startswith("suggested by "):
                epistemic = EpistemicStatus.LLM_INFERRED
            elif cand.port_source and cand.port_source.endswith(" default"):
                epistemic = EpistemicStatus.FACT_STATIC_INFERRED
            else:
                epistemic = EpistemicStatus.FACT_DIRECT

        health_list = [cand.health] if cand.health else []
        for ep in svc_endpoints:
            if "health" in ep.path.lower() and ep.path not in health_list:
                health_list.append(ep.path)

        services.append(
            NormalizedService(
                id=svc_id,
                name=cand.name,
                root=root,
                service_type=cand.service_type,
                language=cand.language,
                framework=cand.framework,
                static_site=cand.static_site,
                needs_build=cand.needs_build,
                dockerfile=cand.dockerfile,
                docker_user=df.final_user if df else None,
                docker_expose_ports=df.expose_ports if df else [],
                compose_service=cand.compose_name,
                compose_depends_on=comp_spec.depends_on if comp_spec else [],
                compose_host_ports=[p.host_port for p in comp_spec.ports if p.host_port is not None]
                if comp_spec
                else [],
                compose_container_ports=[p.container_port for p in comp_spec.ports]
                if comp_spec
                else [],
                k8s_workload=k8s_workload,
                k8s_container_ports=k8s_ports,
                listener_port=cand.port,
                listener_port_category=_port_category_from_source(cand.port_source),
                listener_epistemic=epistemic,
                health_endpoints=health_list,
                internal_deps=[
                    d.name
                    for d in facts.dependencies
                    if directory_of(d.manifest_path) == root and not d.dev_only
                ][:50],
                external_urls=sorted(set(external_urls))[:20],
                data_store_refs=sorted(facts.data_stores),
            )
        )

    # Env bindings with supplied_in cross-check
    supplied_map: dict[str, list[str]] = {}
    for _, cspec in compose_services.values():
        for k in cspec.environment:
            supplied_map.setdefault(k, []).append(f"compose:{cspec.name}")
    for path, text in sorted(snapshot.files.items()):
        if snapshot.kinds.get(path) in {Kind.ENV_EXAMPLE, Kind.ENV_FILE}:
            for line in text.splitlines():
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k = s.removeprefix("export ").split("=", 1)[0].strip()
                    supplied_map.setdefault(k, []).append(path)
    for res in iac_resources:
        if res.iac_source == "kubernetes" and res.resource_type in {"Deployment", "StatefulSet"}:
            containers = (
                (res.attributes.get("spec") or {})
                .get("template", {})
                .get("spec", {})
                .get("containers", [])
            )
            for c in containers if isinstance(containers, list) else []:
                if isinstance(c, dict):
                    for ev in c.get("env") or []:
                        if isinstance(ev, dict) and ev.get("name"):
                            supplied_map.setdefault(str(ev["name"]), []).append(res.id)
        if res.resource_type in {"aws_ecs_task_definition", "AWS::ECS::TaskDefinition"}:
            raw_json = str(res.attributes)
            for k in facts.env_vars:
                if k in raw_json:
                    supplied_map.setdefault(k, []).append(res.id)

    env_bindings = [
        EnvBinding(
            name=name,
            required=ev.required,
            is_sensitive_name=bool(SENSITIVE_KEY.search(name)),
            referenced_in=[ev.referenced_in] if ev.referenced_in else [],
            supplied_in=sorted(set(supplied_map.get(name, []))),
        )
        for name, ev in sorted(facts.env_vars.items())
    ]

    # Attach endpoint protocol hints if gRPC detected
    for ep in endpoints:
        if ep.protocol is ProtocolKind.GRPC:
            for svc in services:
                if svc.id == ep.service_id:
                    svc.listener_epistemic = EpistemicStatus.FACT_DIRECT

    return CloudPilotIR(
        repo_name=facts.repo_name,
        sub_path=sub_path,
        inventory=inventory,
        services=services,
        endpoints=endpoints,
        env_bindings=env_bindings,
        iac_resources=iac_resources,
        unresolved_indirections=unresolved_indirections,
    )
