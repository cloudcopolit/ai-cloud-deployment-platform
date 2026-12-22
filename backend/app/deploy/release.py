"""Starting a release on infrastructure that exists: the one-off release command first, then a
rolling update that ECS undoes by itself when the new tasks never become healthy (ADR-041)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import ClientError

from app.deploy.aws import client
from app.deploy.tofu import sanitize

LOG_LINES = 60


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    exit_code: int | None
    reason: str
    log: list[str]


@dataclass(frozen=True)
class RolloutResult:
    ok: bool
    rolled_back: bool
    running: int
    reason: str
    log: list[str]


def run_command(
    session: Any, outputs: dict[str, Any], command: str, *, timeout_s: int = 900, poll_s: float = 5
) -> CommandResult:
    """Run ``command`` in the new image, with the application's network, variables and secrets."""
    ecs = client(session, "ecs")
    started = ecs.run_task(
        cluster=outputs["cluster_name"],
        taskDefinition=outputs["task_definition_arn"],
        launchType="FARGATE",
        count=1,
        propagateTags="TASK_DEFINITION",
        startedBy="cloudpilot-release",
        networkConfiguration={
            "awsvpcConfiguration": {
                "subnets": outputs["subnet_ids"],
                "securityGroups": [outputs["task_security_group_id"]],
                "assignPublicIp": "ENABLED",
            }
        },
        overrides={"containerOverrides": [{"name": "app", "command": ["sh", "-c", command]}]},
    )
    if not started.get("tasks"):
        why = (started.get("failures") or [{}])[0].get("reason", "no capacity")
        return CommandResult(False, None, f"The release task did not start: {why}.", [])
    arn = started["tasks"][0]["taskArn"]
    deadline = time.monotonic() + timeout_s
    while True:
        task = ecs.describe_tasks(cluster=outputs["cluster_name"], tasks=[arn])["tasks"][0]
        if task["lastStatus"] == "STOPPED":
            break
        if time.monotonic() > deadline:
            ecs.stop_task(cluster=outputs["cluster_name"], task=arn, reason="release timed out")
            return CommandResult(
                False,
                None,
                f"No result after {timeout_s // 60} minutes.",
                _task_log(session, outputs, arn),
            )
        time.sleep(poll_s)
    container = task["containers"][0]
    code = container.get("exitCode")
    reason = container.get("reason") or task.get("stoppedReason") or ""
    return CommandResult(code == 0, code, sanitize(reason)[:500], _task_log(session, outputs, arn))


def roll_out(
    session: Any,
    outputs: dict[str, Any],
    *,
    min_tasks: int,
    max_tasks: int,
    timeout_s: int = 1200,
    poll_s: float = 10,
) -> RolloutResult:
    """Replace the running tasks by the new revision and wait for ECS's own verdict."""
    ecs = client(session, "ecs")
    cluster, service = outputs["cluster_name"], outputs["service_name"]
    current = ecs.describe_services(cluster=cluster, services=[service])["services"][0]
    wanted = min(max(int(current.get("desiredCount") or 0), min_tasks), max_tasks)
    updated = ecs.update_service(
        cluster=cluster,
        service=service,
        taskDefinition=outputs["task_definition_arn"],
        desiredCount=wanted,
        forceNewDeployment=True,
    )["service"]
    ours = next(d["id"] for d in updated["deployments"] if d["status"] == "PRIMARY")
    deadline = time.monotonic() + timeout_s
    while True:
        state = ecs.describe_services(cluster=cluster, services=[service])["services"][0]
        deployment = next((d for d in state["deployments"] if d["id"] == ours), None)
        running = int(state.get("runningCount") or 0)
        verdict = deployment.get("rolloutState") if deployment else "FAILED"
        if verdict == "COMPLETED":
            return RolloutResult(True, False, running, "", [])
        if verdict == "FAILED" or time.monotonic() > deadline:
            reason = (deployment or {}).get("rolloutStateReason") or "ECS replaced it"
            others = any(d["id"] != ours for d in state["deployments"])
            return RolloutResult(
                False,
                others,
                running,
                _explain(session, outputs, reason),
                _stopped_task_log(session, outputs),
            )
        time.sleep(poll_s)


def _explain(session: Any, outputs: dict[str, Any], reason: str) -> str:
    stopped = _last_stopped(session, outputs)
    if stopped is None:
        return sanitize(reason)[:500]
    container = (stopped.get("containers") or [{}])[0]
    code = container.get("exitCode")
    detail = container.get("reason") or stopped.get("stoppedReason") or ""
    text = (
        f"The application stopped with exit code {code}. {detail}" if code is not None else detail
    )
    return sanitize(text or reason)[:500]


def _last_stopped(session: Any, outputs: dict[str, Any]) -> dict[str, Any] | None:
    ecs = client(session, "ecs")
    arns = ecs.list_tasks(
        cluster=outputs["cluster_name"],
        serviceName=outputs["service_name"],
        desiredStatus="STOPPED",
    ).get("taskArns", [])
    if not arns:
        return None
    tasks = ecs.describe_tasks(cluster=outputs["cluster_name"], tasks=arns[:20])["tasks"]
    return max(tasks, key=lambda t: str(t.get("stoppedAt", "")), default=None)


def _stopped_task_log(session: Any, outputs: dict[str, Any]) -> list[str]:
    stopped = _last_stopped(session, outputs)
    return _task_log(session, outputs, stopped["taskArn"]) if stopped else []


def _task_log(session: Any, outputs: dict[str, Any], task_arn: str) -> list[str]:
    try:
        events = client(session, "logs").get_log_events(
            logGroupName=outputs["log_group"],
            logStreamName=f"app/app/{task_arn.rsplit('/', 1)[-1]}",
            limit=LOG_LINES,
            startFromHead=False,
        )["events"]
    except ClientError:  # a task that never started has no stream
        return []
    return [sanitize(e["message"].rstrip())[:500] for e in events]
