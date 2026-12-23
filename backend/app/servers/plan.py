"""What one environment is on a customer's own server: a complete description, never commands.
The agent turns it into containers by fixed rules, so a plan cannot mount a folder of the server,
open a port of its own or run without limits: there is no way to write that down (ADR-055).
Pure functions; nothing here talks to a server."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from cloudpilot_ai.architecture.presets import ENGINE_VERSIONS
from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.dockerfile.catalog import load_catalog
from cloudpilot_ai.deployment.dockerfile.providers.static import PORT as SITE_PORT
from cloudpilot_ai.deployment.stack_inputs import containers, image_owner, part, parts

from app.deploy.policy import PlanSummary
from app.models import Environment, EnvironmentDomain, EnvironmentVariable, Server
from app.modules.environments.settings import EnvironmentSettings
from app.servers import fleet

# 2: on several servers; an agent that does not know them refuses the plan
VERSION, FLEET_VERSION = 1, 2
MOST_COPIES = 20  # of one service on one server
FIRST_PORT = 8080
# What an earlier release brings back; the rest is the environment's as it is today
RELEASE_VARIABLES = ("environment", "sealed")
# Fargate counts CPU in 1/1024
CPU_UNITS = 1024


@dataclass(frozen=True)
class Change:
    address: str
    type: str
    action: str  # create, update, delete


def app_name(environment: Environment) -> str:
    """Name of everything the environment has on the server; it survives renaming."""
    return f"cp-{environment.id.hex[:8]}"


def image_names(environment: Environment, recipes: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Images are built on the server and stay there. The tag names the recipe, so one that
    exists already is used again."""
    app = app_name(environment)
    return {r["service"]: f"cloudpilot/{app}/{_plain(r['service'])}:{r['tag']}" for r in recipes}


def _plain(name: str) -> str:
    """Letters an image name may have; the tag keeps two names apart that become the same."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "app"


def server_variables(
    *,
    plan: ArchitecturePlan,
    settings: EnvironmentSettings,
    environment: Environment,
    server: Server,
    variables: Sequence[EnvironmentVariable],
    domain: EnvironmentDomain | None,
    platform_cidrs: Sequence[str],
    images: Mapping[str, str],
    others: Sequence[Server] = (),
) -> dict[str, Any]:
    """The same facts about a release as for AWS, under the same names (deploy/stack.py), so that
    pages and rollbacks read both alike."""
    owners = {c.id: image_owner(c) for c in parts(plan, ComponentType.ECS_SERVICE)}
    wanted = containers(plan)
    if site := part(plan, ComponentType.S3):
        # its image has a web server: on a server that is one more container
        owners[site.id] = str(site.serves_service)
        wanted[site.id] = {
            "port": SITE_PORT,
            "path": "/",
            "strip_path": False,
            "health_path": "/",
            "command": None,
        }
    services = {
        name: {
            **inputs,
            "image": images.get(owners[name]),
            **settings.size_of(name, worker=inputs["path"] is None).model_dump(),
        }
        for name, inputs in wanted.items()
    }
    database = part(plan, ComponentType.RDS)
    engine = str(database.config["engine"]) if database else None
    private = settings.access == "private"
    return {
        "services": services,
        "environment": {v.name: v.plain_value or "" for v in variables if v.kind == "plain"},
        "sealed": {v.name: v.sealed_value for v in variables if v.kind == "secret"},
        "allowed_cidrs": sorted({*settings.allowed_cidrs, *platform_cidrs}) if private else [],
        "domain": {"name": domain.name} if domain and domain.status == "ISSUED" else None,
        "database": {
            "engine": engine,
            "engine_version": ENGINE_VERSIONS[engine],
            "backup_days": settings.database.backup_days,
            "final_snapshot": settings.database.final_snapshot,
        }
        if engine
        else None,
        "cache": {} if part(plan, ComponentType.ELASTICACHE) else None,
        "grows": settings.grows,
        "server": {
            "id": str(server.id),
            "name": server.name,
            "address": server.public_address,
            "port": environment.server_port,
            "fleet": fleet.describe(server, others, environment.bridge_port or fleet.FIRST_PORT)
            if others
            else None,
        },
    }


def address_of(variables: Mapping[str, Any]) -> str:
    """Where people open the environment. The application learns it as APP_URL."""
    if domain := variables["domain"]:
        return f"https://{domain['name']}"
    host = variables["server"]["address"] or "localhost"
    host = f"[{host}]" if ":" in host else host
    return f"http://{host}:{variables['server']['port']}"


def build_plan(
    *,
    app: str,
    title: str,
    release: str,
    commit: str,
    variables: Mapping[str, Any],
    recipes: Sequence[Mapping[str, Any]],
    release_commands: Sequence[Mapping[str, str]],
    source: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """What the server gets, signed, after somebody approved exactly this."""
    catalog = load_catalog()
    services = variables["services"]
    database, cache, domain = variables["database"], variables["cache"], variables["domain"]
    images = image_of_recipes(services, recipes)
    several = variables["server"].get("fleet")
    return {
        "version": FLEET_VERSION if several else VERSION,
        "app": app,
        "title": title,
        "release": release,
        "commit": commit,
        "proxy_image": catalog.shared("server-proxy"),
        "site": {
            "url": address_of(variables),
            "domain": domain["name"] if domain else "",
            "port": 0 if domain else variables["server"]["port"],
            "allowed": list(variables["allowed_cidrs"]),
            # the longest path first: the first one that fits is taken
            "routes": sorted(
                (
                    {"path": s["path"], "strip": s["strip_path"], "service": name}
                    for name, s in services.items()
                    if s["path"]
                ),
                key=lambda r: (-len(r["path"]), r["path"]),
            ),
        },
        "source": {"sha256": source["sha256"], "size": source["size"]} if source else None,
        "builds": [
            {
                "image": images[r["service"]],
                "context": r["context"],
                "dockerfile": r["dockerfile"],
                "args": dict(r["build_args"]),
            }
            for r in recipes
        ],
        "services": [
            {
                "name": name,
                "image": s["image"],
                "command": s["command"] or [],
                "port": s["port"] or 0,
                "health_path": s["health_path"] if s["port"] else "",
                "cpus": s["cpu"] / CPU_UNITS,
                "memory_mb": s["memory"],
                **_copies(s, several, grows=bool(variables.get("grows"))),
            }
            for name, s in sorted(services.items())
        ],
        "environment": dict(variables["environment"]),
        "secrets": dict(variables["sealed"]),
        "release_commands": [dict(c) for c in release_commands],
        "database": {
            "engine": database["engine"],
            "image": catalog.shared(f"server-{database['engine']}"),
            "backup_days": database["backup_days"],
        }
        if database
        else None,
        "cache": {"image": catalog.shared("server-cache")} if cache is not None else None,
        "fleet": several,
    }


def _copies(
    service: Mapping[str, Any], several: Mapping[str, Any] | None, *, grows: bool
) -> dict[str, int]:
    """On each server. What answers visitors is spread over all of them."""
    servers = 1 + len(several["others"]) if several and service["port"] else 1
    copies = fleet.share(service["min_tasks"], servers)
    most = min(fleet.share(service["max_tasks"], servers), MOST_COPIES) if grows else 0
    return {"copies": copies, "most": most if most > copies else 0}


def image_of_recipes(
    services: Mapping[str, Any], recipes: Sequence[Mapping[str, Any]]
) -> dict[str, str]:
    """service of the repository -> image its recipe makes, found by the recipe's tag"""
    by_tag = {str(s["image"]).rsplit(":", 1)[1]: str(s["image"]) for s in services.values()}
    return {r["service"]: by_tag[r["tag"]] for r in recipes}


def canonical(plan: Mapping[str, Any]) -> str:
    return json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def changes(
    plan: Mapping[str, Any],
    before: Mapping[str, Any] | None,
    *,
    has_docker: bool,
    has_proxy: bool,
) -> list[Change]:
    """In the words of somebody who looks after the server."""
    old = before or {"services": [], "database": None, "cache": None, "site": None}
    found = []
    if not has_docker:
        found.append(Change("Docker Engine, from Docker's own packages", "program", "create"))
    if not has_proxy:
        found.append(Change("Web proxy (Caddy) for all applications", "container", "create"))
    for kind, title in (("database", "Database"), ("cache", "Cache")):
        now, was = plan[kind], old[kind]
        if now and not was:
            detail = f" ({now['engine']})" if kind == "database" else ""
            found.append(Change(f"{title}{detail}", "container", "create"))
            if kind == "database":
                found.append(Change("Database files", "volume", "create"))
        elif now and now != was:
            found.append(Change(title, "container", "update"))
        elif was and not now:
            # its data stays until the environment is destroyed: see the agent's rules
            found.append(Change(title, "container", "delete"))
    was_running = {s["name"] for s in old["services"]}
    for service in plan["services"]:
        action = "update" if service["name"] in was_running else "create"
        found.append(Change(f"Container {service['name']}", "container", action))
    for name in sorted(was_running - {s["name"] for s in plan["services"]}):
        found.append(Change(f"Container {name}", "container", "delete"))
    found += _elsewhere(plan, old)
    if plan["site"]["routes"] and plan["site"] != old["site"]:
        where = plan["site"]["domain"] or f"port {plan['site']['port']}"
        action = "update" if old["site"] else "create"
        found.append(Change(f"Address: {where}", "address", action))
    return found


def _elsewhere(plan: Mapping[str, Any], old: Mapping[str, Any]) -> list[Change]:
    """What happens on the servers next to the main one."""
    now, was = plan.get("fleet"), old.get("fleet")
    before = {s["id"]: s["name"] for s in was["others"]} if was else {}
    found = []
    if now:
        names = ", ".join(s["name"] for s in now["others"])
        port = Change(f"Port {now['port']} for {names}", "port", "update" if was else "create")
        if now != was:
            found.append(port)
        old_fronts = {s["name"] for s in old["services"] if s.get("port")}
        fronts = {s["name"] for s in plan["services"] if s["port"]}
        for server in now["others"]:
            had = old_fronts if server["id"] in before else set()
            found += [
                Change(
                    f"Container {name} on {server['name']}",
                    "container",
                    "delete" if name not in fronts else "update" if name in had else "create",
                )
                for name in sorted(fronts | had)
            ]
    elif was:
        found.append(Change(f"Port {was['port']}", "port", "delete"))
    stay = set(fleet.other_ids(plan))
    found += [
        Change(f"Everything of it on {name}", "container", "delete")
        for id_, name in before.items()
        if id_ not in stay
    ]
    return found


def summary(found: Sequence[Change], *, open_to_all: bool) -> PlanSummary:
    def count(action: str) -> int:
        return sum(change.action == action for change in found)

    return PlanSummary(
        count("create"),
        count("update"),
        0,  # an agent changes in place, or takes away
        count("delete"),
        [
            {
                "address": c.address,
                "type": c.type,
                "action": c.action,
                "exposed": open_to_all and c.type == "address" and c.action != "delete",
                "because": [],
            }
            for c in found
        ],
    )
