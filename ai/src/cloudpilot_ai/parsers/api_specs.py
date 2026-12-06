"""API contract & route parsers (OpenAPI/Swagger, gRPC .proto, and framework route decorators)."""

from __future__ import annotations

import json
import re

import yaml

from cloudpilot_ai.models.cir import ApiEndpoint
from cloudpilot_ai.ontology import ProtocolKind

_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}

_ROUTE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "fastapi",
        re.compile(r"""@(?:app|router)\.(get|post|put|patch|delete)\(\s*["'](/[^"']*)["']""", re.I),
    ),
    (
        "flask",
        re.compile(r"""@(?:app|bp|\w+_bp)\.route\(\s*["'](/[^"']*)["']"""),
    ),
    (
        "express",
        re.compile(r"""\b(?:app|router)\.(get|post|put|patch|delete)\(\s*["'](/[^"']*)["']"""),
    ),
    (
        "nest",
        re.compile(r"""@(Get|Post|Put|Patch|Delete)\(\s*["']?([^"')]+)?["']?\s*\)"""),
    ),
    (
        "spring",
        re.compile(
            r"""@(Get|Post|Put|Patch|Delete|Request)Mapping\(\s*(?:value\s*=\s*)?["'](/[^"']*)["']"""
        ),
    ),
    (
        "gin",
        re.compile(r"""\b(?:r|router|group)\.(GET|POST|PUT|PATCH|DELETE)\(\s*["'](/[^"']*)["']"""),
    ),
)


def parse_openapi_endpoints(service_id: str, file_path: str, text: str) -> list[ApiEndpoint]:
    """Extract declared endpoints from OpenAPI 3.x or Swagger 2.0 JSON/YAML."""
    try:
        data = json.loads(text) if file_path.lower().endswith(".json") else yaml.safe_load(text)
    except (ValueError, yaml.YAMLError):
        return []
    if not isinstance(data, dict) or ("openapi" not in data and "swagger" not in data):
        return []
    paths = data.get("paths")
    if not isinstance(paths, dict):
        return []
    endpoints: list[ApiEndpoint] = []
    for route, ops in paths.items():
        if not isinstance(ops, dict):
            continue
        for method in ops:
            if str(method).lower() in _HTTP_METHODS:
                endpoints.append(
                    ApiEndpoint(
                        service_id=service_id,
                        method=str(method).upper(),
                        path=str(route),
                        protocol=ProtocolKind.HTTP,
                        file_path=file_path,
                        source="openapi",
                    )
                )
    return endpoints


def parse_proto_endpoints(service_id: str, file_path: str, text: str) -> list[ApiEndpoint]:
    """Extract gRPC service/rpc declarations from .proto files."""
    endpoints: list[ApiEndpoint] = []
    svc_name = "Service"
    for idx, line in enumerate(text.splitlines(), start=1):
        if m := re.match(r"^\s*service\s+(\w+)", line):
            svc_name = m.group(1)
        elif m := re.match(r"^\s*rpc\s+(\w+)", line):
            endpoints.append(
                ApiEndpoint(
                    service_id=service_id,
                    method="RPC",
                    path=f"/{svc_name}/{m.group(1)}",
                    protocol=ProtocolKind.GRPC,
                    file_path=file_path,
                    line=idx,
                    source="grpc",
                )
            )
    return endpoints


def parse_code_endpoints(service_id: str, file_path: str, text: str) -> list[ApiEndpoint]:
    """Extract HTTP route declarations from source files via bounded regexes."""
    endpoints: list[ApiEndpoint] = []
    for source, pattern in _ROUTE_PATTERNS:
        for m in pattern.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            if m.lastindex == 2:
                method = (m.group(1) or "ANY").upper()
                path = m.group(2) or "/"
            else:
                method = "GET"
                path = m.group(1) or "/"
            if not path.startswith("/"):
                path = "/" + path
            endpoints.append(
                ApiEndpoint(
                    service_id=service_id,
                    method=method,
                    path=path,
                    protocol=ProtocolKind.HTTP,
                    file_path=file_path,
                    line=line,
                    source=source,
                )
            )
    return endpoints[:100]
