"""Small repositories that cover every branch of the Dockerfile generator. Dicts, not files, for
the reason given in ``fixture_repos``."""

from __future__ import annotations

import json
from typing import Any

from tests import fixture_repos as repos


def package(name: str = "shop", **fields: Any) -> str:
    return json.dumps({"name": name, **fields})


EXPRESS: dict[str, Any] = {
    "dependencies": {"express": "4.19.2"},
    "scripts": {"start": "node server.js"},
}
SERVER = "const app = require('express')()\napp.listen(process.env.PORT || 3000)\n"
DJANGO_SETTINGS = (
    "import os\nSECRET_KEY = os.environ['DJANGO_SECRET_KEY']\nSTATIC_ROOT = 'staticfiles'\n"
    "DATABASES = {'default': {'URL': os.environ.get('DATABASE_URL')}}\n"
)

LARAVEL = {
    "name": "laravel/laravel",
    "require": {"php": "^8.2", "laravel/framework": "^12.0", "ext-gd": "*"},
}
WEB_PROJECT = """<Project Sdk="Microsoft.NET.Sdk.Web">
  <PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Npgsql.EntityFrameworkCore.PostgreSQL" Version="8.0.4" />
    <ProjectReference Include="..\\Shop.Core\\Shop.Core.csproj" />
  </ItemGroup>
</Project>
"""
LIBRARY = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup>
</Project>
"""

REPOSITORIES: dict[str, dict[str, str]] = {
    "php-laravel-vite": {
        "composer.json": json.dumps(LARAVEL),
        "composer.lock": json.dumps(
            {
                "packages": [
                    {
                        "name": "laravel/framework",
                        "version": "v12.1.0",
                        "require": {"php": "^8.2", "ext-mbstring": "*", "ext-openssl": "*"},
                    },
                    {
                        "name": "maatwebsite/excel",
                        "version": "3.1.0",
                        "require": {"php": "~8.2.0|~8.3.0 || ~8.4.0", "ext-zip": "*"},
                    },
                ]
            }
        ),
        ".env.example": "APP_KEY=\nDB_CONNECTION=pgsql\nREDIS_HOST=127.0.0.1\n",
        "artisan": "#!/usr/bin/env php\n<?php\n",
        "public/index.php": "<?php require __DIR__.'/../vendor/autoload.php';\n",
        "config/app.php": "<?php return ['key' => env('APP_KEY')];\n",
        "config/database.php": "<?php return ['redis' => env('REDIS_HOST')];\n",
        "database/migrations/0001_users.php": "<?php\n",
        "package.json": package(
            "front", scripts={"build": "vite build"}, devDependencies={"vite": "7.0.0"}
        ),
        "package-lock.json": "{}",
        "vite.config.js": "export default {}\n",
    },
    "php-symfony": {
        "composer.json": json.dumps(
            {
                "require": {
                    "php": ">=8.3",
                    "symfony/framework-bundle": "7.2.*",
                    "symfony/asset-mapper": "7.2.*",
                }
            }
        ),
        "composer.lock": '{"packages": []}',
        "symfony.lock": "{}",
        "public/index.php": "<?php\n",
        "bin/console": "#!/usr/bin/env php\n",
        ".env": "# defaults\nAPP_ENV=dev\nAPP_SECRET=made-up-for-this-test\nDEFAULT_URI=http://localhost\n"
        'DATABASE_URL="postgresql://app:pw@127.0.0.1:5432/app"\n'
        "MESSENGER_TRANSPORT_DSN='doctrine://default?auto_setup=0'\nHELLO=\"it's\"\n",
        "migrations/Version1.php": "<?php\n",
        "src/Kernel.php": "<?php\n",
    },
    "php-plain-pages": {
        "index.php": "<?php $db = new mysqli(getenv('DB_HOST'), getenv('DB_USER'));\n",
        "contact.php": "<?php echo 'hello';\n",
        "style.css": "body {}\n",
    },
    "dotnet-solution": {
        "Shop.sln": "",
        "global.json": '{"sdk": {"version": "8.0.100"}}',
        "Directory.Build.props": "<Project />",
        "src/Shop.Api/Shop.Api.csproj": WEB_PROJECT,
        "src/Shop.Api/Program.cs": "var app = WebApplication.CreateBuilder(args).Build();\n",
        "src/Shop.Core/Shop.Core.csproj": LIBRARY,
        "src/Shop.Core/Order.cs": "public record Order(int Id);\n",
        "tests/Shop.Tests/Shop.Tests.csproj": LIBRARY,
    },
    "dotnet-single-project": {
        "web.csproj": '<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup>'
        "<TargetFramework>net11.0</TargetFramework><AssemblyName>Site</AssemblyName>"
        "</PropertyGroup></Project>",
        "Program.cs": "WebApplication.Create(args).Run();\n",
    },
    "rust-axum": {
        "Cargo.toml": '[package]\nname = "links"\nversion = "0.1.0"\n\n[dependencies]\n'
        'axum = "0.8"\nsqlx = { version = "0.8", features = ["postgres", "runtime-tokio"] }\n',
        "Cargo.lock": '[[package]]\nname = "axum"\n\n[[package]]\nname = "openssl-sys"\n',
        "src/main.rs": 'fn main() { let port = std::env::var("PORT"); }\n',
        ".sqlx/query-1.json": "{}",
        ".cargo/config.toml": '[target.x86_64-unknown-linux-gnu]\nlinker = "clang"\n'
        'rustflags = ["-C", "link-arg=-fuse-ld=lld"]\n',
        "migrations/1_links.sql": "CREATE TABLE links (id int);\n",
        "static/app.css": "body {}\n",
    },
    "rust-workspace-member": {
        "Cargo.toml": '[workspace]\nmembers = ["services/*"]\n',
        "Cargo.lock": '[[package]]\nname = "prost-build"\n',
        "services/gate/Cargo.toml": '[package]\nname = "gate"\n\n[dependencies]\nrocket = "0.5"\n',
        "services/gate/src/main.rs": "fn main() {}\n",
        "services/gate/templates/index.html.hbs": "hello\n",
    },
    "monorepo-pnpm-next": {
        "package.json": package("top", private=True, packageManager="pnpm@10.4.1"),
        "pnpm-workspace.yaml": "packages:\n  - apps/*\n  - packages/*\n  - '!packages/old'\n",
        "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
        ".nvmrc": "22\n",
        "apps/web/package.json": package(
            "web",
            scripts={"build": "next build", "start": "next start"},
            dependencies={"next": "16.0.0", "react": "19.0.0", "@top/ui": "workspace:*"},
        ),
        "apps/web/app/page.tsx": "export default function Page() { return null }\n",
        "packages/ui/package.json": package(
            "@top/ui", scripts={"build": "tsc"}, dependencies={"@top/tokens": "workspace:*"}
        ),
        "packages/tokens/package.json": package("@top/tokens", scripts={"build": "node make.js"}),
        "packages/unused/package.json": package("@top/unused", scripts={"build": "exit 1"}),
        "packages/old/package.json": package("@top/old"),
    },
    "monorepo-bun-site": {
        "package.json": package("top", private=True, workspaces=["frontend", "packages/*"]),
        "bun.lock": '{"lockfileVersion": 1}\n',
        "frontend/package.json": package(
            "frontend",
            scripts={"build": "vite build"},
            dependencies={"react": "19.0.0"},
            devDependencies={"vite": "8.0.0"},
        ),
        "frontend/index.html": "<div id=root></div>\n",
        "frontend/src/main.tsx": "console.log(import.meta.env.VITE_API_URL)\n",
        "packages/emails/package.json": package("emails"),
    },
    "express-npm-nvmrc": {
        "package.json": package(**EXPRESS),
        "package-lock.json": "{}",
        ".nvmrc": "24\n",
        "server.js": SERVER,
    },
    "express-no-lockfile": repos.EXPRESS_MONGO,
    "express-procfile-shell": {
        "package.json": package(**EXPRESS),
        "yarn.lock": "# yarn lockfile v1\n",
        "Procfile": "release: node migrate.js\nweb: node server.js --port=$PORT\n",
        "server.js": SERVER,
    },
    "nest-yarn-berry-prisma": {
        "package.json": package(
            packageManager="yarn@4.5.0",
            engines={"node": ">=22 <25"},
            scripts={
                "build": "nest build",
                "start": "nest start",
                "start:prod": "node dist/main",
            },
            dependencies={"@nestjs/core": "11.0.0", "@prisma/client": "6.0.0", "prisma": "6.0.0"},
            devDependencies={"@nestjs/cli": "11.0.0"},
        ),
        "yarn.lock": "__metadata:\n  version: 8\n",
        ".yarnrc.yml": "nodeLinker: node-modules\n",
        "prisma/schema.prisma": 'datasource db {\n  provider = "postgresql"\n'
        '  url = env("DATABASE_URL")\n}\n',
        "prisma/migrations/0001_init/migration.sql": "select 1;\n",
        "src/main.ts": "await app.listen(process.env.PORT ?? 3000)\n",
        ".env.example": "DATABASE_URL=\n",
    },
    "nextjs-pnpm": {**repos.NEXTJS, ".env.example": "NEXT_PUBLIC_API_URL=\nDATABASE_URL=\n"},
    "nextjs-static-export": {
        **repos.NEXTJS,
        "next.config.ts": "export default { output: 'export' }\n",
    },
    "vite-spa": {
        "package.json": package(
            scripts={"dev": "vite", "build": "tsc && vite build"},
            dependencies={"react": "19.0.0"},
            devDependencies={"vite": "7.0.0", "typescript": "5.6.0"},
        ),
        "pnpm-lock.yaml": "lockfileVersion: '6.0'\n",
        "vite.config.ts": "export default { build: { outDir: 'web-dist' } }\n",
        "index.html": "<!doctype html><div id=root></div>",
        "src/main.tsx": "console.log(import.meta.env.VITE_API_URL)\n",
        ".env.example": "VITE_API_URL=\nVITE_STRIPE_SECRET=\n",
    },
    "express-bun": {
        "package.json": package(**EXPRESS, packageManager="bun@1.3.1"),
        "bun.lock": "{}",
        "server.js": SERVER,
    },
    "python-procfile-only": {
        "requirements.txt": "",
        "Procfile": "web: python server.py\n",
        "server.py": "import os\nport = int(os.getenv('PORT', 80))\n",
    },
    "angular": {
        "package.json": package(
            scripts={"start": "ng serve", "build": "ng build"},
            dependencies={"@angular/core": "20.0.0"},
            devDependencies={"@angular/cli": "20.0.0"},
        ),
        "package-lock.json": "{}",
        "angular.json": "{}",
        "src/main.ts": "bootstrapApplication(App)\n",
    },
    "plain-html": repos.STATIC_SITE,
    "npm-workspaces-root": {
        "package.json": package(**EXPRESS, workspaces=["libs/*"]),
        "package-lock.json": "{}",
        "server.js": SERVER,
        "libs/util/package.json": package("util"),
    },
    "fastapi-uv": {
        "pyproject.toml": '[project]\nname = "api"\nrequires-python = ">=3.12"\n'
        'dependencies = ["fastapi>=0.115", "psycopg[binary]>=3.2"]\n',
        "uv.lock": "version = 1\n",
        "app/main.py": "from fastapi import FastAPI\n\napp = FastAPI()\n",
    },
    "flask-poetry-factory": {
        "pyproject.toml": '[tool.poetry]\nname = "shop"\nversion = "0"\n'
        '[tool.poetry.dependencies]\npython = "^3.12"\nflask = "3.0.3"\npsycopg2 = "2.9"\n'
        'gunicorn = "23.0.0"\n',
        "poetry.lock": "",
        "shop/__init__.py": "from flask import Flask\n\n\n"
        "def create_app():\n    return Flask(__name__)\n",
    },
    "django-whitenoise": {
        "requirements.txt": "django==5.1\nwhitenoise==6.7\npsycopg2==2.9.9\ngunicorn==23.0.0\n",
        ".python-version": "3.13\n",
        "manage.py": "import os\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'shop.settings')"
        "\n",
        "shop/settings.py": DJANGO_SETTINGS,
        "shop/wsgi.py": "application = get_wsgi_application()\n",
    },
    "flask-old-pins-gunicorn-config": {
        "requirements.txt": "flask==2.0.1\npsycopg2-binary==2.9.5\ngunicorn==20.1.0\n",
        "Procfile": "web: gunicorn --config gunicorn_config.py app:app\n",
        "gunicorn_config.py": 'bind = "0.0.0.0:9090"\nworkers = 2\n',
        "app.py": "from flask import Flask\n\napp = Flask(__name__)\n",
    },
    "streamlit-pipenv": {
        "Pipfile": '[packages]\nstreamlit = "*"\n[requires]\npython_version = "3.12"\n',
        "Pipfile.lock": "{}",
        "dashboard.py": "import streamlit as st\nst.title('Sales')\n",
    },
    "celery-worker": {
        "requirements.txt": "celery==5.4.0\nredis==5.0.8\n",
        "tasks.py": "from celery import Celery\n\napp = Celery('shop')\n",
    },
    "go-gin": repos.GO_GIN,
    "go-cmd-assets": {
        "go.mod": "module acme/api\n\ngo 1.26\n\nrequire github.com/gin-gonic/gin v1.10.0\n",
        "go.sum": "",
        "cmd/server/main.go": 'package main\n\nimport "os"\n\nfunc main() {\n'
        '\tport := os.Getenv("PORT")\n\t_ = port\n}\n',
        "cmd/migrate/main.go": "package main\n\nfunc main() {}\n",
        "templates/index.tmpl": "<h1>hi</h1>",
        "static/app.css": "body {}",
    },
    "go-sqlite-cgo": {
        "go.mod": "module acme/api\n\ngo 1.26\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.10.0\n"
        "\tgithub.com/mattn/go-sqlite3 v1.14.24\n)\n",
        "main.go": 'package main\n\nfunc main() {\n\tr.Run(":8080")\n}\n',
    },
    "go-named-asset-folder": {
        "go.mod": "module acme/api\n\ngo 1.26\n\nrequire github.com/gin-gonic/gin v1.10.0\n",
        "main.go": 'package main\n\nfunc main() {\n\tr.LoadHTMLGlob("resources/*.html")\n'
        '\tr.Run(":8080")\n}\n',
        "resources/index.html": "<h1>hi</h1>",
        "docs/notes.txt": "not used by the program",
    },
    "spring-maven-no-wrapper": {k: v for k, v in repos.SPRING_BOOT.items() if k != "Dockerfile"},
    "spring-gradle-wrapper": {
        "build.gradle.kts": 'plugins {\n  id("org.springframework.boot") version "3.4.0"\n}\n'
        "java { toolchain { languageVersion = JavaLanguageVersion.of(21) } }\n"
        'dependencies { implementation("org.springframework.boot:spring-boot-starter-web") }\n',
        "gradlew": "#!/bin/sh\n",
        "gradle/wrapper/gradle-wrapper.properties": "distributionUrl=x\n",
        "src/main/java/com/acme/ShopApplication.java": "public class ShopApplication {}\n",
    },
    "rails-postgres": {
        "Gemfile": 'source "https://rubygems.org"\ngem "rails", "~> 8.0"\ngem "pg"\n'
        'gem "propshaft"\ngem "puma"\n',
        "Gemfile.lock": "GEM\n\nRUBY VERSION\n   ruby 3.4.2p100\n",
        "config/application.rb": "module Shop\nend\n",
        "config/puma.rb": 'port ENV.fetch("PORT", 3000)\n',
        "config.ru": "run Rails.application\n",
        "db/migrate/20260101000000_create_shops.rb": "class CreateShops\nend\n",
    },
}
