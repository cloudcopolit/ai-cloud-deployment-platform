"""Stage-aware Dockerfile and full Docker Compose deterministic parsers."""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from cloudpilot_ai.analysis.detect_infra import _ComposeLoader


@dataclass(frozen=True)
class ParsedDockerfile:
    path: str
    stages: list[str]
    final_base_image: str
    final_user: str | None
    expose_ports: list[int]
    cmd: str | None
    healthcheck_path: str | None
    copy_sources: list[str]
    env_keys: list[str]


@dataclass(frozen=True)
class ComposePortMapping:
    host_ip: str | None
    host_port: int | None
    container_port: int
    protocol: str = "tcp"


@dataclass
class ParsedComposeService:
    name: str
    build_context: str | None = None
    dockerfile: str | None = None
    image: str | None = None
    ports: list[ComposePortMapping] = field(default_factory=list)
    expose_ports: list[int] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    environment: dict[str, str | None] = field(default_factory=dict)
    networks: list[str] = field(default_factory=list)
    healthcheck_test: str | None = None


def parse_dockerfile(path: str, text: str) -> ParsedDockerfile:
    """Parse a Dockerfile, isolating the final stage for runtime attributes."""
    raw_lines = text.splitlines()
    stages: list[str] = []
    stage_lines: list[list[str]] = []
    current: list[str] = []
    for line in raw_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"(?i)^FROM\s+(?:--platform=\S+\s+)?(\S+)", stripped)
        if m:
            if current:
                stage_lines.append(current)
            stages.append(m.group(1))
            current = [stripped]
        else:
            current.append(stripped)
    if current:
        stage_lines.append(current)

    final_lines = stage_lines[-1] if stage_lines else []
    final_user: str | None = None
    expose_ports: list[int] = []
    cmd: str | None = None
    healthcheck_path: str | None = None
    copy_sources: list[str] = []
    env_keys: list[str] = []

    for line in final_lines:
        if m := re.match(r"(?i)^USER\s+(\S+)", line):
            final_user = m.group(1)
        elif m := re.match(r"(?i)^EXPOSE\s+(.+)$", line):
            for tok in m.group(1).split():
                num = tok.split("/")[0]
                if num.isdigit() and 0 < int(num) < 65536:
                    expose_ports.append(int(num))
        elif m := re.match(r"(?i)^(?:CMD|ENTRYPOINT)\s+(.+)$", line):
            cmd = m.group(1).strip()
        elif re.match(r"(?i)^HEALTHCHECK\s+", line):
            hm = re.search(r"(/[\w./-]*health[\w./-]*|/readyz|/livez|/status)", line, re.I)
            if hm:
                healthcheck_path = hm.group(1)
        elif m := re.match(r"(?i)^ENV\s+([A-Za-z_][A-Za-z0-9_]*)", line):
            env_keys.append(m.group(1))
        elif m := re.match(r"(?i)^COPY\s+(?:--from=\S+\s+)?(?:--chown=\S+\s+)?(.+)$", line):
            parts = m.group(1).split()
            if len(parts) >= 2 and "--from=" not in line:
                for src in parts[:-1]:
                    if not src.startswith("-"):
                        copy_sources.append(posixpath.normpath(src))

    return ParsedDockerfile(
        path=path,
        stages=stages,
        final_base_image=stages[-1] if stages else "",
        final_user=final_user,
        expose_ports=expose_ports,
        cmd=cmd,
        healthcheck_path=healthcheck_path,
        copy_sources=copy_sources,
        env_keys=env_keys,
    )


def _parse_compose_port_entry(item: Any) -> ComposePortMapping | None:
    if isinstance(item, dict):
        target = item.get("target")
        published = item.get("published")
        proto = str(item.get("protocol") or "tcp").lower()
        if target is not None and str(target).isdigit():
            return ComposePortMapping(
                host_ip=str(item.get("host_ip")) if item.get("host_ip") else None,
                host_port=int(str(published))
                if published is not None and str(published).isdigit()
                else None,
                container_port=int(str(target)),
                protocol=proto,
            )
        return None
    raw = str(item).strip()
    proto = "tcp"
    if "/" in raw:
        raw, proto = raw.rsplit("/", 1)
        proto = proto.lower()
    parts = raw.split(":")
    if len(parts) == 1 and parts[0].isdigit():
        return ComposePortMapping(
            host_ip=None, host_port=None, container_port=int(parts[0]), protocol=proto
        )
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return ComposePortMapping(
            host_ip="0.0.0.0",  # noqa: S104 - parsed Compose default bind representation
            host_port=int(parts[0]),
            container_port=int(parts[1]),
            protocol=proto,
        )
    if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
        return ComposePortMapping(
            host_ip=parts[0] or "0.0.0.0",  # noqa: S104
            host_port=int(parts[1]),
            container_port=int(parts[2]),
            protocol=proto,
        )
    return None


def parse_compose_file(path: str, text: str) -> dict[str, ParsedComposeService]:
    """Parse a Docker Compose YAML file into structured service specs."""
    try:
        data = yaml.load(text, Loader=_ComposeLoader)  # noqa: S506
    except yaml.YAMLError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("services"), dict):
        return {}
    out: dict[str, ParsedComposeService] = {}
    for name, spec in data["services"].items():
        if not isinstance(spec, dict):
            continue
        svc = ParsedComposeService(name=str(name))
        build = spec.get("build")
        if isinstance(build, str):
            svc.build_context = build
        elif isinstance(build, dict):
            svc.build_context = str(build.get("context") or ".")
            if build.get("dockerfile"):
                svc.dockerfile = str(build["dockerfile"])
        if spec.get("image"):
            svc.image = str(spec["image"])
        for p in spec.get("ports") or []:
            parsed = _parse_compose_port_entry(p)
            if parsed:
                svc.ports.append(parsed)
        for ep in spec.get("expose") or []:
            num = str(ep).split("/")[0]
            if num.isdigit():
                svc.expose_ports.append(int(num))
        deps = spec.get("depends_on")
        if isinstance(deps, (list, dict)):
            svc.depends_on = [str(d) for d in deps]
        env = spec.get("environment")
        if isinstance(env, dict):
            svc.environment = {str(k): (None if v is None else str(v)) for k, v in env.items()}
        elif isinstance(env, list):
            for item in env:
                k, _, v = str(item).partition("=")
                svc.environment[k] = v if _ else None
        nets = spec.get("networks")
        if isinstance(nets, (list, dict)):
            svc.networks = [str(n) for n in nets]
        hc = spec.get("healthcheck")
        if isinstance(hc, dict) and hc.get("test") is not None:
            test_val = hc["test"]
            svc.healthcheck_test = (
                json.dumps(test_val) if isinstance(test_val, list) else str(test_val)
            )
        out[svc.name] = svc
    return out
