"""What a web-app plan means for the OpenTofu stack: the part of its input that follows from the
design and not from an environment's size. Used by deployments and by the export."""

from __future__ import annotations

import re
import shlex
from typing import Any

from cloudpilot_ai.contracts import ArchitecturePlan, Component, ComponentType

_NEEDS_SHELL = re.compile(r"[$`|&;<>*?~()]")


def parts(plan: ArchitecturePlan, kind: ComponentType) -> list[Component]:
    return [c for c in plan.components if c.type is kind]


def part(plan: ArchitecturePlan, kind: ComponentType) -> Component | None:
    return next(iter(parts(plan, kind)), None)


def command_list(command: str) -> list[str]:
    """A shell only where the command needs one: small images have none."""
    return ["sh", "-c", f"exec {command}"] if _NEEDS_SHELL.search(command) else shlex.split(command)


def pairs(value: object, sign: str = "=") -> dict[str, str]:
    """``["A=1", "B=2"]`` of a component's settings as a mapping."""
    items = value if isinstance(value, list) else []
    return {k: v for k, _, v in (str(item).partition(sign) for item in items)}


def words(value: object) -> list[str] | None:
    return [str(v) for v in value] if isinstance(value, list) and value else None


def is_one_of_many(component: Component) -> bool:
    """A container of an application of many: it says itself what it is told."""
    return component.config.get("role") is not None


def runs_alone(component: Component) -> bool:
    """One copy is enough and two would be wrong: a worker, a store, a job."""
    role = component.config.get("role")
    return component.config.get("path", "/") is None if role is None else role != "service"


def _one_of_many(component: Component) -> dict[str, Any]:
    config, role = component.config, component.config.get("role")
    names = words(config.get("names")) or [component.id]
    return {
        "port": config.get("container_port") if role != "job" else None,
        "path": config.get("path"),
        "own_address": bool(config.get("own_address")),
        "health_path": str(config.get("health_path") or "/"),
        "health_known": config.get("health_known") is not False,
        "command": words(config.get("arguments")),
        "entrypoint": words(config.get("entrypoint")),
        "health_command": words(config.get("health_command")),
        "wired": True,
        "job": role == "job",
        "seen_as": names[0] if config.get("ports") and role != "job" else None,
        "ports": {}
        if role == "job"
        else {seen: int(number) for seen, number in pairs(config.get("ports"), ":").items()},
        "folders": {
            re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:40] or "data": path
            for name, path in pairs(config.get("volumes"), ":").items()
        },
        # texts with gaps for the variables of a person; the deployment fills them
        "environment": pairs(config.get("environment")),
    }


def containers(plan: ArchitecturePlan) -> dict[str, dict[str, Any]]:
    """Input of every container by name, without its image and its size."""
    found = {}
    for component in parts(plan, ComponentType.ECS_SERVICE):
        if is_one_of_many(component):
            found[component.id] = _one_of_many(component)
            continue
        config = component.config
        path = config.get("path", "/")  # plans from before several services had no path
        command = config.get("command")
        found[component.id] = {
            "port": config.get("container_port") if path else None,
            "path": path,
            "strip_path": bool(config.get("strip_path")),
            "health_path": str(config.get("health_path") or "/"),
            # a design from before this was asked counts as known, as it did then
            "health_known": config.get("health_known") is not False,
            "command": command_list(str(command)) if command else None,
        }
    return found


def start_order(plan: ArchitecturePlan) -> dict[str, list[str]]:
    """What has to work before each container starts, for the first release. A circle, which no
    description should have, is cut where it closes."""
    wanted = {
        c.id: [str(a) for a in words(c.config.get("after")) or []]
        for c in parts(plan, ComponentType.ECS_SERVICE)
    }
    done: list[str] = []

    def visit(name: str, above: tuple[str, ...]) -> None:
        if name in done or name not in wanted:
            return
        wanted[name] = [a for a in wanted[name] if a in wanted and a not in (*above, name)]
        for other in wanted[name]:
            visit(other, (*above, name))
        done.append(name)

    for name in wanted:
        visit(name, ())
    return {name: after for name, after in wanted.items() if after}


def image_owner(component: Component) -> str:
    """Name of the repository's service whose image this container runs."""
    return str(component.config.get("image_of") or component.serves_service)
