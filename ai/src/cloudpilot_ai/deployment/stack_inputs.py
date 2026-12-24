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


def containers(plan: ArchitecturePlan) -> dict[str, dict[str, Any]]:
    """Input of every container by name, without its image and its size."""
    found = {}
    for component in parts(plan, ComponentType.ECS_SERVICE):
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


def image_owner(component: Component) -> str:
    """Name of the repository's service whose image this container runs."""
    return str(component.config.get("image_of") or component.serves_service)
