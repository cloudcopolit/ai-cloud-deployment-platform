"""Environments, their variables and their domain (ADR-036..039). The rule behind most of these
tests: a secret value goes to the customer's account and is never stored, shown or logged here."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AuditLog, EnvironmentVariable, TeamMember
from app.modules.environments import service as environments
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_account, make_environment, make_user
from tests.fakes import FakeGitHub

VALUE = "s3cret-value-that-must-not-leak"


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def create(world: World, status: int = 201, **values: Any) -> Any:
    body = {"name": "staging", "size": "staging"} | values
    return world.post(f"/projects/{world.project.id}/environments", body, status)


def patch(world: World, body: dict[str, Any], status: int = 200) -> Any:
    response = world.client.patch(
        f"/environments/{world.environment.id}", json=body, headers=world.h
    )
    assert response.status_code == status, response.text
    return response.json()


def put_variables(world: World, status: int = 200, **body: Any) -> Any:
    response = world.client.put(
        f"/environments/{world.environment.id}/variables", json=body, headers=world.h
    )
    assert response.status_code == status, response.text
    return response.json()


def secret(name: str, value: str = VALUE) -> dict[str, str]:
    return {"name": name, "kind": "secret", "value": value}


def plain(name: str, value: str) -> dict[str, str]:
    return {"name": name, "kind": "plain", "value": value}


# ───────────────────────── environments ─────────────────────────
def test_the_size_gives_the_starting_values(world: World) -> None:
    small = create(world)
    large = create(world, name="prod", size="production")
    assert (small["settings"]["min_tasks"], large["settings"]["min_tasks"]) == (1, 2)
    assert (small["protected"], large["protected"]) == (False, True)
    assert large["settings"]["database"]["multi_az"] is True
    assert small["settings"]["access"] == "private"  # opening it is a decision
    assert small["has_infrastructure"] is False
    names = [e["name"] for e in world.get(f"/projects/{world.project.id}/environments")]
    assert names == ["dev", "staging", "prod"] or set(names) == {"dev", "staging", "prod"}


def test_every_setting_can_be_chosen_at_the_start(world: World) -> None:
    mine = create(
        world,
        aws_account_id=str(world.account.id),
        settings={"cpu": 1024, "memory": 4096, "database": {"storage_gb": 30}},
    )
    assert (mine["settings"]["cpu"], mine["settings"]["memory"]) == (1024, 4096)
    assert mine["settings"]["database"]["storage_gb"] == 30
    assert mine["settings"]["database"]["instance_class"] == "db.t4g.micro"
    assert mine["aws_account_id"] == str(world.account.id)


def test_a_name_is_used_once_per_project(world: World) -> None:
    assert "already has" in create(world, 409, name="dev")["error"]["message"]
    create(world, 422, name="Not A Name")


@pytest.mark.parametrize(
    ("settings", "part"),
    [
        ({"cpu": 256, "memory": 8192}, "Fargate combination"),
        ({"min_tasks": 5, "max_tasks": 2}, "cannot be fewer"),
        ({"allowed_cidrs": ["10.0.0.0/8"]}, "no wider than /16"),
        ({"allowed_cidrs": ["2001:db8::/32"]}, "IPv4"),
        ({"egress_ports": [70000]}, "between 1 and 65535"),
        ({"database": {"instance_class": "db.x99.huge"}}, "Choose one of"),
        ({"database": {"storage_gb": 100, "max_storage_gb": 101}}, "at least 10%"),
        ({"log_days": 2}, "log_days"),
        ({"surprise": 1}, "surprise"),
    ],
)
def test_settings_that_aws_would_refuse_are_explained(
    world: World, settings: dict[str, Any], part: str
) -> None:
    refused = patch(world, {"settings": settings}, 400)
    assert part in json.dumps(refused["error"]["details"])


def test_a_partial_change_keeps_the_rest_and_is_audited(world: World) -> None:
    after = patch(world, {"settings": {"access": "public", "database": {"backup_days": 7}}})
    assert after["settings"]["access"] == "public"
    assert after["settings"]["allowed_cidrs"] == ["203.0.113.7/32"]
    assert after["settings"]["database"]["backup_days"] == 7
    entry = world.db.scalar(select(AuditLog).where(AuditLog.action == "ENVIRONMENT_UPDATED"))
    assert entry is not None
    assert entry.details["changed"] == ["access", "database.backup_days"]
    patch(world, {"settings": {"access": "public"}})  # no change, no entry
    entries = world.db.scalars(select(AuditLog).where(AuditLog.action == "ENVIRONMENT_UPDATED"))
    assert len(entries.all()) == 1


def test_changes_after_a_deployment_are_shown_as_pending(world: World) -> None:
    world.release()
    assert patch(world, {"settings": {"memory": 1024}})["pending_settings"] == ["memory"]


def test_only_an_owner_lifts_the_protection(world: World) -> None:
    admin = make_user(world.db)
    world.db.add(TeamMember(team_id=world.team.id, user_id=admin.id, role="ADMIN"))
    world.db.commit()
    path, h = f"/environments/{world.environment.id}", headers_for(admin)
    assert world.client.patch(path, json={"protected": True}, headers=h).json()["protected"]
    assert world.client.patch(path, json={"protected": False}, headers=h).status_code == 403
    assert patch(world, {"protected": False})["protected"] is False


def test_an_environment_with_resources_stays_in_its_account(world: World) -> None:
    other = make_account(world.db, world.team)
    body = {"aws_account_id": str(other.id)}
    assert patch(world, body)["aws_account_id"] == str(other.id)
    patch(world, {"aws_account_id": str(world.account.id)})
    waiting = world.deploy(source={"type": "image", "image_uri": _image(world)})
    assert "running deployment" in patch(world, body, 409)["error"]["message"]
    world.post(f"/deployments/{waiting['id']}/cancel")
    put_variables(world, set=[secret("KEY")])
    assert "already has resources" in patch(world, body, 409)["error"]["message"]
    patch(world, {"aws_account_id": str(uuid.uuid4())}, 404)


def _image(world: World) -> str:
    account = world.account
    host = f"{account.aws_account_id}.dkr.ecr.{account.default_region}.amazonaws.com"
    return f"{host}/mine@sha256:" + "a" * 64


def test_an_environment_is_removed_after_its_infrastructure(world: World) -> None:
    path = f"/environments/{world.environment.id}"
    world.release()
    refused = world.client.delete(path, headers=world.h)
    assert refused.status_code == 409
    world.post(f"{path}/destroy", {"confirm": "dev"})
    world.run("destroy")
    put_variables(world, set=[secret("KEY")])
    assert world.client.delete(path, headers=world.h).status_code == 204
    assert world.aws.secrets == {}  # nothing stays behind in the customer's account
    assert world.client.get(path, headers=world.h).status_code == 404
    assert create(world, name="dev")["name"] == "dev"  # the name is free again


def test_other_teams_see_nothing_and_viewers_change_nothing(world: World) -> None:
    member, stranger = make_user(world.db), make_user(world.db)
    world.db.add(TeamMember(team_id=world.team.id, user_id=member.id, role="VIEWER"))
    world.db.commit()
    path = f"/environments/{world.environment.id}"
    for user, reads, writes in ((member, 200, 403), (stranger, 404, 404)):
        h = headers_for(user)
        assert world.client.get(path, headers=h).status_code == reads
        assert world.client.get(f"{path}/variables", headers=h).status_code == reads
        assert world.client.get(f"{path}/domain", headers=h).status_code == reads
        assert world.client.patch(path, json={}, headers=h).status_code == writes
        assert world.client.put(f"{path}/variables", json={}, headers=h).status_code == writes
        assert (
            world.client.post(f"{path}/domain", json={"name": "a.example.com"}, headers=h)
        ).status_code == writes
        assert world.client.delete(path, headers=h).status_code == writes


# ───────────────────────── variables ─────────────────────────
def test_a_secret_goes_to_the_customers_account_and_nowhere_else(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    result = put_variables(world, set=[secret("JWT_SECRET"), plain("LOG_LEVEL", "info")])
    assert [(v["name"], v["kind"], v["plain_value"]) for v in result["variables"]] == [
        ("JWT_SECRET", "secret", None),
        ("LOG_LEVEL", "plain", "info"),
    ]
    ((name, stored),) = world.aws.secrets.items()
    assert name == f"cloudpilot/{world.environment.id}/app"
    assert json.loads(stored["versions"][stored["current"]]) == {"JWT_SECRET": VALUE}

    assert VALUE not in json.dumps(result)
    assert VALUE not in caplog.text
    tables = world.db.scalars(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    ).all()
    for table in tables:
        rows = world.db.execute(text(f'SELECT t::text FROM "{table}" t')).scalars()  # noqa: S608
        assert not any(VALUE in row for row in rows), table


def test_the_session_that_writes_secrets_can_do_nothing_else(world: World) -> None:
    put_variables(world, set=[secret("KEY")])
    session = world.aws.sessions[-1]
    policy = json.loads(session["Policy"])["Statement"][0]
    assert all(a.startswith("secretsmanager:") for a in policy["Action"])
    assert policy["Resource"][0].endswith(f"cloudpilot/{world.environment.id}/app-*")
    assert session["ExternalId"] == world.account.external_id


def test_the_database_cannot_hold_a_secret_value(world: World) -> None:
    world.db.add(
        EnvironmentVariable(
            environment_id=world.environment.id, name="X", kind="secret", plain_value=VALUE
        )
    )
    with pytest.raises(IntegrityError):
        world.db.flush()
    world.db.rollback()


def test_change_and_remove_make_a_new_version(world: World) -> None:
    put_variables(world, set=[secret("A", "1"), secret("B", "2"), plain("C", "3")])
    put_variables(world, set=[secret("A", "one"), plain("B", "visible")], remove=["C", "NOPE"])
    ((_, stored),) = world.aws.secrets.items()
    assert json.loads(stored["versions"][stored["current"]]) == {"A": "one"}
    assert len(stored["versions"]) == 2
    now = world.get(f"/environments/{world.environment.id}/variables")["variables"]
    assert [(v["name"], v["kind"], v["plain_value"]) for v in now] == [
        ("A", "secret", None),
        ("B", "plain", "visible"),
    ]
    put_variables(world, remove=["A"])
    assert json.loads(stored["versions"][stored["current"]]) == {}


def test_changes_wait_for_the_next_deployment(world: World) -> None:
    path = f"/environments/{world.environment.id}/variables"
    put_variables(world, set=[plain("FLAG", "a")])
    assert world.get(path)["pending"] is False  # nothing runs yet
    world.release()
    assert world.get(path)["pending"] is False
    assert put_variables(world, set=[plain("FLAG", "b")])["pending"] is True


@pytest.mark.parametrize(
    "body",
    [
        {"set": [{"name": "PORT", "kind": "plain", "value": "1"}]},
        {"set": [{"name": "1BAD", "kind": "plain", "value": "1"}]},
        {"set": [plain("A", "1"), plain("A", "2")]},
    ],
)
def test_names_that_cannot_work_are_refused(world: World, body: dict[str, Any]) -> None:
    put_variables(world, 422, **body)


def test_a_refused_value_is_not_repeated_in_the_error(world: World) -> None:
    refused = put_variables(world, 422, set=[secret("KEY", VALUE * 2000)])
    assert VALUE not in json.dumps(refused)
    big = [secret(f"K{i}", "x" * 16_000) for i in range(4)]
    assert "60 KB" in put_variables(world, 400, set=big)["error"]["message"]


def test_aws_saying_no_leaves_everything_as_it_was(world: World) -> None:
    world.aws.fail["secretsmanager:CreateSecret"] = "AccessDeniedException"
    refused = put_variables(world, 502, set=[secret("KEY")])
    assert "AccessDeniedException" in refused["error"]["message"]
    assert VALUE not in json.dumps(refused)
    assert world.get(f"/environments/{world.environment.id}/variables")["variables"] == []


def test_secrets_need_a_verified_account_and_plain_values_do_not(world: World) -> None:
    lonely = make_environment(world.db, world.project, None, name="lonely")
    path = f"/environments/{lonely.id}/variables"
    ok = world.client.put(path, json={"set": [plain("A", "1")]}, headers=world.h)
    assert ok.status_code == 200
    refused = world.client.put(path, json={"set": [secret("B")]}, headers=world.h)
    assert (refused.status_code, "Choose an AWS account" in refused.text) == (400, True)


def test_names_the_code_reads_are_suggested(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = {
        "requirements.txt": "fastapi==0.115.0\nuvicorn==0.32.0\n",
        "main.py": 'import os\nfrom fastapi import FastAPI\nK = os.environ["PAYMENTS_KEY"]\n'
        "app = FastAPI()\n",
        "Dockerfile": 'FROM python:3.12-slim\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
    }
    world = build_world(client, db_session, fake_github, monkeypatch, files)
    path = f"/environments/{world.environment.id}/variables"
    assert world.get(path)["missing"] == ["PAYMENTS_KEY"]
    assert put_variables(world, set=[secret("PAYMENTS_KEY")])["missing"] == []


# ───────────────────────── domain ─────────────────────────
def add_domain(world: World, name: str = "App.Example.com.", status: int = 201) -> Any:
    return world.post(f"/environments/{world.environment.id}/domain", {"name": name}, status)


def test_a_domain_from_the_request_to_the_first_visitor(world: World) -> None:
    path = f"/environments/{world.environment.id}/domain"
    assert world.get(path) is None
    asked = add_domain(world)
    assert (asked["name"], asked["status"]) == ("app.example.com", "PENDING_VALIDATION")
    assert asked["records"] == [
        {
            "purpose": "certificate",
            "name": "_x.app.example.com",
            "type": "CNAME",
            "value": "_y.acm-validations.aws",
        }
    ]
    add_domain(world, "other.example.com", 409)

    waiting = world.deploy()
    assert waiting["domain"] is None  # the first release does not wait for DNS
    world.post(f"/deployments/{waiting['id']}/cancel")

    (certificate,) = world.aws.certificates.values()
    certificate["Status"] = "ISSUED"
    assert world.get(path)["status"] == "ISSUED"
    done = world.release()
    assert done["domain"] == "app.example.com"
    traffic = world.get(path)["records"][1]
    assert (traffic["purpose"], traffic["value"]) == ("traffic", "d111.cloudfront.net")


def test_removing_a_domain_removes_its_certificate(world: World) -> None:
    path = f"/environments/{world.environment.id}/domain"
    assert world.client.delete(path, headers=world.h).status_code == 404
    add_domain(world)
    refused = world.client.delete(f"/environments/{world.environment.id}", headers=world.h)
    assert (refused.status_code, "domain first" in refused.text) == (409, True)
    # still attached to the distribution: the certificate goes later, the domain now
    world.aws.fail["acm:DeleteCertificate"] = "ResourceInUseException"
    assert world.client.delete(path, headers=world.h).status_code == 204
    assert world.get(path) is None


def test_aws_errors_about_domains_are_upstream_errors(world: World) -> None:
    world.aws.fail["acm:RequestCertificate"] = "LimitExceededException"
    add_domain(world, status=502)
    world.aws.fail.clear()
    add_domain(world)
    path = f"/environments/{world.environment.id}/domain"
    world.aws.fail = {
        "acm:DescribeCertificate": "ThrottlingException",
        "acm:DeleteCertificate": "ThrottlingException",
    }
    assert world.client.get(path, headers=world.h).status_code == 502
    assert world.client.delete(path, headers=world.h).status_code == 502


@pytest.mark.parametrize("name", ["localhost", "http://x.example.com", "*.example.com", "a b.com"])
def test_only_a_plain_host_name_is_a_domain(world: World, name: str) -> None:
    add_domain(world, name, 422)


# ───────────────────────── prices ─────────────────────────
def test_sizes_come_with_their_price_for_this_project(world: World) -> None:
    path = f"/projects/{world.project.id}/environment-sizes"
    sizes = world.get(f"{path}?region=eu-west-1")
    assert [s["size"] for s in sizes] == ["development", "staging", "production"]
    assert 0 < sizes[0]["monthly_usd"] < sizes[2]["monthly_usd"]
    refused = world.client.get(f"{path}?region=mars-1", headers=world.h)
    assert (refused.status_code, "no prices for mars-1" in refused.text) == (400, True)


def test_a_change_is_priced_before_it_is_saved(world: World) -> None:
    path = f"/environments/{world.environment.id}"
    now = world.post(f"{path}/estimate")
    assert (now["region"], now["database"]) == ("eu-west-1", "postgres")
    larger = world.post(f"{path}/estimate", {"settings": {"min_tasks": 2, "max_tasks": 2}})
    assert larger["monthly_usd"] > now["monthly_usd"]
    assert world.get(path)["settings"]["min_tasks"] == 1
    world.post(f"{path}/estimate", {"settings": {"min_tasks": 9, "max_tasks": 2}}, 400)


def test_an_environment_that_only_its_maker_can_open(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    where = ["203.0.113.7"]
    monkeypatch.setattr(environments, "client_ip", lambda request: where[0])
    mine = create(world, name="mine", only_from_here=True)
    assert (mine["settings"]["access"], mine["settings"]["allowed_cidrs"]) == (
        "private",
        ["203.0.113.7/32"],
    )
    assert create(world, name="plain")["settings"]["allowed_cidrs"] == []
    where[0] = "2001:db8::7"
    said = create(world, 400, name="other", only_from_here=True)
    assert "Only IPv4 addresses" in said["error"]["message"]
