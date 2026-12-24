"""Which variables a person is asked for before a release."""

from __future__ import annotations

import pytest

from tests.test_analysis_golden import analyze


def asked(files: dict[str, str]) -> dict[str, bool]:
    return {v.name: v.required for v in analyze(files).env_vars}


@pytest.mark.parametrize(
    ("path", "line", "required"),
    [
        ("main.py", 'x = os.environ["KEY_ID"]', True),
        ("main.py", 'x = os.getenv("KEY_ID")', True),
        ("main.py", 'x = os.getenv("KEY_ID", "a")', False),
        ("main.py", 'x = os.environ.get("KEY_ID") or "a"', False),
        ("main.py", 'x = env.bool("KEY_ID", default=False)', False),
        ("main.py", 'x = config("KEY_ID", cast=int)', True),
        ("main.py", 'x = config("KEY_ID", cast=int, default=1)', False),
        ("main.py", 'x = os.getenv("KEY_ID", "127.0.0.1,localhost").split(",")', True),
        ("server.js", "const x = process.env.KEY_ID || 'http://localhost:3000'", True),
        ("main.go", 'x := getEnv("KEY_ID", "localhost")', True),
        ("puma.rb", 'pidfile ENV["KEY_ID"] if ENV["KEY_ID"]', False),
        ("server.js", "const x = process.env.KEY_ID", True),
        ("server.js", "const x = process.env.KEY_ID || 'a'", False),
        ("server.js", "const x = process.env['KEY_ID'] ?? 'a'", False),
        ("server.js", "if (process.env.KEY_ID === 'on') start()", False),
        ("server.js", "if (!process.env.KEY_ID) use('memory')", False),
        ("server.js", "const { KEY_ID = 'a' } = process.env", False),
        ("server.js", "const { KEY_ID } = process.env", True),
        (
            "env.ts",
            "const s = z.object({\n  KEY_ID: z.string().min(1)\n}).parse(process.env)",
            True,
        ),
        ("env.ts", "z.object({\n  KEY_ID: z.string().optional()\n}); process.env", False),
        ("main.go", 'x := os.Getenv("KEY_ID")\nif x == "" {\n\tx = "a"\n}', False),
        ("main.go", 'x := os.Getenv("KEY_ID")\nif x == "" {\n\tlog.Fatal("no")\n}', True),
        ("main.go", 'x := getEnv("KEY_ID", "a")', False),
        ("App.java", '@Value("${KEY_ID:a}") String x;', False),
        ("App.java", 'String x = System.getenv("KEY_ID");', True),
        ("app.rb", "x = ENV['KEY_ID'] || 'a'", False),
        ("app.rb", "x = ENV.fetch('KEY_ID')", True),
        ("app.rb", "x = ENV.fetch('KEY_ID', 'a')", False),
        ("app.rb", "x = ENV['KEY_ID'] ? ENV['KEY_ID'].to_i : 5", False),
        ("config/app.php", "'key' => env('KEY_ID', 'a'),", False),
        ("config/app.php", "'key' => env('KEY_ID'),", True),
        ("Program.cs", 'var x = Environment.GetEnvironmentVariable("KEY_ID") ?? "a";', False),
        ("src/main.rs", 'let x = env::var("KEY_ID").unwrap_or("a".into());', False),
        ("src/main.rs", 'let x = env::var("KEY_ID").expect("KEY_ID");', True),
    ],
)
def test_a_value_of_its_own_means_nobody_has_to_answer(
    path: str, line: str, required: bool
) -> None:
    assert asked({path: line + "\n"}) == {"KEY_ID": required}


def test_what_the_program_sets_itself_is_no_question() -> None:
    assert asked({"main.py": 'os.environ["KEY_ID"] = "a"\n'}) == {}


def test_settings_classes_name_their_variables() -> None:
    settings = (
        "from pydantic_settings import BaseSettings\n\n\nclass Settings(BaseSettings):\n"
        '    model_config = SettingsConfigDict(env_prefix="SHOP_")\n'
        "    name: str\n    port_number: int = 8000\n    token: str = Field(...)\n"
        "    level: str = Field(default='info')\n\n    def url(self) -> str: ...\n"
    )
    assert asked({"config.py": settings}) == {
        "SHOP_NAME": True,
        "SHOP_PORT_NUMBER": False,
        "SHOP_TOKEN": True,
        "SHOP_LEVEL": False,
    }


def test_only_the_applications_own_names_are_asked_for() -> None:
    compose = (
        "services:\n  web:\n    build: .\n    environment: {GREETING: hi, UNUSED: x}\n"
        "  db:\n    image: postgres:16\n    environment: {POSTGRES_USER: a}\n"
    )
    found = asked(
        {
            "server.js": "listen(process.env.PORT)\nsay(process.env.GREETING)\n"
            "const COOKIE_NAME = 'a'\nset(`${COOKIE_NAME}=1`)\nif (process.env.CI) quiet()\n",
            "tests/server.test.js": "process.env.ONLY_IN_TESTS\n",
            "playwright.config.ts": "export default { url: process.env.E2E_URL }\n",
            "Dockerfile": "ARG NODE_VERSION=22\n"
            "FROM --platform=$BUILDPLATFORM node:${NODE_VERSION}\n"
            "COPY . .\nCMD node server.js --name $SHOP_NAME\n",
            "compose.yml": compose,
            ".env.example": "GREETING=hi\nFOR_A_TOOL=1\n",
        }
    )
    assert {name for name, required in found.items() if required} == {
        "PORT",
        "GREETING",
        "SHOP_NAME",
    }
    assert {name for name, required in found.items() if not required} == {"UNUSED", "FOR_A_TOOL"}


@pytest.mark.parametrize(
    ("more", "name"),
    [
        ({}, "SECRET_KEY_BASE"),
        ({"config/credentials.yml.enc": "abc=="}, "RAILS_MASTER_KEY"),
    ],
)
def test_rails_does_not_start_without_its_key(more: dict[str, str], name: str) -> None:
    rails = {"Gemfile": "source 'https://rubygems.org'\ngem 'rails', '~> 8.0'\n"}
    assert asked({**rails, **more}) == {name: True}


def test_spring_takes_its_database_from_the_environment() -> None:
    pom = (
        "<project><parent><groupId>org.springframework.boot</groupId>"
        "<artifactId>spring-boot-starter-parent</artifactId></parent><dependencies><dependency>"
        "<groupId>org.springframework.boot</groupId>"
        "<artifactId>spring-boot-starter-web</artifactId></dependency>"
        "<dependency><groupId>com.mysql</groupId><artifactId>mysql-connector-j</artifactId>"
        "</dependency></dependencies></project>"
    )
    resources = "src/main/resources"
    found = asked(
        {
            "pom.xml": pom,
            f"{resources}/application.properties": "a=${LEVEL:info}\nb=${TOKEN}\n",
            f"{resources}/application-mysql.properties": "spring.datasource.url=${MYSQL_URL}\n",
        }
    )
    assert {name for name, required in found.items() if required} == {
        "SPRING_DATASOURCE_PASSWORD",
        "SPRING_DATASOURCE_URL",
        "SPRING_DATASOURCE_USERNAME",
        "SPRING_PROFILES_ACTIVE",
        "TOKEN",
    }
    assert {name for name, required in found.items() if not required} == {"LEVEL", "MYSQL_URL"}
