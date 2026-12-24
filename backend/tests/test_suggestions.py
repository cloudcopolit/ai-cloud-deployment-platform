"""What CloudPilot fills in by itself, and what a value may name."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.modules.environments.schemas import VariableWrite
from app.modules.environments.suggestions import make_up, suggest
from tests.deploy_world import World, build_world
from tests.fakes import FakeGitHub
from tests.test_environments_api import put_variables


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def report(*engines: str, language: str = "python", services: int = 1) -> dict[str, Any]:
    return {
        "data_stores": [{"engine": engine} for engine in engines],
        "services": [{"language": language}] * services,
    }


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("POSTGRES_SERVER", "{{DB_HOST}}"),
        ("DB_HOST_NAME", None),
        ("PGPORT", "{{DB_PORT}}"),
        ("POSTGRES_DB", "{{DB_NAME}}"),
        ("SHOP_DB_USERNAME", "{{DB_USER}}"),
        ("POSTGRES_PASSWORD", "{{DB_PASSWORD}}"),
        ("PG_DSN", "{{DATABASE_URL}}"),
        ("CELERY_BROKER_URL", "{{REDIS_URL}}"),
        ("DJANGO_ALLOWED_HOSTS", "{{APP_HOST}}"),
        ("NEXTAUTH_URL", "{{APP_URL}}"),
        ("BACKEND_CORS_ORIGINS", "{{APP_URL}}"),
        ("STRIPE_SECRET_KEY", None),
        ("GITHUB_CLIENT_SECRET", None),
        ("SENTRY_DSN", None),
        ("SMTP_HOST", None),
        ("LOG_LEVEL", None),
    ],
)
def test_names_that_say_what_they_want(name: str, value: str | None) -> None:
    found = suggest([name], report("postgresql", "redis"))
    assert (found[name].value if name in found else None) == value


def test_nothing_is_promised_that_is_not_there() -> None:
    assert suggest(["DB_HOST", "REDIS_URL"], report()) == {}


def test_java_wants_its_own_kind_of_address() -> None:
    names = [f"SPRING_DATASOURCE_{part}" for part in ("URL", "USERNAME", "PASSWORD")]
    names.append("SPRING_PROFILES_ACTIVE")
    found = suggest(names, report("mysql", language="java"))
    assert [found[name].value for name in names] == [
        "jdbc:mysql://{{DB_HOST}}:{{DB_PORT}}/{{DB_NAME}}",
        "{{DB_USER}}",
        "{{DB_PASSWORD}}",
        "mysql",
    ]


@pytest.mark.parametrize(("engine", "driver"), [("postgresql", "pgsql"), ("mysql", "mysql")])
def test_laravel_is_told_which_driver_to_use(engine: str, driver: str) -> None:
    laravel = report(engine, language="php")
    laravel["services"][0]["framework"] = "Laravel"
    names = ["DB_CONNECTION", "DB_HOST", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD", "APP_KEY"]
    found = suggest(names, laravel)
    assert found["DB_CONNECTION"].value == driver
    assert [found[n].value for n in names[1:5]] == [
        "{{DB_HOST}}",
        "{{DB_NAME}}",
        "{{DB_USER}}",
        "{{DB_PASSWORD}}",
    ]
    assert found["APP_KEY"].is_made_up
    assert "DB_CONNECTION" not in suggest(names, report(engine, language="go"))


@pytest.mark.parametrize(
    "name", ["SECRET_KEY", "DJANGO_SECRET_KEY", "SECRET_KEY_BASE", "JWT_SECRET", "NEXTAUTH_SECRET"]
)
def test_keys_of_the_applications_own_are_made_up(name: str) -> None:
    assert suggest([name], report())[name].is_made_up
    assert len(make_up(name)) >= 64
    assert make_up(name) != make_up(name)


def test_a_site_asks_the_same_address() -> None:
    assert suggest(["VITE_API_URL"], report(services=2))["VITE_API_URL"].value == ""
    assert suggest(["VITE_API_URL", "VITE_SECRET_KEY"], report()) == {}


@pytest.mark.parametrize(
    "wrong",
    [
        {"name": "A", "kind": "secret"},
        {"name": "A", "kind": "secret", "value": "x", "generate": True},
        {"name": "A", "kind": "plain", "generate": True},
        {"name": "A", "kind": "plain", "value": "postgres://{{DB_USER}}:{{DB_PASSWORD}}@x/y"},
    ],
)
def test_a_variable_has_one_source_and_no_secret_inside_a_plain_value(wrong: Any) -> None:
    with pytest.raises(ValidationError):
        VariableWrite.model_validate(wrong)


def test_a_made_up_secret_is_stored_and_never_shown(world: World) -> None:
    made = {"name": "SECRET_KEY", "kind": "secret", "generate": True}
    result = put_variables(world, set=[made, {"name": "EMPTY", "kind": "plain", "value": ""}])
    assert {v["name"]: v["plain_value"] for v in result["variables"]} == {
        "SECRET_KEY": None,
        "EMPTY": "",
    }
    [stored] = world.aws.secrets.values()
    value = json.loads(stored["versions"][stored["current"]])["SECRET_KEY"]
    assert len(value) == 64
    assert value not in json.dumps(result)


def test_a_value_may_only_name_what_the_design_has(world: World) -> None:
    host = {"name": "PG_HOST", "kind": "plain", "value": "{{DB_HOST}}"}
    cache = {"name": "CACHE", "kind": "plain", "value": "{{REDIS_HOST}}:1"}
    put_variables(world, set=[host, cache])
    refused = world.deploy(400, allow_missing_variables=True)
    [detail] = refused["error"]["details"]
    assert detail["code"] == "UNKNOWN_REFERENCE"
    assert "CACHE names {{REDIS_HOST}}" in detail["message"]
    world.client.put(
        f"/environments/{world.environment.id}/variables",
        json={"remove": ["CACHE"]},
        headers=world.h,
    )
    world.deploy(allow_missing_variables=True)
