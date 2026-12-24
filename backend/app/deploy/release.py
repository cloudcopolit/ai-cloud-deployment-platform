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
    session: Any,
    outputs: dict[str, Any],
    service: str,
    command: str,
    *,
    timeout_s: int = 900,
    poll_s: float = 5,
) -> CommandResult:
    """Run ``command`` in the service's new image, with its network, variables and secrets."""
    ecs = client(session, "ecs")
    started = ecs.run_task(
        cluster=outputs["cluster_name"],
        taskDefinition=outputs["services"][service]["task_definition_arn"],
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
                _task_log(session, outputs, service, arn),
            )
        time.sleep(poll_s)
    container = task["containers"][0]
    code = container.get("exitCode")
    reason = container.get("reason") or task.get("stoppedReason") or ""
    log = _task_log(session, outputs, service, arn)
    return CommandResult(code == 0, code, sanitize(reason)[:500], log)


def roll_out(
    session: Any, outputs: dict[str, Any], *, timeout_s: int = 1200, poll_s: float = 5
) -> RolloutResult:
    """Replace the running tasks of every service by the new revision and wait until they serve, or
    for ECS's own verdict. When one service fails, the others go back too: a release is all or
    nothing."""
    ecs, cluster = client(session, "ecs"), outputs["cluster_name"]
    wanted: dict[str, dict[str, Any]] = outputs["services"]
    names = {service["service_name"]: name for name, service in wanted.items()}
    before = _describe(ecs, cluster, list(names))
    ours = {}
    for aws_name, name in names.items():
        service, current = wanted[name], int(before[aws_name].get("desiredCount") or 0)
        updated = ecs.update_service(
            cluster=cluster,
            service=aws_name,
            taskDefinition=service["task_definition_arn"],
            desiredCount=min(max(current, int(service["min_tasks"])), int(service["max_tasks"])),
            forceNewDeployment=True,
        )["service"]
        ours[aws_name] = next(d["id"] for d in updated["deployments"] if d["status"] == "PRIMARY")
    deadline = time.monotonic() + timeout_s
    while True:
        states = _describe(ecs, cluster, list(names))
        verdicts = {n: _verdict(session, cluster, states[n], ours[n]) for n in names}
        running = sum(int(s.get("runningCount") or 0) for s in states.values())
        if all(v == "COMPLETED" for v in verdicts.values()):
            return RolloutResult(True, False, running, "", [])
        failed = next((n for n, v in verdicts.items() if v == "FAILED"), None)
        if failed is None and time.monotonic() > deadline:
            failed = next(n for n, v in verdicts.items() if v != "COMPLETED")
        if failed is not None:
            state = states[failed]
            mine = [d for d in state["deployments"] if d["id"] == ours[failed]]
            reason = (mine[0] if mine else {}).get("rolloutStateReason") or "ECS replaced it"
            service = wanted[names[failed]]
            serving = int(before[failed].get("runningCount") or 0) > 0
            if serving:
                _go_back(ecs, cluster, before, except_for=failed)
            text = _explain(session, outputs, service, reason)
            return RolloutResult(
                False,
                serving,
                running,
                f"{names[failed]}: {text}" if len(names) > 1 else text,
                _stopped_task_log(session, outputs, names[failed]),
            )
        time.sleep(poll_s)


def reach_every_place(
    session: Any, distribution_id: str, *, timeout_s: int = 1200, poll_s: float = 5
) -> bool:
    """CloudFront goes on showing the release before, place by place, until it says so."""
    cloudfront = client(session, "cloudfront")
    deadline = time.monotonic() + timeout_s
    while cloudfront.get_distribution(Id=distribution_id)["Distribution"]["Status"] != "Deployed":
        if time.monotonic() > deadline:
            return False
        time.sleep(poll_s)
    return True


def close_the_door(session: Any, distribution_id: str) -> None:
    """CloudFront takes minutes to let go of an application, and OpenTofu would ask for it only when
    the last task has stopped, which takes minutes too. This way both happen at the same time."""
    cloudfront = client(session, "cloudfront")
    found = cloudfront.get_distribution_config(Id=distribution_id)
    if found["DistributionConfig"]["Enabled"]:
        cloudfront.update_distribution(
            Id=distribution_id,
            IfMatch=found["ETag"],
            DistributionConfig={**found["DistributionConfig"], "Enabled": False},
        )


def _describe(ecs: Any, cluster: str, services: list[str]) -> dict[str, dict[str, Any]]:
    found = ecs.describe_services(cluster=cluster, services=services)["services"]  # at most ten
    return {str(s["serviceName"]): s for s in found}


def _verdict(session: Any, cluster: str, state: dict[str, Any], deployment_id: str) -> str:
    """COMPLETED, IN_PROGRESS or FAILED. A deployment that is no longer listed was rolled back."""
    ours = next((d for d in state["deployments"] if d["id"] == deployment_id), None)
    if ours is None:
        return "FAILED"
    said = str(ours.get("rolloutState") or "IN_PROGRESS")
    if said == "IN_PROGRESS" and _serves(session, cluster, state, ours):
        return "COMPLETED"
    return said


def _serves(session: Any, cluster: str, state: dict[str, Any], ours: dict[str, Any]) -> bool:
    """The load balancer sends visitors to every new task. ECS says "completed" a minute later, when
    the old tasks are gone as well, and nobody has to wait for that."""
    groups = [b["targetGroupArn"] for b in state.get("loadBalancers", []) if "targetGroupArn" in b]
    wanted = int(ours.get("desiredCount") or 0)
    if not groups or not wanted or int(ours.get("runningCount") or 0) < wanted:
        return False
    ecs = client(session, "ecs")
    arns = ecs.list_tasks(cluster=cluster, startedBy=ours["id"], desiredStatus="RUNNING")
    if len(arns["taskArns"]) < wanted:
        return False
    # at most a hundred in one question; with more of them ECS's own word is soon enough
    tasks = ecs.describe_tasks(cluster=cluster, tasks=arns["taskArns"][:100])["tasks"]
    addresses = {
        network["privateIpv4Address"]
        for task in tasks
        for container in task.get("containers", [])
        for network in container.get("networkInterfaces", [])
        if "privateIpv4Address" in network
    }
    balancer = client(session, "elbv2")
    for group in groups:
        health = balancer.describe_target_health(TargetGroupArn=group)["TargetHealthDescriptions"]
        good = {h["Target"]["Id"] for h in health if h["TargetHealth"]["State"] == "healthy"}
        if len(addresses) < wanted or not addresses <= good:
            return False
    return True


def _go_back(ecs: Any, cluster: str, before: dict[str, dict[str, Any]], *, except_for: str) -> None:
    """ECS returns the failed service by itself; the rest of the release follows it."""
    for name, service in before.items():
        if name != except_for:
            ecs.update_service(
                cluster=cluster,
                service=name,
                taskDefinition=service["taskDefinition"],
                desiredCount=int(service.get("desiredCount") or 0),
            )


def _explain(session: Any, outputs: dict[str, Any], service: dict[str, Any], reason: str) -> str:
    stopped = _last_stopped(session, outputs, service)
    if stopped is None:
        return sanitize(reason)[:500]
    container = (stopped.get("containers") or [{}])[0]
    code = container.get("exitCode")
    detail = container.get("reason") or stopped.get("stoppedReason") or ""
    text = (
        f"The application stopped with exit code {code}. {detail}" if code is not None else detail
    )
    return sanitize(text or reason)[:500]


def _last_stopped(
    session: Any, outputs: dict[str, Any], service: dict[str, Any]
) -> dict[str, Any] | None:
    ecs = client(session, "ecs")
    arns = ecs.list_tasks(
        cluster=outputs["cluster_name"],
        serviceName=service["service_name"],
        desiredStatus="STOPPED",
    ).get("taskArns", [])
    if not arns:
        return None
    tasks = ecs.describe_tasks(cluster=outputs["cluster_name"], tasks=arns[:20])["tasks"]
    return max(tasks, key=lambda t: str(t.get("stoppedAt", "")), default=None)


def _stopped_task_log(session: Any, outputs: dict[str, Any], name: str) -> list[str]:
    stopped = _last_stopped(session, outputs, outputs["services"][name])
    return _task_log(session, outputs, name, stopped["taskArn"]) if stopped else []


def _task_log(session: Any, outputs: dict[str, Any], service: str, task_arn: str) -> list[str]:
    try:
        events = client(session, "logs").get_log_events(
            logGroupName=outputs["log_group"],
            logStreamName=f"{service}/app/{task_arn.rsplit('/', 1)[-1]}",
            limit=LOG_LINES,
            startFromHead=False,
        )["events"]
    except ClientError:  # a task that never started has no stream
        return []
    return [sanitize(e["message"].rstrip())[:500] for e in events]
