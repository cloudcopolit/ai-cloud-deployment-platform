"""PHP, .NET and Rust in the analysis: which folders are services, what they talk to, and what in
their repositories looks like something else. Each case was seen in a public repository."""

from __future__ import annotations

import json

from cloudpilot_ai.contracts import AnalysisReport, ServiceType

from tests.test_analysis_golden import analyze
from tests.test_topology import design

LARAVEL = json.dumps({"require": {"php": "^8.3", "laravel/framework": "^12", "ext-redis": "*"}})
WEB = '<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><TargetFramework>net10.0'
WEB += '</TargetFramework></PropertyGroup><ItemGroup><PackageReference Include="{0}" Version="1" />'
WEB += "</ItemGroup></Project>"


def services(report: AnalysisReport) -> dict[str, tuple[str | None, ServiceType | None]]:
    return {s.path or ".": (s.framework, s.service_type) for s in report.services}


def stores(report: AnalysisReport) -> set[str]:
    return {d.engine for d in report.data_stores}


# ───────────── PHP ─────────────
def test_a_laravel_application_with_a_large_front_end_is_php() -> None:
    """koel was taken for a site of Vue, because its package.json has a framework and a build."""
    report = analyze(
        {
            "composer.json": LARAVEL,
            "public/index.php": "<?php\n",
            ".env.example": "DB_CONNECTION=mysql\n",
            "package.json": '{"scripts": {"build": "vite build", "dev": "vite"}, '
            '"dependencies": {"vue": "3"}, "devDependencies": {"typescript": "5"}}',
            "index.html": "<html></html>",
        }
    )
    [service] = report.services
    assert (service.language, service.framework) == ("php", "Laravel")
    assert service.service_type is ServiceType.WEB
    assert not service.metadata.get("static_site")
    assert stores(report) == {"mysql", "redis"}


def test_a_workplace_for_developers_is_not_the_application() -> None:
    sail = (
        "services:\n  laravel.test:\n    build: {context: ./vendor/laravel/sail/runtimes/8.4}\n"
        "    ports: ['80:80']\n  mysql: {image: 'mysql/mysql-server:8.0'}\n"
    )
    report = analyze(
        {
            "composer.json": LARAVEL,
            "public/index.php": "<?php\n",
            "docker-compose.yml": sail,
            "docker/production/apache/Dockerfile": "FROM php:8.4-apache\nCOPY . /var/www\n",
            "docker/production/nginx/Dockerfile": "FROM php:8.4-fpm\nCOPY . /var/www\n",
        }
    )
    assert report.topology is None
    assert [s.framework for s in report.services] == ["Laravel"]


def test_pages_without_a_framework() -> None:
    report = analyze({"index.php": "<?php echo 1;\n", "wp-admin/index.php": "<?php\n"})
    assert services(report) == {".": ("PHP", ServiceType.WEB)}
    # a library has a composer.json and no page
    assert analyze({"composer.json": '{"name": "a/b"}', "src/A.php": "<?php\n"}).services == []


# ───────────── .NET ─────────────
def test_only_projects_that_run_are_services() -> None:
    report = analyze(
        {
            "src/Api/Api.csproj": WEB.format("Npgsql"),
            "src/Jobs/Jobs.csproj": '<Project Sdk="Microsoft.NET.Sdk.Worker"><ItemGroup>'
            '<PackageReference Include="Confluent.Kafka" /></ItemGroup></Project>',
            "src/Core/Core.csproj": '<Project Sdk="Microsoft.NET.Sdk"></Project>',
            "src/AppHost/AppHost.csproj": '<Project Sdk="Microsoft.NET.Sdk.Web">'
            '<Sdk Name="Aspire.AppHost.Sdk" /></Project>',
            "src/Checks/Checks.csproj": WEB.format("Microsoft.NET.Test.Sdk"),
        }
    )
    assert services(report) == {
        "src/Api": ("ASP.NET Core", ServiceType.API),
        "src/Jobs": (".NET", ServiceType.WORKER),
    }
    assert stores(report) == {"postgresql", "kafka"}


def test_a_project_belongs_to_the_dockerfile_that_builds_it() -> None:
    report = analyze(
        {
            "Dockerfile": "FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build\nCOPY . .\n"
            "RUN dotnet publish src/Shop/Shop.csproj -o /out\n"
            "FROM mcr.microsoft.com/dotnet/aspnet:10.0\nEXPOSE 8080\n"
            'ENTRYPOINT ["dotnet", "Shop.dll"]\n',
            "src/Shop/Shop.csproj": WEB.format("Serilog"),
        }
    )
    assert services(report) == {".": ("ASP.NET Core", ServiceType.API)}


def test_sql_server_runs_in_a_container_with_enough_memory() -> None:
    compose = (
        "services:\n  web:\n    build: {context: ., dockerfile: src/Web/Dockerfile}\n"
        "    ports: ['80:8080']\n    depends_on: [sqlserver]\n"
        "  sqlserver:\n    image: mcr.microsoft.com/mssql/server:2022-latest\n"
        "    ports: ['1433:1433']\n    environment: [ACCEPT_EULA=Y]\n"
    )
    report = analyze(
        {
            "docker-compose.yml": compose,
            "src/Web/Dockerfile": "FROM mcr.microsoft.com/dotnet/aspnet:10.0\nEXPOSE 8080\n",
            "src/Web/Web.csproj": WEB.format("Microsoft.EntityFrameworkCore.SqlServer"),
        }
    )
    assert [s.name for s in report.services] == ["web"]
    store = next(c for c in design(report).components if c.id == "sqlserver")
    assert store.config["role"] == "store"
    assert "path" not in store.config or store.config["path"] is None  # nobody outside sees it
    assert int(str(store.config["memory"])) >= 3072


# ───────────── Rust ─────────────
def test_a_rust_service_says_its_port_and_its_stores() -> None:
    report = analyze(
        {
            "Cargo.toml": '[package]\nname = "api"\n[dependencies]\naxum = "0.8"\n'
            'sqlx = { version = "0.8", features = ["mysql"] }\nredis = "1"\n',
            "Cargo.lock": "",
            "src/main.rs": 'let l = TcpListener::bind("0.0.0.0:4100").await?;\n',
        }
    )
    [service] = report.services
    assert (service.framework, service.port) == ("Axum", 4100)
    assert stores(report) == {"mysql", "redis"}


# ───────────── what only looks like a secret ─────────────
def test_patterns_and_values_for_tests_are_not_leaks() -> None:
    report = analyze(
        {
            "web.csproj": WEB.format("Npgsql"),
            "Program.cs": 'Regex.Match(url, @"postgres://(.*):(.*)@(.*):(.*)/(.*)");\n'
            'var text = $"Server=db;User Id=app;Password={match.Groups[2]}";\n',
            ".env.test": "APP_SECRET='$ecretf0rt3st'\n",
        }
    )
    assert "SECRET_COMMITTED" not in {b.code for b in report.blockers}
    leaked = analyze(
        {
            "web.csproj": WEB.format("Npgsql"),
            "Program.cs": 'var url = "postgres://app:Xk29sLq81mPz@db.shop.com:5432/shop";\n',
        }
    )
    assert "SECRET_COMMITTED" in {b.code for b in leaked.blockers}


# ───────────── services that find each other through a registry ─────────────
def test_spring_cloud_tells_the_registry_an_address_that_others_can_reach() -> None:
    """Petclinic: every service registered 169.254.172.2, a network card of AWS that each task
    has, and the gateway found nobody."""
    pom = (
        "<project><artifactId>{0}</artifactId><dependencies><dependency>"
        "<groupId>org.springframework.cloud</groupId>"
        "<artifactId>spring-cloud-starter-{1}</artifactId>"
        "</dependency></dependencies></project>"
    )
    compose = (
        "services:\n  lookup: {image: shop/lookup, ports: ['8761:8761']}\n"
        "  orders: {image: shop/orders, depends_on: [lookup]}\n"
        "  db: {image: 'mongo:8'}\n"
    )

    def told(starter: str) -> list[str]:
        files = {"docker-compose.yml": compose, "orders/pom.xml": pom.format("orders", starter)}
        name = "SPRING_CLOUD_INETUTILS_PREFERREDNETWORKS=10."
        return [
            c.id
            for c in design(analyze(files)).components
            if name in (c.config.get("environment") or [])  # type: ignore[operator]
        ]

    assert sorted(told("netflix-eureka-client")) == ["lookup", "orders"]
    assert told("config") == []


# ───────────── a description of an image that somebody published once ─────────────
def test_the_code_is_deployed_and_not_an_image_from_elsewhere() -> None:
    """Petclinic keeps manifests that run ``dsyer/petclinic``; its code is one application."""
    manifest = (
        "apiVersion: apps/v1\nkind: Deployment\nmetadata: {name: petclinic}\nspec:\n"
        "  template:\n    spec:\n      containers:\n"
        "        - {name: app, image: dsyer/petclinic, ports: [{containerPort: 8080}]}\n"
        "---\napiVersion: v1\nkind: Service\nmetadata: {name: petclinic}\n"
        "spec: {ports: [{port: 80, targetPort: 8080}]}\n"
    )
    database = (
        "apiVersion: apps/v1\nkind: Deployment\nmetadata: {name: demo-db}\nspec:\n"
        "  template:\n    spec:\n      containers:\n"
        "        - {name: postgres, image: 'postgres:18', ports: [{containerPort: 5432}]}\n"
    )
    files = {"k8s/petclinic.yml": manifest, "k8s/db.yml": database}
    assert analyze(files).topology is not None  # nothing but the manifests: they are deployed
    code = {"composer.json": LARAVEL, "public/index.php": "<?php\n"}
    report = analyze(files | code)
    assert report.topology is None
    assert [s.framework for s in report.services] == ["Laravel"]


# ───────────── which variables a person has to fill in ─────────────
def test_only_what_the_application_cannot_do_without_is_asked_for() -> None:
    """koel names 80 variables in its settings, nearly all of them for services it may use."""

    def required(files: dict[str, str]) -> set[str]:
        return {v.name for v in analyze(files).env_vars if v.required}

    settings = (
        "<?php return ['key' => env('APP_KEY'), 'mailgun' => env('MAILGUN_SECRET'),"
        " 'host' => env('DB_HOST', '127.0.0.1'), 'name' => env('APP_NAME', 'Shop')];\n"
    )
    laravel = {
        "composer.json": LARAVEL,
        "public/index.php": "<?php echo $_SERVER['REQUEST_URI'];\n",
        "config/app.php": settings,
        ".env.example": "DB_CONNECTION=mysql\n",
    }
    assert required(laravel) == {"APP_KEY", "DB_HOST"}

    symfony = {
        "composer.json": '{"require": {"symfony/framework-bundle": "7"}}',
        "public/index.php": "<?php\n",
        "config/packages/doctrine.yaml": "dbal: {url: '%env(resolve:DATABASE_URL)%'}\n",
        "config/packages/mailer.yaml": "dsn: '%env(MAILER_DSN)%'\nto: '%env(REPORTS_TO)%'\n"
        "copy: '%env(default::COPY_TO)%'\n",
        ".env": "DATABASE_URL=postgresql://app:pw@127.0.0.1/app\nMAILER_DSN=null://null\n",
    }
    assert required(symfony) == {"DATABASE_URL", "REPORTS_TO"}
