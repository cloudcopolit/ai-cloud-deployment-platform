"""Manifests of Kubernetes as the same description that Compose files give. Templates of Helm are
not read: without their values they say nothing certain."""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from cloudpilot_ai.analysis.facts import Facts, directory_of, line_of
from cloudpilot_ai.analysis.files import Kind, in_non_service_dir
from cloudpilot_ai.analysis.topology.compose import load_yaml
from cloudpilot_ai.analysis.topology.raw import Gaps, Mount, Raw, is_secret

Doc = dict[str, Any]
RUNS = {"Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "Pod", "ReplicaSet"}
OVERLAY = re.compile(
    r"(^|/)(overlays?|components?|patches|charts?|templates|istio[\w-]*)(/|$)", re.I
)
_UNITS = {"": 1 / 1048576, "ki": 1 / 1024, "mi": 1, "gi": 1024, "k": 1 / 1048.576, "m": 0.9537}
_UNITS |= {"g": 953.7}


@dataclass
class _Cluster:
    runs: list[tuple[str, int, Doc]] = field(default_factory=list)
    services: list[Doc] = field(default_factory=list)
    config: dict[str, dict[str, str]] = field(default_factory=dict)
    secrets: dict[str, dict[str, str]] = field(default_factory=dict)
    entrances: set[str] = field(default_factory=set)  # services an Ingress leads to


def _dict(value: Any) -> Doc:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _objects(facts: Facts, path: str) -> Iterator[tuple[int, Doc]]:
    text = facts.snapshot.text(path)
    if not text or "{{" in text or "kind:" not in text:
        return
    for doc in load_yaml(text):
        for item in _list(_dict(doc).get("items")) or [doc]:
            if isinstance(item, dict) and item.get("kind"):
                name = str(_dict(item.get("metadata")).get("name", ""))
                kind = re.search(
                    rf"(?ms)^kind:\s*{re.escape(str(item['kind']))}\b.*?^\s+name:\s*[\"']?{re.escape(name)}\b",
                    text,
                )
                yield (line_of(text, kind.start()) if kind else 1), item


def folders_of_manifests(facts: Facts) -> list[tuple[str, int]]:
    """Folders with manifests and how many containers each describes, the fullest first."""
    found: dict[str, set[str]] = {}
    for path in facts.snapshot.of_kind(Kind.K8S):
        if in_non_service_dir(path) or OVERLAY.search(path):
            continue
        for _, item in _objects(facts, path):
            if item["kind"] in RUNS:
                name = str(_dict(item.get("metadata")).get("name"))
                found.setdefault(directory_of(path), set()).add(name)
    release = re.compile(r"(^|/)(releases?|dist)(/|$)")
    ranked = sorted(found, key=lambda f: (-len(found[f]), bool(release.search(f)), f))
    return [(folder, len(found[folder])) for folder in ranked]


def _collect(facts: Facts, folder: str) -> _Cluster:
    cluster = _Cluster()
    for path in facts.snapshot.of_kind(Kind.K8S):
        if directory_of(path) != folder:
            continue
        for line, item in _objects(facts, path):
            kind, name = item["kind"], str(_dict(item.get("metadata")).get("name", ""))
            if kind in RUNS:
                cluster.runs.append((path, line, item))
            elif kind == "Service":
                cluster.services.append(item)
            elif kind == "ConfigMap":
                cluster.config[name] = {k: str(v) for k, v in _dict(item.get("data")).items()}
            elif kind == "Secret":
                cluster.secrets[name] = _secret_data(item)
            elif kind in {"Ingress", "HTTPRoute", "VirtualService", "Gateway"}:
                cluster.entrances |= _led_to(item)
    return cluster


def _secret_data(item: Doc) -> dict[str, str]:
    data = {k: str(v) for k, v in _dict(item.get("stringData")).items()}
    for key, value in _dict(item.get("data")).items():
        try:
            data[key] = base64.b64decode(str(value), validate=True).decode()
        except (binascii.Error, UnicodeDecodeError, ValueError):
            data[key] = ""
    return data


def _led_to(value: Any) -> set[str]:
    """Names of the services anywhere inside an Ingress or a route."""
    found: set[str] = set()
    if isinstance(value, dict):
        backend = value.get("service")
        if isinstance(backend, dict) and backend.get("name"):
            found.add(str(backend["name"]))
        for key in ("serviceName", "host"):
            if isinstance(value.get(key), str) and "." not in value[key]:
                found.add(value[key])
        for reference in _list(value.get("backendRefs")):
            found.add(str(_dict(reference).get("name", "")))
        for inner in value.values():
            found |= _led_to(inner)
    elif isinstance(value, list):
        for inner in value:
            found |= _led_to(inner)
    return found


def _memory(container: Doc) -> int | None:
    resources = _dict(container.get("resources"))
    limit = _dict(resources.get("limits")).get("memory")
    said = str(limit or _dict(resources.get("requests")).get("memory") or "")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([kmg]i?)?", said.lower())
    return max(1, round(float(match[1]) * _UNITS[match[2] or ""])) if match else None


def _environment(container: Doc, cluster: _Cluster, raw: Raw, gaps: Gaps) -> None:
    def put(name: str, value: str, *, hidden: bool = False) -> None:
        connection = "://" in value
        if hidden or (is_secret(name, value) and not connection):
            key = gaps.literal.setdefault(value, name) if value else name
            if value:
                gaps.with_default.add(key)
            raw.environment[name] = f"${{{key}}}"
        else:
            # $(NAME) stands for another variable of the same container
            raw.environment[name] = re.sub(
                r"\$\((\w+)\)", lambda m: raw.environment.get(m[1], ""), value
            )

    for source in _list(container.get("envFrom")):
        for name, value in cluster.config.get(
            str(_dict(_dict(source).get("configMapRef")).get("name")), {}
        ).items():
            put(name, value)
        for name, value in cluster.secrets.get(
            str(_dict(_dict(source).get("secretRef")).get("name")), {}
        ).items():
            put(name, value, hidden=True)
    for item in _list(container.get("env")):
        name, origin = str(_dict(item).get("name", "")), _dict(_dict(item).get("valueFrom"))
        if not name:
            continue
        if not origin:
            value = item.get("value")
            put(name, "" if value is None else str(value))
            continue
        config = _dict(origin.get("configMapKeyRef"))
        secret = _dict(origin.get("secretKeyRef"))
        if config:
            put(
                name,
                cluster.config.get(str(config.get("name")), {}).get(str(config.get("key")), ""),
            )
        elif secret:
            if secret.get("optional"):
                raw.accepts.add(name)
            else:
                known = cluster.secrets.get(str(secret.get("name")), {})
                put(name, known.get(str(secret.get("key")), ""), hidden=True)


def _probe(container: Doc, raw: Raw, numbers: dict[str, int]) -> None:
    for kind in ("readinessProbe", "livenessProbe", "startupProbe"):
        probe = _dict(container.get(kind))
        http, command = _dict(probe.get("httpGet")), _dict(probe.get("exec")).get("command")
        if http and raw.health_path is None:
            raw.health_path = str(http.get("path") or "/")
            port = http.get("port")
            number = numbers.get(str(port), port if isinstance(port, int) else 0)
            if number and number not in raw.ports.values():
                raw.ports[number] = number
        elif isinstance(command, list) and raw.health is None:
            raw.health = ["CMD", *(str(c) for c in command)]


def _mounts(pod: Doc, container: Doc, item: Doc) -> list[Mount]:
    claims = {
        str(v.get("name")): str(_dict(v.get("persistentVolumeClaim")).get("claimName"))
        for v in _list(pod.get("volumes"))
        if _dict(v).get("persistentVolumeClaim")
    }
    for template in _list(_dict(item.get("spec")).get("volumeClaimTemplates")):
        name = str(_dict(_dict(template).get("metadata")).get("name"))
        claims[name] = name
    return [
        Mount(claims[str(m.get("name"))], str(m.get("mountPath")), "volume")
        for m in _list(container.get("volumeMounts"))
        if str(_dict(m).get("name")) in claims
    ]


def read_manifests(facts: Facts, folder: str) -> tuple[list[Raw], Gaps]:
    gaps, cluster, found = Gaps({}), _collect(facts, folder), []
    for path, line, item in cluster.runs:
        kind, name = item["kind"], str(_dict(item.get("metadata")).get("name", ""))
        spec = _dict(item.get("spec"))
        if kind == "CronJob":
            spec = _dict(_dict(spec.get("jobTemplate")).get("spec"))
        template = item if kind == "Pod" else _dict(spec.get("template"))
        pod = _dict(template.get("spec"))
        labels = _dict(_dict(template.get("metadata")).get("labels"))
        container = next((c for c in _list(pod.get("containers")) if isinstance(c, dict)), None)
        if not name or container is None:
            continue
        raw = Raw(name, facts.evidence(path, "k8s_workload", line))
        raw.image = str(container.get("image") or "") or None
        if isinstance(container.get("command"), list):
            raw.entrypoint = [str(c) for c in container["command"]]
        if isinstance(container.get("args"), list):
            raw.command = [str(c) for c in container["args"]]
        _environment(container, cluster, raw, gaps)
        numbers = {}
        for port in _list(container.get("ports")):
            number = _dict(port).get("containerPort")
            if isinstance(number, int) and _dict(port).get("protocol", "TCP") == "TCP":
                raw.ports[number] = number
                numbers[str(port.get("name", number))] = number
        _probe(container, raw, numbers)
        raw.memory_mb = _memory(container)
        raw.mounts = _mounts(pod, container, item)
        raw.ends, raw.scheduled = kind in {"Job", "CronJob"}, kind == "CronJob"
        for service in cluster.services:
            selector = _dict(_dict(service.get("spec")).get("selector"))
            if not selector or any(labels.get(k) != v for k, v in selector.items()):
                continue
            _seen_through(service, raw, numbers, cluster.entrances)
        found.append(raw)
    return found, gaps


def _seen_through(service: Doc, raw: Raw, numbers: dict[str, int], entrances: set[str]) -> None:
    """Other containers know a workload by the name and the ports of its Service."""
    name, spec = str(_dict(service.get("metadata")).get("name", "")), _dict(service.get("spec"))
    if name:
        raw.aliases.add(name)
    if spec.get("type") in {"LoadBalancer", "NodePort"} or name in entrances:
        raw.published = True
    for port in _list(spec.get("ports")):
        seen, target = _dict(port).get("port"), _dict(port).get("targetPort")
        number = numbers.get(str(target), target if isinstance(target, int) else seen)
        if isinstance(seen, int) and isinstance(number, int):
            if raw.ports.get(number) == number and seen != number:
                del raw.ports[number]
            raw.ports[seen] = number
