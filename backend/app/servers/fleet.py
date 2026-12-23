"""An environment on several servers of a team (ADR-084). The main one has the address, the data
stores and the workers; the others run more copies of what answers visitors, and call the main one.
The plan is one document for all of them, so one approval covers what happens on each."""

from __future__ import annotations

import math
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EnvironmentServer, Server

MOST_OTHERS = 4
# where the others reach the main server; the next environment gets the next one
FIRST_PORT = 7443
# what an agent has to know for this (Facts.can)
SKILL = "fleet"


def others_of(db: Session, environment_id: uuid.UUID) -> list[Server]:
    return list(
        db.scalars(
            select(Server)
            .join(EnvironmentServer, EnvironmentServer.server_id == Server.id)
            .where(EnvironmentServer.environment_id == environment_id)
            .order_by(Server.name, Server.id)
        )
    )


def share(copies: int, servers: int) -> int:
    """How many of them each server runs: at least as many in all as somebody asked for."""
    return math.ceil(copies / servers)


def describe(main: Server, others: Sequence[Server], port: int) -> dict[str, Any]:
    """For the plan. The keys are those with which the servers sign what they send to CloudPilot;
    with them they recognize each other."""
    return {
        "port": port,
        "main": {
            "id": str(main.id),
            "name": main.name,
            "key": main.public_key,
            "address": main.inner_address or main.public_address or "",
        },
        "others": [{"id": str(s.id), "name": s.name, "key": s.public_key} for s in others],
    }


def other_ids(plan: Mapping[str, Any] | None) -> list[str]:
    """Servers next to the main one that a plan runs on."""
    return [s["id"] for s in ((plan or {}).get("fleet") or {}).get("others", [])]


def services_on(plan: Mapping[str, Any], server_id: uuid.UUID | str) -> list[dict[str, Any]]:
    """Workers run on the main server only."""
    everything: list[dict[str, Any]] = plan["services"]
    if str(server_id) not in other_ids(plan):
        return everything
    return [s for s in everything if s["port"]]
