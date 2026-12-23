"""Rules a plan has to pass before anybody can approve it, checked against what the server last
said about itself."""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from app.deploy.policy import Check
from app.models import Server
from app.servers import fleet
from app.servers.facts import SUPPORTED, Facts, is_supported

FREE_DISK_GB = 5
# for the system, Docker and the proxy
SYSTEM_MB = 384
DATABASE_MB, CACHE_MB = 512, 128


def needed_memory(plan: Mapping[str, Any], server_id: uuid.UUID | str = "") -> int:
    """On the main server, or on the one with this number."""
    here = fleet.services_on(plan, server_id)
    services = sum(s["memory_mb"] * s["copies"] for s in here)
    if str(server_id) in fleet.other_ids(plan):
        return services
    return services + (DATABASE_MB if plan["database"] else 0) + (CACHE_MB if plan["cache"] else 0)


def _system(facts: Facts) -> Check:
    if is_supported(facts):
        return Check("system", True, f"{facts.os_name} on {facts.arch} is supported.")
    known = ", ".join(f"{name} {'/'.join(versions)}" for name, versions in SUPPORTED.items())
    return Check(
        "system", False, f"{facts.os_name} on {facts.arch} is not supported. Supported: {known}."
    )


def _memory(
    plan: Mapping[str, Any],
    others: Sequence[Mapping[str, Any]],
    facts: Facts,
    server_id: uuid.UUID | str,
) -> Check:
    mine = needed_memory(plan, server_id)
    theirs = sum(needed_memory(o, server_id) for o in others)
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
    ports: tuple[int, ...] = ()
    if plan["site"]["routes"]:
        ports = (80, 443) if plan["site"]["domain"] else (plan["site"]["port"],)
    if several := plan.get("fleet"):
        ports += (several["port"],)
    if not ports:
        return Check("ports", True, "Nothing of this environment is open to the network.")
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
    server_id: uuid.UUID | str = "",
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
    found = [_system(facts), docker, _memory(plan, others, facts, server_id), _disk(facts)]
    found += [_ports(plan, facts), secrets]
    if database := _database(plan, before):
        found.append(database)
    return found


# ───────────────────────── several servers ─────────────────────────
SILENT_AFTER = timedelta(minutes=10)


def _reached(main: Server, plan: Mapping[str, Any]) -> Check:
    address = plan["fleet"]["main"]["address"]
    try:
        ipaddress.ip_address(address)
    except ValueError:
        text = f"Nobody knows where the other servers reach {main.name}. Enter an address for it."
        return Check("fleet", False, text)
    port = plan["fleet"]["port"]
    names = ", ".join(s["name"] for s in plan["fleet"]["others"])
    return Check("fleet", True, f"{names} will call {main.name} at {address}, port {port}.")


def away(servers: Sequence[Server]) -> str:
    """Those that cannot take part right now, in a sentence; empty when all are there."""
    late = datetime.now(UTC) - SILENT_AFTER
    gone = [
        s.name
        for s in servers
        if s.status != "ACTIVE" or s.last_seen_at is None or s.last_seen_at < late
    ]
    if not gone:
        return ""
    return f"{' and '.join(gone)} {'does' if len(gone) == 1 else 'do'} not call CloudPilot."


def _ready(server: Server, facts: Facts | None, arch: str) -> str:
    """Why this server cannot take part, in words; empty when it can."""
    if server.status != "ACTIVE" or facts is None:
        return "it is not connected"
    if away([server]):
        return "it has stopped calling"
    if fleet.SKILL not in facts.can:
        return "its agent is too old for this; update it with `sudo cloudpilot-agent update`"
    if facts.arch != arch:
        return f"it is {facts.arch} and the images are built for {arch}"
    return ""


def check_fleet(
    plan: Mapping[str, Any],
    main: Server,
    others: Sequence[Server],
    live: Mapping[uuid.UUID, Sequence[Mapping[str, Any]]],
) -> list[Check]:
    """What is asked of the servers next to the main one, and of the main one because of them.
    ``live`` are the plans of other environments by server."""
    known = {s.id: Facts.model_validate(s.facts) if s.facts else None for s in (main, *others)}
    mine = known[main.id]
    arch = mine.arch if mine else ""
    problems = [
        f"{s.name}: {why}" for s in (main, *others) if (why := _ready(s, known[s.id], arch))
    ]
    if problems:
        text = f"Not every server can take part. {'; '.join(problems)}."
        return [Check("fleet", False, text)]
    found = [_reached(main, plan)]
    for server in others:
        facts = known[server.id]
        assert facts is not None  # noqa: S101 - those without were refused above
        here = [_system(facts), _memory(plan, live[server.id], facts, server.id), _disk(facts)]
        found += [
            Check(f"{c.id}_{server.name}", c.passed, f"{server.name}: {c.message}") for c in here
        ]
    return found
