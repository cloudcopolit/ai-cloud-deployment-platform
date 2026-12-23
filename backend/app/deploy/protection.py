"""On Amazon ECS a task can say that it is busy: until it says otherwise, neither a new release of
CloudPilot nor scaling in ends it. Elsewhere this does nothing."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

import httpx

logger = logging.getLogger("cloudpilot.deploy")


def _say(busy: bool, minutes: int) -> None:
    agent = os.environ.get("ECS_AGENT_URI")
    if not agent:
        return
    body: dict[str, object] = {"ProtectionEnabled": busy}
    if busy:
        body["ExpiresInMinutes"] = minutes
    try:
        # the agent is on the machine itself: never through the proxy
        with httpx.Client(trust_env=False, timeout=5) as client:
            client.put(f"{agent}/task-protection/v1/state", json=body).raise_for_status()
    except httpx.HTTPError as exc:
        # the job goes on; a lost runner is noticed and told truthfully
        logger.warning("this task is not protected: %s", type(exc).__name__)


@contextmanager
def protected(minutes: int) -> Iterator[None]:
    _say(True, minutes)
    try:
        yield
    finally:
        _say(False, minutes)
