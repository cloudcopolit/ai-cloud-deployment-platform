"""What an application said and how it is doing: from CloudWatch at once, from a server with its
next call. CloudPilot keeps neither."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import AuditLog, Deployment, Environment, ServerQuestion
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub
from tests.server_world import Agent, OnServer, add_server, join_server, token_in, use_keys


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    use_keys(monkeypatch)
    return build_world(client, db_session, fake_github, monkeypatch)


@pytest.fixture
def vps(world: World) -> OnServer:
    vps = join_server(world)
    vps.release()
    return vps


def logs(world: World, status: int = 200, environment: Any = None, **ask: Any) -> Any:
    where = environment or world.environment.id
    return world.post(f"/environments/{where}/logs", ask, status)


def metrics(world: World, status: int = 200, environment: Any = None, **ask: Any) -> Any:
    where = environment or world.environment.id
    return world.post(f"/environments/{where}/metrics", ask, status)


# ───────────────────────── AWS ─────────────────────────
def test_the_newest_lines_come_first_and_are_shown_in_order(world: World) -> None:
    assert "Nothing runs" in logs(world, 409)["error"]["message"]
    world.release()
    now = time.time()
    world.aws.said = [
        (now - 3000, "web/app/aaaabbbbcccc", "started\n"),
        (now - 90, "worker/app/ddddeeeeffff", "took a job"),
        (now - 30, "web/app/aaaabbbbcccc", 'GET /a "quoted" 500'),
        (now - 20, "web/app/aaaabbbbcccc", "x" * 5000),
        (now - 10, "web/app/aaaabbbbcccc", "GET /b 200"),
    ]
    found = logs(world)
    assert found["state"] == "DONE"
    lines = found["logs"]["lines"]
    assert [line["text"][:7] for line in lines] == [
        "started",
        "took a ",
        "GET /a ",
        "xxxxxxx",
        "GET /b ",
    ]
    assert (lines[0]["service"], lines[0]["copy_id"]) == ("web", "aaaabbbb")
    assert len(lines[3]["text"]) == 2000
    assert not found["logs"]["more"]

    # two are enough: nothing older is read, and it says that there is more
    world.aws.calls.clear()
    newest = logs(world, limit=2)["logs"]
    assert ([line["text"][:3] for line in newest["lines"]], newest["more"]) == (
        ["xxx", "GET"],
        True,
    )
    assert len(world.aws.called("logs:FilterLogEvents")) == 2

    assert [x["text"] for x in logs(world, service="worker")["logs"]["lines"]] == ["took a job"]
    assert len(logs(world, search='"quoted" 500')["logs"]["lines"]) == 1
    before = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    assert [x["text"] for x in logs(world, until=before)["logs"]["lines"]] == ["started"]


def test_the_health_checks_of_the_balancer_can_be_left_out(world: World) -> None:
    deployment = world.release()
    row = world.db.get_one(Deployment, uuid.UUID(deployment["id"]))
    services = {"web": {"health_path": "/health"}, "site": {"health_path": "/"}, "worker": {}}
    row.config = {**row.config, "variables": {**row.config["variables"], "services": services}}
    world.db.commit()
    now, stream = time.time(), "web/app/aaaabbbbcccc"
    world.aws.said = [
        (now - 40, stream, '10.0.1.7 - "GET /health HTTP/1.1" 200'),
        (now - 30, stream, '10.0.1.7 - "GET / HTTP/1.1" 200 "ELB-HealthChecker/2.0"'),
        (now - 20, stream, '10.0.1.7 - "GET / HTTP/1.1" 200 "Mozilla/5.0"'),
        (now - 10, stream, '10.0.1.7 - "GET /healthy-food HTTP/1.1" 200 "Mozilla/5.0"'),
    ]
    assert len(logs(world)["logs"]["lines"]) == 4
    seen = [line["text"] for line in logs(world, health_checks=False)["logs"]["lines"]]
    assert [text.split(" ")[3] for text in seen] == ["/", "/healthy-food"]
    [one] = logs(world, health_checks=False, search="food")["logs"]["lines"]
    assert "healthy-food" in one["text"]


def test_the_session_reads_one_log_and_nothing_else(world: World) -> None:
    world.release()
    world.aws.sessions.clear()
    logs(world)
    metrics(world)
    one, other = world.aws.sessions
    assert '"logs:FilterLogEvents"' in one["Policy"]
    assert "log-group:/cloudpilot/x:*" in one["Policy"]
    assert '"cloudwatch:GetMetricData"' in other["Policy"]
    # a role from before this existed says what to do about it
    world.aws.fail["logs:FilterLogEvents"] = "AccessDeniedException"
    assert "current template" in logs(world, 502)["error"]["message"]
    world.aws.fail["cloudwatch:GetMetricData"] = "Throttling"
    assert "Throttling" in metrics(world, 502)["error"]["message"]


def test_too_many_lines_are_not_all_read(world: World) -> None:
    world.release()
    now = time.time()
    world.aws.said = [(now - 50 + i, "web/app/a", f"line {i}") for i in range(40)]
    world.aws.calls.clear()
    found = logs(world, limit=100)["logs"]
    assert len(world.aws.called("logs:FilterLogEvents")) == 12
    assert found["more"] is True


def test_a_question_that_makes_no_sense(world: World) -> None:
    now = datetime.now(UTC).isoformat()
    for wrong in (
        {"since": now, "until": now},
        {"limit": 501},
        {"service": "web/../x"},
        {"search": ""},
        {"since": "2026-01-01T00:00:00"},  # whose midnight?
        {"group": "/aws/other"},
    ):
        logs(world, 422, **wrong)
    metrics(world, 422, hours=5)


def test_numbers_of_everything_the_environment_has(world: World) -> None:
    d = world.release()
    at = datetime.now(UTC).replace(microsecond=0)
    world.aws.numbers = {
        "CPUUtilization": [(at, 12.3456)],
        "FreeStorageSpace": [(at, 5 * 1024 * 1024 * 1024)],
        "Requests": [(at, 600)],
    }
    row = world.db.get(Deployment, uuid.UUID(d["id"]))
    assert row is not None
    row.outputs = (row.outputs or {}) | {
        "database_identifier": "cp-x",
        "distribution_id": "E1",
    }
    row.config = row.config | {"variables": row.config["variables"] | {"cache": {"size": "x"}}}
    world.db.commit()
    found = metrics(world, hours=6)["metrics"]
    assert found["step_s"] == 300
    values = {(s["of"], s["name"]): [v for _, v in s["points"]] for s in found["series"]}
    [app] = {of for of, _ in values} - {"database", "cache", "site"}
    assert values[app, "cpu"] == [12.35]
    assert values[app, "memory"] == []  # no numbers yet, but it exists
    assert values["database", "storage_free"] == [5120]
    assert values["site", "requests"] == [120]  # 600 in five minutes, a minute
    queries = [q for call in world.aws.called("cloudwatch:GetMetricData") for q in _metrics(call)]
    cache = f"cp-{world.environment.id.hex[:8]}-cache-001"
    assert {"Name": "CacheClusterId", "Value": cache} in [x for q in queries for x in q]


def _metrics(call: dict[str, Any]) -> list[list[dict[str, str]]]:
    return [q["MetricStat"]["Metric"]["Dimensions"] for q in call["MetricDataQueries"]]


def test_files_have_no_log(world: World) -> None:
    d = world.release()
    world.db.execute(
        update(Deployment).where(Deployment.id == uuid.UUID(d["id"])).values(outputs={"url": "x"})
    )
    world.db.commit()
    assert "no log" in logs(world, 400)["error"]["message"]
    assert metrics(world)["metrics"]["series"] == []


# ───────────────────────── who ─────────────────────────
def test_only_people_with_the_right_to_see_details(world: World) -> None:
    world.release()
    other = headers_for(make_user(world.db, "Somebody"))
    where = f"/environments/{world.environment.id}"
    for path in ("logs", "metrics"):
        answer = world.client.post(f"{where}/{path}", json={}, headers=other)
        assert answer.status_code == 404


def test_reading_the_logs_of_a_restricted_environment_is_noted_once(world: World) -> None:
    world.release()

    def looks() -> int:
        count = select(func.count()).where(AuditLog.action == "LOGS_READ")
        return world.db.scalar(count) or 0

    logs(world)
    assert looks() == 0
    world.db.execute(update(Environment).values(restricted=True))
    world.db.commit()
    for _ in range(3):  # the page asks again and again
        logs(world)
    metrics(world)
    assert looks() == 1


# ───────────────────────── a server ─────────────────────────
LINE = {"at": "2026-01-01T00:00:00Z", "service": "web", "copy_id": "abc", "text": "hello"}


def test_a_server_answers_with_its_next_call(vps: OnServer) -> None:
    world, agent = vps.world, vps.agent
    asked = logs(world, environment=vps.environment_id, search="hello")
    assert asked["state"] == "WAITING"
    address = f"/readings/{asked['id']}"
    assert world.get(address)["state"] == "WAITING"

    work = agent.ask()
    assert work["seconds"] == 3  # somebody is looking
    [question] = work["questions"]
    assert (question["id"], question["kind"]) == (asked["id"], "LOGS")
    assert question["question"]["app"] == f"cp-{vps.environment_id[:8]}"
    assert question["question"]["search"] == "hello"
    assert agent.ask()["questions"] == []  # given out once

    path = f"/agent/v1/questions/{asked['id']}/answer"
    agent.call("POST", path, {"logs": {"lines": [LINE], "more": False}}, 204)
    agent.call("POST", path, {"logs": {"lines": [LINE], "more": False}}, 404)  # answered
    done = world.get(address)
    assert (done["state"], done["logs"]["lines"][0]["text"]) == ("DONE", "hello")
    assert world.client.get(address, headers=world.h).status_code == 404  # and gone
    assert world.db.scalar(select(func.count()).select_from(ServerQuestion)) == 0


def test_a_server_answers_while_it_works(vps: OnServer) -> None:
    world, agent = vps.world, vps.agent
    _, order = vps.ordered()
    asked = metrics(world, environment=vps.environment_id, hours=1)
    [question] = agent.report(order, {"step": "APPLY", "status": "RUNNING"})["questions"]
    assert question["question"] == {"app": f"cp-{vps.environment_id[:8]}", "hours": 1}
    series = {"name": "latency", "of": "site", "unit": "milliseconds", "points": []}
    found = {"metrics": {"step_s": 60, "series": [series]}}
    agent.call("POST", f"/agent/v1/questions/{asked['id']}/answer", found, 204)
    assert world.get(f"/readings/{asked['id']}")["metrics"]["series"][0]["of"] == "site"
    agent.finish(order)


def test_answers_that_fail_or_never_come(vps: OnServer) -> None:
    world, agent = vps.world, vps.agent
    asked = logs(world, environment=vps.environment_id)
    path = f"/agent/v1/questions/{asked['id']}/answer"
    agent.call("POST", path, {"error": "too early"}, 404)  # not given out yet
    agent.ask()
    for wrong in ({}, {"logs": {"lines": []}, "error": "x"}, {"logs": {"lines": [LINE] * 501}}):
        agent.call("POST", path, wrong, 422)
    agent.call("POST", path, {"error": "Docker does not answer."}, 204)
    failed = world.get(f"/readings/{asked['id']}")
    assert (failed["state"], failed["message"]) == ("FAILED", "Docker does not answer.")

    asked = logs(world, environment=vps.environment_id)
    long_ago = datetime.now(UTC) - timedelta(minutes=3)
    world.db.execute(update(ServerQuestion).values(created_at=long_ago))
    world.db.commit()
    assert agent.ask() == {
        "handover": None,
        "order": None,
        "questions": [],
        "seconds": 20,
    }  # nobody waits any more
    late = world.get(f"/readings/{asked['id']}")
    assert (late["state"], "online" in late["message"]) == ("FAILED", True)


def test_an_answer_is_for_whoever_asked(vps: OnServer) -> None:
    world = vps.world
    asked = logs(world, environment=vps.environment_id)
    other = headers_for(make_user(world.db, "Somebody"))
    answer = world.client.get(f"/readings/{asked['id']}", headers=other)
    assert answer.status_code == 404
    # and only the server that was asked may answer
    second = join_other(vps)
    second.call("POST", f"/agent/v1/questions/{asked['id']}/answer", {"error": "x"}, 404)
    assert second.ask()["questions"] == []
    world.client.delete(f"/servers/{vps.agent.server_id}", headers=world.h)
    assert "not connected" in logs(world, 409, environment=vps.environment_id)["error"]["message"]


def join_other(vps: OnServer) -> Any:

    agent = Agent(vps.world.client)
    agent.join(token_in(add_server(vps.world, "other")))
    return agent
