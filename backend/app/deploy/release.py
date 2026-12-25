"""Starting a release on infrastructure that exists: the one-off release command first, then a
rolling update that ECS undoes by itself when the new tasks never become healthy (ADR-041)."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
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
    # who did not make it, and who worked when that happened
    failed: str | None = None
    ready: tuple[str, ...] = ()


def _network(outputs: dict[str, Any]) -> dict[str, Any]:
    public = outputs.get("task_public_ip") is not False
    return {
        "awsvpcConfiguration": {
            "subnets": outputs["subnet_ids"],
            "securityGroups": [outputs["task_security_group_id"]],
            "assignPublicIp": "ENABLED" if public else "DISABLED",
        }
    }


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
    arn = outputs["services"][service]["task_definition_arn"]
    override = {"containerOverrides": [{"name": "app", "command": ["sh", "-c", command]}]}
    task = _start_task(session, outputs, arn, override)
    if isinstance(task, CommandResult):
        return task
    deadline = time.monotonic() + timeout_s
    while (result := _result_of(session, outputs, service, task)) is None:
        if time.monotonic() > deadline:
            return _give_up(session, outputs, service, task, timeout_s)
        time.sleep(poll_s)
    return result


def _start_task(
    session: Any, outputs: dict[str, Any], definition: str, override: dict[str, Any] | None = None
) -> str | CommandResult:
    started = client(session, "ecs").run_task(
        cluster=outputs["cluster_name"],
        taskDefinition=definition,
        launchType="FARGATE",
        count=1,
        propagateTags="TASK_DEFINITION",
        startedBy="cloudpilot-release",
        networkConfiguration=_network(outputs),
        **({"overrides": override} if override else {}),
    )
    if started.get("tasks"):
        return str(started["tasks"][0]["taskArn"])
    why = (started.get("failures") or [{}])[0].get("reason", "no capacity")
    return CommandResult(False, None, f"The release task did not start: {why}.", [])


def _result_of(session: Any, outputs: dict[str, Any], name: str, arn: str) -> CommandResult | None:
    """None while it works."""
    ecs = client(session, "ecs")
    task = ecs.describe_tasks(cluster=outputs["cluster_name"], tasks=[arn])["tasks"][0]
    if task["lastStatus"] != "STOPPED":
        return None
    container = _application(task)
    code = container.get("exitCode")
    reason = container.get("reason") or task.get("stoppedReason") or ""
    log = _task_log(session, outputs, name, arn)
    return CommandResult(code == 0, code, sanitize(reason)[:500], log)


def _application(task: dict[str, Any]) -> dict[str, Any]:
    """The entrance and the proxy of Service Connect are in the same task, in any order."""
    containers = task.get("containers") or [{}]
    return next((c for c in containers if c.get("name") == "app"), containers[0])


def _give_up(
    session: Any, outputs: dict[str, Any], name: str, arn: str, timeout_s: int
) -> CommandResult:
    ecs = client(session, "ecs")
    ecs.stop_task(cluster=outputs["cluster_name"], task=arn, reason="release timed out")
    log = _task_log(session, outputs, name, arn)
    return CommandResult(False, None, f"No result after {timeout_s // 60} minutes.", log)


TRIES = 2  # of a container that never ran here


@dataclass
class _Rollout:
    """One release while it starts: what waits, what is on its way and what works."""

    session: Any
    outputs: dict[str, Any]
    after: dict[str, set[str]]  # name: what has to work first
    before: dict[str, dict[str, Any]]  # services as they were, by our name
    ours: dict[str, str] = field(default_factory=dict)  # service: its new deployment
    tasks: dict[str, str] = field(default_factory=dict)  # job: its task
    done: set[str] = field(default_factory=set)
    log: list[str] = field(default_factory=list)
    running: int = 0
    failed_before: dict[str, int] = field(default_factory=dict)  # copies that ended too soon

    @property
    def services(self) -> dict[str, dict[str, Any]]:
        return dict(self.outputs["services"])

    @property
    def cluster(self) -> str:
        return str(self.outputs["cluster_name"])

    def waiting(self) -> list[str]:
        started = self.ours.keys() | self.tasks.keys() | self.done
        return [n for n in [*self.jobs, *self.services] if n not in started]

    @property
    def jobs(self) -> dict[str, dict[str, Any]]:
        return dict(self.outputs.get("jobs") or {})

    def start_what_can(self) -> RolloutResult | None:
        for name in self.waiting():
            if self.after.get(name, set()) - self.done:
                continue
            if name in self.jobs:
                task = _start_task(
                    self.session, self.outputs, self.jobs[name]["task_definition_arn"]
                )
                if isinstance(task, CommandResult):
                    return self.failed(name, task.reason, [])
                self.tasks[name] = task
                continue
            if self.is_as_wanted(name):
                self.done.add(name)
                continue
            wanted = self.services[name]
            current = int(self.before[name].get("desiredCount") or 0)
            updated = client(self.session, "ecs").update_service(
                cluster=self.cluster,
                service=wanted["service_name"],
                taskDefinition=wanted["task_definition_arn"],
                desiredCount=min(max(current, int(wanted["min_tasks"])), int(wanted["max_tasks"])),
                forceNewDeployment=True,
                **_behind_the_balancer(self.before[name], wanted.get("load_balancers")),
                **self.how_to_replace(name),
            )["service"]
            self.ours[name] = next(
                d["id"] for d in updated["deployments"] if d["status"] == "PRIMARY"
            )
        return None

    def is_first(self, name: str) -> bool:
        return not int(self.before[name].get("runningCount") or 0)

    def is_as_wanted(self, name: str) -> bool:
        """It runs already, exactly like this. A broker or a store that nothing changed for would
        lose what it holds, and everybody's connections, for a release of something else. Whoever
        reads secrets starts again, because their values may be new under the same name."""
        wanted, now = self.services[name], self.before[name]
        return (
            wanted.get("reads_secrets") is False
            and now.get("taskDefinition") == wanted["task_definition_arn"]
            and int(now.get("runningCount") or 0) >= max(int(wanted["min_tasks"]), 1)
            and any(
                d["status"] == "PRIMARY" and d.get("rolloutState") == "COMPLETED"
                for d in now["deployments"]
            )
        )

    def how_to_replace(self, name: str) -> dict[str, Any]:
        """Two copies never write to the same folder: the old one ends before the new one starts."""
        if self.services[name].get("keeps_files"):
            return {"deploymentConfiguration": _keeping(0, most=100)}
        return {"deploymentConfiguration": _keeping(0)} if self.is_first(name) else {}

    def back_to_normal(self) -> None:
        """From the next release on, the old copies stay until the new ones work."""
        for name in filter(self.is_first, self.ours):
            if self.services[name].get("keeps_files"):
                continue
            client(self.session, "ecs").update_service(
                cluster=self.cluster,
                service=self.services[name]["service_name"],
                deploymentConfiguration=_keeping(100),
            )

    def look(self) -> RolloutResult | None:
        """What became of everything that is on its way; a result when something failed."""
        for name, task in list(self.tasks.items()):
            if (
                name in self.done
                or (result := _result_of(self.session, self.outputs, name, task)) is None
            ):
                continue
            self.log = [*self.log, *result.log][-LOG_LINES:]
            if not result.ok:
                why = result.reason or f"it ended with exit code {result.exit_code}"
                return self.failed(name, f"{name} did not succeed: {why}", result.log)
            self.done.add(name)
        ecs = client(self.session, "ecs")
        states = _describe(ecs, self.cluster, [self.services[n]["service_name"] for n in self.ours])
        left_alone = [s for n, s in self.before.items() if n in self.done and n not in self.ours]
        self.running = sum(int(s.get("runningCount") or 0) for s in [*states.values(), *left_alone])
        for name, deployment in self.ours.items():
            state = states[self.services[name]["service_name"]]
            if name in self.done and _verdict_said(state, deployment) != "FAILED":
                continue
            verdict = _verdict(self.session, self.cluster, state, deployment)
            if verdict == "FAILED":
                return self.failed(name, _reason_of(state, deployment), None)
            if ended := _ended(state, deployment):
                self.failed_before[name] = ended
            # what it needs worked before it began, so the second end says as much as the fourth;
            # ECS goes on trying for minutes. With an old version in place nobody waits for us
            if ended >= TRIES and self.is_first(name) and verdict != "COMPLETED":
                return self.failed(name, f"it ended {ended} times before it worked", None)
            if verdict == "COMPLETED":
                self.done.add(name)
        return None

    def failed(self, name: str, reason: str, log: list[str] | None) -> RolloutResult:
        """All or nothing: what was already replaced goes back."""
        serving = any(int(s.get("runningCount") or 0) > 0 for s in self.before.values())
        if serving:
            changed = {
                self.services[n]["service_name"]: self.before[n] for n in self.ours if n != name
            }
            _go_back(client(self.session, "ecs"), self.cluster, changed)
        if log is None:
            reason = _explain(self.session, self.outputs, self.services[name], reason)
            log = _stopped_task_log(self.session, self.outputs, name)
        if said := own_words(log):
            reason = f"{reason.rstrip('. ')}. It said: {said}"
        text = f"{name}: {reason}" if len(self.services) > 1 and name in self.services else reason
        ready = tuple(sorted(self.done - {name}))
        return RolloutResult(False, serving, self.running, text, log, name or None, ready)


def _behind_the_balancer(
    now: dict[str, Any], wanted: Sequence[dict[str, Any]] | None
) -> dict[str, Any]:
    """Which container the balancer speaks to changes together with the release that has it."""
    parts = ("targetGroupArn", "containerName", "containerPort")
    before = [{part: one.get(part) for part in parts} for one in now.get("loadBalancers") or []]
    new = [{part: one[part] for part in parts} for one in wanted or []]
    return {"loadBalancers": new} if new and new != before else {}


def _keeping(percent: int, most: int = 200) -> dict[str, Any]:
    """A service is made without copies. Its first release would start one of that empty version
    as well, only to have something to keep: one that knows no names of the others and fails."""
    return {
        "minimumHealthyPercent": percent,
        "maximumPercent": most,
        "deploymentCircuitBreaker": {"enable": True, "rollback": True},
    }


def roll_out(
    session: Any,
    outputs: dict[str, Any],
    *,
    after: Mapping[str, Sequence[str]] | None = None,
    skip: Collection[str] = (),
    report: Callable[[dict[str, Any]], None] = lambda _: None,
    timeout_s: int = 1200,
    poll_s: float = 5,
) -> RolloutResult:
    """Replace the running tasks of every service by the new revision and wait until they serve, or
    for ECS's own verdict. When one service fails, the others go back too: a release is all or
    nothing.

    ``after`` is the order of a first release: a container starts when those it needs work. What
    runs already is there for the others, so only the jobs of a release still come before them."""
    ecs, wanted = client(session, "ecs"), dict(outputs["services"])
    found = _describe(ecs, outputs["cluster_name"], [s["service_name"] for s in wanted.values()])
    before = {name: found[s["service_name"]] for name, s in wanted.items()}
    jobs = set(outputs.get("jobs") or {}) - set(skip)
    there = {name for name, s in before.items() if int(s.get("runningCount") or 0) > 0}
    order = {name: set(needs) - there for name, needs in (after or {}).items()}
    work = _Rollout(session, outputs, order, before, done=set(skip))
    try:
        return _until_it_runs(work, wanted.keys(), jobs, report, timeout_s, poll_s)
    finally:
        work.back_to_normal()


def get_ready(
    session: Any,
    outputs: dict[str, Any],
    commands_of: Collection[str],
    *,
    after: Mapping[str, Sequence[str]],
    skip: Collection[str] = (),
    report: Callable[[dict[str, Any]], None] = lambda _: None,
) -> tuple[RolloutResult | None, set[str]]:
    """What has to be there before the release commands of these services: the job that makes their
    databases, and at a first release also a store that runs in a container. What runs already is
    not touched, because until the commands have worked the release before goes on. The result, or
    None when nothing was missing, and the jobs that ran."""
    needed, look_at = set[str](), list(commands_of)
    while look_at:
        new = set(after.get(look_at.pop(), ())) - needed
        needed |= new
        look_at += new
    services, jobs = dict(outputs["services"]), set(outputs.get("jobs") or {})
    needed -= {*commands_of, *skip}
    asked = [services[name]["service_name"] for name in needed & services.keys()]
    found = _describe(client(session, "ecs"), outputs["cluster_name"], asked) if asked else {}
    there = {
        name
        for name in needed & services.keys()
        if int(found[services[name]["service_name"]].get("runningCount") or 0) > 0
    }
    if not (missing := (needed - there) & {*services, *jobs}):
        return None, set()
    others = {*services, *jobs} - missing

    def told(names: Iterable[str]) -> list[str]:
        # the others count as done so that nobody waits for them; nobody looked at them either
        return sorted(missing.intersection(names))

    result = roll_out(
        session,
        outputs,
        after=after,
        skip=others,
        report=lambda state: report({**state, "ready": told(state["ready"])}),
    )
    ready = told(missing if result.ok else result.ready)
    return replace(result, ready=tuple(ready)), missing & jobs


def _until_it_runs(
    work: _Rollout,
    wanted: Collection[str],
    jobs: Collection[str],
    report: Callable[[dict[str, Any]], None],
    timeout_s: int,
    poll_s: float,
) -> RolloutResult:
    started = time.monotonic()
    while True:
        # each container that starts gives the ones behind it their own time
        moved = len(work.done)
        if result := work.start_what_can() or work.look():
            return result
        if not work.waiting() and work.done >= {*wanted, *jobs}:
            return RolloutResult(True, False, work.running, "", work.log)
        if len(work.done) > moved:
            started = time.monotonic()
        on_the_way = sorted((work.ours.keys() | work.tasks.keys()) - work.done)
        report(
            {
                "ready": sorted(work.done),
                "starting": on_the_way,
                "waiting": work.waiting(),
                "trying_again": {
                    n: work.failed_before[n] for n in on_the_way if n in work.failed_before
                },
            }
        )
        if time.monotonic() - started > timeout_s:
            late = next(iter(on_the_way), next(iter(work.waiting()), ""))
            if late in jobs:
                _give_up(work.session, work.outputs, late, work.tasks[late], timeout_s)
            return work.failed(late, "it did not get ready in time", None if late in wanted else [])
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
    found = []
    for start in range(0, len(services), 10):  # as many as one question may name
        some = services[start : start + 10]
        found += ecs.describe_services(cluster=cluster, services=some)["services"]
    return {str(s["serviceName"]): s for s in found}


def _verdict_said(state: dict[str, Any], deployment_id: str) -> str:
    """ECS's own word. A deployment that is no longer listed was rolled back."""
    ours = next((d for d in state["deployments"] if d["id"] == deployment_id), None)
    return "FAILED" if ours is None else str(ours.get("rolloutState") or "IN_PROGRESS")


def _ended(state: dict[str, Any], deployment_id: str) -> int:
    """How many copies of ours ended before they worked. ECS tries three times or more."""
    mine = [d for d in state["deployments"] if d["id"] == deployment_id]
    return int(mine[0].get("failedTasks") or 0) if mine else 0


def _reason_of(state: dict[str, Any], deployment_id: str) -> str:
    mine = [d for d in state["deployments"] if d["id"] == deployment_id]
    return str((mine[0] if mine else {}).get("rolloutStateReason") or "ECS replaced it")


def _verdict(session: Any, cluster: str, state: dict[str, Any], deployment_id: str) -> str:
    """COMPLETED, IN_PROGRESS or FAILED."""
    said = _verdict_said(state, deployment_id)
    ours = next((d for d in state["deployments"] if d["id"] == deployment_id), None)
    if ours and said == "IN_PROGRESS" and _serves(session, cluster, state, ours):
        return "COMPLETED"
    return said


def _serves(session: Any, cluster: str, state: dict[str, Any], ours: dict[str, Any]) -> bool:
    """Every new task works: the load balancer sends visitors to it, or it says itself that it is
    healthy. ECS says "completed" a minute later, when the old tasks are gone as well, and nobody
    has to wait for that."""
    groups = [b["targetGroupArn"] for b in state.get("loadBalancers", []) if "targetGroupArn" in b]
    wanted = int(ours.get("desiredCount") or 0)
    if not wanted or int(ours.get("runningCount") or 0) < wanted:
        return False
    ecs = client(session, "ecs")
    arns = ecs.list_tasks(cluster=cluster, startedBy=ours["id"], desiredStatus="RUNNING")
    if len(arns["taskArns"]) < wanted:
        return False
    # at most a hundred in one question; with more of them ECS's own word is soon enough
    tasks = ecs.describe_tasks(cluster=cluster, tasks=arns["taskArns"][:100])["tasks"]
    if not groups:
        return bool(tasks) and all(task.get("healthStatus") == "HEALTHY" for task in tasks)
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


def _go_back(ecs: Any, cluster: str, before: dict[str, dict[str, Any]]) -> None:
    """ECS returns the failed service by itself; the rest of the release follows it."""
    for name, service in before.items():
        ecs.update_service(
            cluster=cluster,
            service=name,
            taskDefinition=service["taskDefinition"],
            desiredCount=int(service.get("desiredCount") or 0),
            **({"loadBalancers": service["loadBalancers"]} if service.get("loadBalancers") else {}),
        )


# "ValueError: …", "java.lang.IllegalStateException: …", "panic: …", "FATAL: …"
_COMPLAINT = re.compile(
    r"^\W*(?:Caused by:\s*)?(?:Uncaught\s+)?(?:(?:[\w$]+\.)*[A-Za-z]*(?:Error|Exception)\b|panic\b|"
    r"fatal\b(?: error)?|error\b)[^:]{0,60}:\s*\S",
    re.I,
)


def own_words(log: Sequence[str]) -> str:
    """What the application itself gave as the reason: the last such line of its log, because the
    first cause of Java and the last line of Python both come at the end."""
    said = [line.strip() for line in log if _COMPLAINT.match(line)]
    causes = [line for line in said if line.startswith("Caused by:")]
    if not said and len(log) <= 3:  # it said hardly anything, so that is the reason
        said = [line.strip() for line in log if line.strip()]
    return (causes or said or [""])[-1][:300]


def _explain(session: Any, outputs: dict[str, Any], service: dict[str, Any], reason: str) -> str:
    stopped = _last_stopped(session, outputs, service)
    if stopped is None:
        return sanitize(reason)[:500]
    container = _application(stopped)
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
