"""How CloudPilot itself runs in AWS: identity without keys, one release step for the database,
tasks that are not ended in the middle of a job, and numbers about its own work."""

from __future__ import annotations

import json
import os
import signal
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine, NullPool, create_engine, make_url, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.core import metrics
from app.core.config import Settings, settings
from app.core.logging import RequestIDMiddleware
from app.db import release, wait
from app.deploy import aws, protection, runner
from app.integrations import github_app
from app.jobs import watch
from tests.deploy_world import build_world
from tests.fakes import FakeGitHub

ROLE = "arn:aws:iam::111122223333:role/cloudpilot-platform"


def told(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    """The metric lines written so far, as CloudWatch reads them."""
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if '"_aws"' in line]
    for line in lines:
        [group] = line["_aws"]["CloudWatchMetrics"]
        assert group["Namespace"] == "CloudPilot"
        assert all(name in line for name in group["Dimensions"][0])
        assert all(isinstance(line[m["Name"]], int | float) for m in group["Metrics"])
    return lines


# ───────────────────────── identity ─────────────────────────
class FakeSTS:
    def __init__(self, lasts: timedelta = timedelta(hours=1)) -> None:
        self.asked: list[dict[str, Any]] = []
        self.lasts = lasts

    def assume_role(self, **kwargs: Any) -> dict[str, Any]:
        self.asked.append(kwargs)
        number = len(self.asked)
        return {
            "Credentials": {
                "AccessKeyId": f"ASIA{number}",
                "SecretAccessKey": "s",
                "SessionToken": "t",
                "Expiration": datetime.now(UTC) + self.lasts,
            }
        }


@pytest.fixture
def sts(monkeypatch: pytest.MonkeyPatch) -> FakeSTS:
    fake = FakeSTS()
    monkeypatch.setattr(aws, "client", lambda session, service: fake)
    monkeypatch.setattr(aws, "_own_role", None)
    monkeypatch.setattr(settings, "cloudpilot_aws_access_key_id", None)
    monkeypatch.setattr(settings, "cloudpilot_aws_role_arn", ROLE)
    return fake


def test_without_keys_the_platform_works_with_a_role(sts: FakeSTS) -> None:
    assert aws.deploy_enabled()
    assert aws.platform_principal_arn() == ROLE  # what customers trust
    first = aws.platform_session().get_credentials()
    assert first is not None
    assert first.access_key == "ASIA1"
    aws.platform_session()
    assert [asked["RoleArn"] for asked in sts.asked] == [ROLE]  # kept, not asked for again

    aws.assume("arn:customer", external_id="ext", session_name="cp-1")
    assert sts.asked[-1]["ExternalId"] == "ext"
    assert sts.asked[-1]["DurationSeconds"] == 3600  # the most AWS allows one role for another


def test_the_platforms_role_is_taken_again_before_it_ends(sts: FakeSTS) -> None:
    sts.lasts = timedelta(minutes=10)
    aws.platform_session()
    aws.platform_session()
    assert len(sts.asked) == 2


def _access(*lasts: timedelta) -> aws.JobAccess:
    left = list(lasts)

    def take() -> aws.TempCredentials:
        number = len(lasts) - len(left) + 1
        ends = datetime.now(UTC) + left.pop(0)
        return aws.TempCredentials(f"ASIA{number}", "s", "t", ends, "cp-job")

    return aws.JobAccess(take)


def test_a_long_job_gets_new_credentials(tmp_path: Path) -> None:
    access = _access(timedelta(minutes=5), timedelta(hours=1))
    assert access.session_name == "cp-job"
    credentials = aws.session_for(access, "eu-central-1").get_credentials()
    assert credentials is not None
    assert credentials.get_frozen_credentials().access_key == "ASIA2"

    path = tmp_path / "credentials.json"
    access = _access(timedelta(hours=1), timedelta(hours=1))
    with access.kept_in(path, every_s=0.01):
        assert json.loads(path.read_text())["AccessKeyId"] == "ASIA1"
        assert path.stat().st_mode & 0o077 == 0
        object.__setattr__(access._taken, "expiration", datetime.now(UTC))
        end = time.monotonic() + 5
        while json.loads(path.read_text())["AccessKeyId"] != "ASIA2":
            assert time.monotonic() < end
            time.sleep(0.01)
        told_end = datetime.fromisoformat(json.loads(path.read_text())["Expiration"])
        assert told_end < access.current().expiration  # so they are asked for in time
    assert not path.exists()


def test_the_github_key_can_be_a_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_app, "_client", None)
    monkeypatch.setattr(settings, "github_app_id", "1")
    monkeypatch.setattr(settings, "github_app_private_key", "PEM")
    assert github_app.get_github_client()._app_key == "PEM"
    monkeypatch.setattr(github_app, "_client", None)


# ───────────────────────── database ─────────────────────────
def test_a_plain_address_of_a_hosted_database_works() -> None:
    made = Settings(database_url="postgresql://u:p@db:5432/app", ops_database_url=None)
    assert made.database_url == "postgresql+psycopg://u:p@db:5432/app"
    assert made.ops_database_url is None


def connect_to(url: URL) -> Engine:
    return create_engine(url, poolclass=NullPool)


def test_processes_wait_for_the_tables_of_their_version(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert wait.wait(migrated_engine)
    here = make_url(settings.database_url)
    assert not wait.wait(connect_to(here.set(database="postgres")), seconds=0.02, every=0.01)
    assert not wait.is_current(connect_to(here.set(port=1)))


def test_an_older_process_starts_on_a_newer_database(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Newer:
        def get_current_revision(self) -> str:
            return "a revision this version does not know"

    monkeypatch.setattr(wait.MigrationContext, "configure", lambda connection: Newer())
    assert wait.is_current(migrated_engine)


@pytest.fixture
def new_database(migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[URL]:
    """A database as a hosting service hands it out: empty."""
    here = make_url(settings.database_url)
    url = here.set(database=f"release_{uuid.uuid4().hex[:8]}_test")
    with migrated_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as admin:
        admin.exec_driver_sql(f"CREATE DATABASE {url.database}")
        monkeypatch.setattr(settings, "database_url", url.render_as_string(hide_password=False))
        monkeypatch.setattr(release, "engine", connect_to(url))
        yield url
        admin.exec_driver_sql(f"DROP DATABASE {url.database}")


def test_the_release_step_prepares_an_empty_database(
    new_database: URL, migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    role = f"ops_{uuid.uuid4().hex[:8]}"
    url = new_database.set(username=role, password="it's 'quoted'")
    monkeypatch.setattr(settings, "ops_database_url", url.render_as_string(hide_password=False))
    release.prepare()
    release.prepare()  # again changes nothing
    try:
        assert wait.is_current(connect_to(new_database))
        assert wait.is_current(connect_to(url))  # the console waits with its own role
        with connect_to(url).connect() as connection:
            plans = connection.scalars(text("SELECT code FROM plans ORDER BY code")).all()
            assert plans == ["AGENCY", "FREE", "PRO"]
        with connect_to(url).connect() as connection, pytest.raises(ProgrammingError):
            connection.execute(text("SELECT * FROM environment_variables"))
        with pytest.raises(OperationalError):
            connect_to(url.set(password="wrong")).connect()
    finally:
        with connect_to(new_database).begin() as connection:
            connection.exec_driver_sql(f"DROP OWNED BY {role}")
        with migrated_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP ROLE {role}")


# ───────────────────────── tasks ─────────────────────────
class Agent(BaseHTTPRequestHandler):
    """The ECS agent of a task."""

    heard: ClassVar[list[tuple[str, dict[str, Any]]]] = []

    def do_PUT(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.heard.append((self.path, body))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_: Any) -> None: ...


def test_a_task_is_protected_while_it_works(monkeypatch: pytest.MonkeyPatch) -> None:
    Agent.heard.clear()
    server = HTTPServer(("127.0.0.1", 0), Agent)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ECS_AGENT_URI", f"http://127.0.0.1:{server.server_port}/api/abc")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")  # never through the proxy
    try:
        with pytest.raises(ZeroDivisionError), protection.protected(90):
            _ = 1 / 0
    finally:
        server.shutdown()
        server.server_close()
    address = "/api/abc/task-protection/v1/state"
    assert Agent.heard == [
        (address, {"ProtectionEnabled": True, "ExpiresInMinutes": 90}),
        (address, {"ProtectionEnabled": False}),
    ]


def test_the_job_runs_without_protection_when_the_agent_is_silent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ECS_AGENT_URI", "http://127.0.0.1:1")
    with protection.protected(5):
        pass


def test_a_runner_that_is_asked_to_stop_takes_no_job(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_job(*_: Any) -> None:
        raise AssertionError("it looked for a job")

    monkeypatch.setattr(runner.sys, "argv", ["runner", "--once"])
    monkeypatch.setattr(runner.jobs, "claim", no_job)
    monkeypatch.setattr(runner.aws, "deploy_enabled", lambda: False)
    monkeypatch.setattr(runner.signing, "can_sign", lambda: False)
    before = {n: signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGINT)}
    timer = threading.Timer(0.1, os.kill, (os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        assert runner.main() == 0
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


# ───────────────────────── numbers ─────────────────────────
def test_no_numbers_unless_asked_for(capsys: pytest.CaptureFixture[str]) -> None:
    metrics.emit({"Requests": (1, "Count")}, Service="api")
    assert capsys.readouterr().out == ""


def test_a_process_says_that_it_is_there(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(settings, "metrics_enabled", True)
    stop = threading.Event()
    metrics.say_alive("worker", stop, every_s=0.01)
    time.sleep(0.05)
    stop.set()
    lines = told(capsys)
    assert len(lines) > 1
    assert {(line["Service"], line["Alive"]) for line in lines} == {("worker", 1)}


def test_requests_are_counted_and_health_checks_apart(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(settings, "metrics_enabled", True)
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware, service="some-api")

    @app.get("/broken")
    def broken() -> None:
        raise httpx.HTTPError("x")

    @app.get("/{path:path}")
    def anything(path: str) -> str:
        return path

    with TestClient(app, raise_server_exceptions=False) as client:
        client.get("/projects/a-long-id")
        client.get("/health/db")
    first, second = told(capsys)
    assert (first["Service"], first["Requests"], first["Errors"]) == ("some-api", 1, 0)
    assert "a-long-id" not in json.dumps(
        first
    )  # an address would be a metric of its own, and money
    assert second["Alive"] == 1
    assert "Latency" not in second


def test_queues_and_open_jobs_are_told(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world = build_world(client, db_session, fake_github, monkeypatch)
    monkeypatch.setattr(settings, "metrics_enabled", True)

    def open_jobs() -> dict[str, int]:
        capsys.readouterr()
        watch.tell(db_session)
        lines = told(capsys)
        queues = [line for line in lines if "Queue" in line]
        assert [line["Queue"] for line in queues] == ["Analyses", "Deployments", "Deliveries"]
        assert all(line["Stuck"] == 0 for line in queues)
        return {line["Service"]: line["OpenJobs"] for line in lines if "Service" in line}

    before = open_jobs()
    created = world.deploy()
    assert created["status"] == "SOURCE_QUEUED"
    assert open_jobs() == {**before, "worker": before["worker"] + 1}
    assert world.run("source") == "QUEUED"
    assert open_jobs() == {**before, "runner": before["runner"] + 1}
    assert world.run("plan") == "AWAITING_APPROVAL"
    assert open_jobs() == before  # a person's turn, not ours
