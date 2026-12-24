"""Workers beside a service, stores the customer has, and names that exist only in compose."""

from __future__ import annotations

import pytest
from cloudpilot_ai.contracts import ServiceType

from tests.test_analysis_golden import analyze as report

APP = {
    "requirements.txt": "fastapi==0.115.0\nuvicorn==0.30.0\ncelery==5.4.0\nredis==5.0.8\n",
    "main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
    "Dockerfile": "FROM python:3.12\nCOPY . .\nEXPOSE 8000\nCMD uvicorn main:app --port 8000\n",
}
COMPOSE = """services:
  jobs:
    build: .
    command: [celery, -A, main, worker]
  web:
    build: .
    ports: ["8000:8000"]
  watcher:
    build: .
    command: npm run dev
  redis: {image: "redis:7"}
"""


def test_one_image_run_twice_is_a_server_and_a_worker() -> None:
    found = report({**APP, "docker-compose.yml": COMPOSE})
    services = {s.name: s for s in found.services}
    assert set(services) == {"web", "jobs"}  # a command for development is not a worker
    assert services["web"].port == 8000
    worker = services["jobs"]
    assert worker.service_type is ServiceType.WORKER
    assert worker.metadata["runs_in"] == "web"
    assert worker.metadata["start_command"] == "celery -A main worker"


def test_a_service_without_ports_runs_in_the_background_unless_told_otherwise() -> None:
    compose = "services:\n  web: {build: ./web, ports: ['80:80']}\n  mailer: {build: ./mailer}\n"
    files = {
        "docker-compose.yml": compose,
        "web/Dockerfile": "FROM nginx\n",
        "mailer/Dockerfile": 'FROM debian\nCMD ["./mailer"]\n',
    }
    found = report(files)
    kinds = {s.name: s.service_type for s in found.services}
    assert kinds["mailer"] is ServiceType.WORKER
    [question] = [m for m in found.missing_info if m.key == "port:mailer"]
    assert not question.required
    answered = report(files, user_answers={"port:mailer": "9000"})
    mailer = next(s for s in answered.services if s.name == "mailer")
    assert (mailer.service_type, mailer.port) == (ServiceType.API, 9000)


def test_a_store_the_customer_has_is_not_an_obstacle() -> None:
    files = {**APP, "requirements.txt": APP["requirements.txt"] + "pymongo==4.8.0\n"}
    assert [m.key for m in report(files).missing_info] == ["datastore:mongodb"]
    found = report(files, user_answers={"datastore:mongodb": "existing"})
    assert "mongodb" not in {d.engine for d in found.data_stores}
    [note] = [w for w in found.warnings if w.code == "EXISTING_DATA_STORE"]
    assert "MONGODB_URI" in (note.suggested_action or "")
    assert found.recommendation is not None
    assert found.recommendation.automated_by_cloudpilot


def test_an_address_that_exists_only_in_compose_is_named() -> None:
    fixed = 'import redis\nredis.Redis(host="redis", port=6379)\n'
    flexible = 'import os, redis\nredis.Redis(host=os.getenv("REDIS_HOST", "redis"))\n'
    compose = {"docker-compose.yml": COMPOSE}
    [found] = [
        w
        for w in report({**APP, **compose, "cache.py": fixed}).warnings
        if w.code == "HARDCODED_HOST"
    ]
    assert found.evidence[0].file_path == "cache.py"
    assert "REDIS_URL" in (found.suggested_action or "")
    fine = report({**APP, **compose, "cache.py": flexible})
    assert "HARDCODED_HOST" not in {w.code for w in fine.warnings}


OWN = "FROM python:3.14\nCOPY pyproject.toml uv.lock ./\nCOPY --from=x /a /b\nCOPY backend ./b\n"
BUILD = "services:\n  api:\n    build: {context: ., dockerfile: api/Dockerfile}\n"


@pytest.mark.parametrize(
    ("more", "context"),
    [
        ({"compose.yml": BUILD}, "."),  # its author says so
        ({}, "."),  # nobody says so, but what it copies is only there
        ({"api/pyproject.toml": "", "api/uv.lock": "", "api/backend/x.py": ""}, None),
    ],
)
def test_a_dockerfile_is_built_from_the_folder_it_was_written_for(
    more: dict[str, str], context: str | None
) -> None:
    files = {"pyproject.toml": "", "uv.lock": "", "backend/main.py": "", "api/Dockerfile": OWN}
    api = next(s for s in report({**files, **more}).services if s.path == "api")
    assert api.metadata["dockerfile"] == "api/Dockerfile"
    assert api.metadata["build_context"] == context


@pytest.mark.parametrize(
    ("test", "route"),
    [
        (
            "[CMD, curl, -f, 'http://localhost:8000/api/v1/utils/health-check/']",
            "/api/v1/utils/health-check/",
        ),
        ("curl --fail http://127.0.0.1:${PORT}/up?full=1 || exit 1", "/up"),
        ("[CMD-SHELL, 'wget -qO- http://localhost:8000 || exit 1']", "/"),
        ("[CMD, pg_isready]", None),
        ("[NONE]", None),
    ],
)
def test_the_health_check_of_compose_says_what_to_ask(test: str, route: str | None) -> None:
    compose = "services:\n  web:\n    build: .\n    healthcheck:\n      test: " + test + "\n"
    [service] = report({**APP, "compose.yml": compose}).services
    assert service.health_endpoint == route


def test_the_health_check_of_a_dockerfile_says_what_to_ask() -> None:
    ask = "curl -f http://localhost:8000/_internal/alive || exit 1"
    check = f"HEALTHCHECK --interval=30s \\\n  CMD {ask}\n"
    [service] = report({**APP, "Dockerfile": APP["Dockerfile"] + check}).services
    assert service.health_endpoint == "/_internal/alive"
