"""Rules a plan has to pass before anybody can approve it, checked against what the server last
said about itself."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.deploy.policy import Check
from app.servers.facts import SUPPORTED, Facts, is_supported

FREE_DISK_GB = 5
# for the system, Docker and the proxy
SYSTEM_MB = 384
DATABASE_MB, CACHE_MB = 512, 128


def needed_memory(plan: Mapping[str, Any]) -> int:
    services = sum(s["memory_mb"] * s["copies"] for s in plan["services"])
    return services + (DATABASE_MB if plan["database"] else 0) + (CACHE_MB if plan["cache"] else 0)


def _system(facts: Facts) -> Check:
    if is_supported(facts):
        return Check("system", True, f"{facts.os_name} on {facts.arch} is supported.")
    known = ", ".join(f"{name} {'/'.join(versions)}" for name, versions in SUPPORTED.items())
    return Check(
        "system", False, f"{facts.os_name} on {facts.arch} is not supported. Supported: {known}."
    )


def _memory(plan: Mapping[str, Any], others: Sequence[Mapping[str, Any]], facts: Facts) -> Check:
    mine, theirs = needed_memory(plan), sum(needed_memory(o) for o in others)
    room = facts.memory_mb - SYSTEM_MB - theirs
    text = f"needs up to {mine} MB of memory; the server has {max(room, 0)} MB for it"
    if theirs:
        text += f" next to {len(others)} other environment{'s' if len(others) > 1 else ''}"
    if mine <= room:
        return Check("memory", True, f"The environment {text}.")
    return Check(
        "memory",
        False,
        f"The environment {text}. Choose smaller services in its settings, or a larger server.",
    )


def _disk(facts: Facts) -> Check:
    enough = facts.disk_free_gb >= FREE_DISK_GB
    text = f"{facts.disk_free_gb:.0f} GB of the disk are free"
    return Check(
        "disk", enough, f"{text}." if enough else f"{text}; builds need at least {FREE_DISK_GB} GB."
    )


def _ports(plan: Mapping[str, Any], facts: Facts) -> Check:
    if not plan["site"]["routes"]:
        return Check("ports", True, "Nothing of this environment is open to the network.")
    ports = (80, 443) if plan["site"]["domain"] else (plan["site"]["port"],)
    taken = [f"{port} by {user}" for port in ports if (user := facts.used_by(port))]
    if not taken:
        return Check("ports", True, f"Free for the proxy: {' and '.join(map(str, ports))}.")
    return Check(
        "ports",
        False,
        f"Already in use: port {', port '.join(taken)}. Stop that program, or let it pass "
        "requests on to CloudPilot's port: remove the domain here and deploy again.",
    )


def _database(plan: Mapping[str, Any], before: Mapping[str, Any] | None) -> Check | None:
    now, was = plan["database"], (before or {}).get("database")
    if not (now and was):
        return None
    if now["engine"] == was["engine"]:
        return Check("database", True, "The database keeps its data.")
    return Check(
        "database",
        False,
        f"The environment has a {was['engine']} database and the design wants {now['engine']}. "
        "CloudPilot does not move data between them; use a new environment.",
    )


def check(
    plan: Mapping[str, Any],
    facts: Facts,
    *,
    before: Mapping[str, Any] | None,
    others: Sequence[Mapping[str, Any]],
    unsealed: Sequence[str],
) -> list[Check]:
    """``others`` are the live plans of the server's other environments, ``unsealed`` the secrets
    whose value this server cannot read."""
    docker = (
        Check("docker", True, f"Docker {facts.docker} is there.")
        if facts.docker
        else Check("docker", True, "Docker is missing and will be installed first.")
    )
    secrets = (
        Check(
            "secrets",
            False,
            f"This server cannot read {', '.join(unsealed)}. Enter the value again.",
        )
        if unsealed
        else Check("secrets", True, "Every secret is sealed for this server only.")
    )
    found = [_system(facts), docker, _memory(plan, others, facts), _disk(facts)]
    found += [_ports(plan, facts), secrets]
    if database := _database(plan, before):
        found.append(database)
    return found
