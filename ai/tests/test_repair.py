"""Changes to code that make it ready for the cloud."""

from __future__ import annotations

import pytest
from cloudpilot_ai.analysis.repair import LOOPBACK, as_text, language_of, repair

from tests.test_analysis_golden import analyze


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        (
            "db.js",
            "const pool = new Pool({\n  host: 'db',\n  port: 5432,\n  user: 'app',\n"
            "  password: 'secret',\n  database: 'shop'\n})\n",
            "const pool = new Pool({\n  host: process.env.DB_HOST || 'db',\n  port: 5432,\n"
            "  user: process.env.DB_USER || 'app',\n"
            "  password: process.env.DB_PASSWORD || 'secret',\n"
            "  database: process.env.DB_NAME || 'shop'\n})\n",
        ),
        (
            "db.ts",
            "const url = 'postgres://app:app@db:5432/shop'\n",
            "const url = process.env.DATABASE_URL || 'postgres://app:app@db:5432/shop'\n",
        ),
        (
            "app.py",
            '"""Shop."""\nfrom __future__ import annotations\nimport psycopg\n\n'
            'conn = psycopg.connect(host="db", user="app", password="x", dbname="shop")\n',
            '"""Shop."""\nfrom __future__ import annotations\n\nimport os\nimport psycopg\n\n'
            'conn = psycopg.connect(host=os.environ.get("DB_HOST", "db"), '
            'user=os.environ.get("DB_USER", "app"), password=os.environ.get("DB_PASSWORD", "x"), '
            'dbname=os.environ.get("DB_NAME", "shop"))\n',
        ),
        (
            "config.php",
            "$db = ['host' => 'db', 'user' => 'app'];\n",
            "$db = ['host' => (getenv('DB_HOST') ?: 'db'), "
            "'user' => (getenv('DB_USER') ?: 'app')];\n",
        ),
        (
            "src/main/resources/application.properties",
            "spring.datasource.url=jdbc:postgresql://db:5432/shop\n"
            "spring.datasource.username=app\nspring.datasource.password=secret\n",
            "spring.datasource.url=jdbc:postgresql://${DB_HOST:db}:5432/${DB_NAME:shop}\n"
            "spring.datasource.username=${DB_USER:app}\n"
            "spring.datasource.password=${DB_PASSWORD:secret}\n",
        ),
        (
            "application.yml",
            "spring:\n  datasource:\n    url: jdbc:mysql://db/shop\n    username: app\n",
            "spring:\n  datasource:\n    url: jdbc:mysql://${DB_HOST:db}/${DB_NAME:shop}\n"
            "    username: ${DB_USER:app}\n",
        ),
        (
            "Program.java",
            'String host = "db";\n',
            'String host = System.getenv().getOrDefault("DB_HOST", "db");\n',
        ),
    ],
)
def test_a_host_of_compose_becomes_a_variable(path: str, before: str, after: str) -> None:
    made = repair(path, before, "db=postgresql")
    assert made is not None
    assert made[0] == after
    # once it is done there is nothing left to do
    assert repair(path, after, "db=postgresql") is None


def test_a_cache_has_names_of_its_own() -> None:
    made = repair("queue.js", "const r = new Redis('redis://redis:6379')\n", "redis=redis")
    assert made is not None
    assert "process.env.REDIS_URL || 'redis://redis:6379'" in made[0]
    made = repair(
        "queue.js", "const r = new Redis({ host: 'redis', password: 'x' })\n", "redis=redis"
    )
    assert made is not None
    assert (
        made[0]
        == "const r = new Redis({ host: process.env.REDIS_HOST || 'redis', password: 'x' })\n"
    )


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("notes.md", "host: 'db'\n"),  # not code
        ("main.go", 'db := sql.Open("postgres", "host=db user=app")\n'),  # no rule for it yet
        ("a.js", "const table = 'db'\n"),  # the word means something else
        ("a.js", "// host: 'db'\n"),
        ("a.js", "host: process.env.HOST || 'db'\n"),
        ("a.py", 'def broken(:\n  connect(host="db")\n'),
    ],
)
def test_what_is_not_sure_stays(path: str, text: str) -> None:
    assert repair(path, text, "db=postgresql") is None


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        ("s.js", "app.listen(3000, 'localhost')\n", "app.listen(3000, '0.0.0.0')\n"),
        ("s.js", "app.listen(3000, '127.0.0.1', done)\n", "app.listen(3000, '0.0.0.0', done)\n"),
        (
            "a.py",
            'uvicorn.run(app, host="127.0.0.1", port=8000)\n',
            'uvicorn.run(app, host="0.0.0.0", port=8000)\n',
        ),
        (
            "m.go",
            'http.ListenAndServe("localhost:8080", nil)\n',
            'http.ListenAndServe(":8080", nil)\n',
        ),
    ],
)
def test_a_server_listens_to_everybody(path: str, before: str, after: str) -> None:
    made = repair(path, before, LOOPBACK)
    assert made is not None
    assert made[0] == after


def test_the_analysis_says_what_the_rules_can_change() -> None:
    report = analyze(
        {
            "package.json": '{"name": "shop", "dependencies": {"express": "5", "pg": "8"}, '
            '"scripts": {"start": "node server.js"}}',
            "docker-compose.yml": "services:\n  db: {image: 'postgres:16'}\n  web: {build: .}\n",
            "Dockerfile": 'FROM node:22\nCMD ["node", "server.js"]\n',
            "server.js": "const db = connect({ host: 'db' })\napp.listen(3000, 'localhost')\n",
        }
    )
    found = {w.code: w.about for w in report.warnings if w.about}
    assert found == {"HARDCODED_HOST": "db=postgresql", "LISTENS_LOCALLY": "loopback"}


def test_words_for_the_pull_request() -> None:
    made = repair(
        "s.js", "const u = 'redis://redis:6379'\napp.listen(1, 'localhost')\n", "redis=redis"
    )
    assert made is not None
    assert as_text(made[1]) == (
        "- `s.js`, line 1: reads `REDIS_URL`, and keeps what stood there as the default"
    )
    assert language_of("x/application-prod.yaml") == "spring"
