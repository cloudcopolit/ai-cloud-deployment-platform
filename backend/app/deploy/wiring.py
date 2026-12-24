"""What each container of an application of many is told. The design holds texts with gaps; a person
filled some of them with variables of the environment, and the stack knows the rest."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.stack_inputs import parts, words

from app.models import EnvironmentVariable

GAP = re.compile(r"\$\{([A-Za-z_]\w*)(-?)\}")


def gaps_of(plan: ArchitecturePlan) -> dict[str, set[str]]:
    """Names a person may fill, and the containers that read each."""
    found: dict[str, set[str]] = {}
    for component in parts(plan, ComponentType.ECS_SERVICE):
        for item in words(component.config.get("environment")) or []:
            for gap in GAP.finditer(item.partition("=")[2]):
                found.setdefault(gap[1], set()).add(component.id)
    return found


def mixed_secrets(plan: ArchitecturePlan, secrets: set[str]) -> list[tuple[str, str]]:
    """Texts that hold a secret of a person beside something else. A task cannot put a secret into a
    longer text, so the whole text has to be the secret: (container, variable)."""
    found = []
    for component in parts(plan, ComponentType.ECS_SERVICE):
        for item in words(component.config.get("environment")) or []:
            name, _, text = item.partition("=")
            if name in secrets or GAP.fullmatch(text):
                continue
            if any(gap[1] in secrets for gap in GAP.finditer(text)):
                found.append((component.id, name))
    return found


def wire(
    plan: ArchitecturePlan,
    inputs: dict[str, dict[str, Any]],
    variables: Sequence[EnvironmentVariable],
) -> dict[str, dict[str, Any]]:
    plain = {v.name: v.plain_value or "" for v in variables if v.kind == "plain"}
    secrets = {v.name for v in variables if v.kind == "secret"}
    components = {c.id: c for c in parts(plan, ComponentType.ECS_SERVICE)}
    mentioned = set(gaps_of(plan))
    for name, given in inputs.items():
        if given.get("wired"):
            mentioned |= given["environment"].keys()
            mentioned |= set(words(components[name].config.get("accepts")) or [])
    # a variable that no description knows is for the whole application
    for_all = (plain.keys() | secrets) - mentioned
    found = {}
    for name, given in inputs.items():
        if not given.get("wired"):
            found[name] = given
            continue
        config = components[name].config
        own = set(words(config.get("accepts")) or []) & (plain.keys() | secrets)
        own |= for_all if config.get("role") in {"service", "worker"} else set()
        texts = given["environment"] | {n: f"${{{n}}}" for n in sorted(own)}
        found[name] = {**given, **_filled(texts, plain, secrets)}
    return found


def _filled(
    texts: Mapping[str, str], plain: Mapping[str, str], secrets: set[str]
) -> dict[str, Any]:
    """A variable with the container's own name for it wins over what the design says."""
    environment: dict[str, str] = {}
    from_secret: dict[str, str] = {}
    for name, text in texts.items():
        if name in secrets:
            from_secret[name] = name
        elif name in plain:
            environment[name] = plain[name]
        elif (whole := GAP.fullmatch(text)) and whole[1] in secrets:
            from_secret[name] = whole[1]
        elif whole and whole[1] not in plain:
            if whole[2]:  # it may stay empty, and says so to the container
                environment[name] = ""
        elif not any(gap[1] in secrets for gap in GAP.finditer(text)):
            environment[name] = GAP.sub(lambda gap: plain.get(gap[1], ""), text)
    return {"environment": environment, "secrets": from_secret}
