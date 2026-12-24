"""Python web applications and workers (Django, Flask, FastAPI, Streamlit, Celery, …)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from cloudpilot_ai.contracts import Evidence
from cloudpilot_ai.deployment.dockerfile.context import (
    RUNTIME_HOME,
    RUNTIME_USER,
    Context,
    apt_install,
    writable_workdir,
)
from cloudpilot_ai.deployment.dockerfile.model import (
    BuildPlan,
    BuildStage,
    Copy,
    NeedsAnswer,
    Run,
    Step,
    Unsupported,
)
from cloudpilot_ai.deployment.dockerfile.providers.node import shell_command
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput
from cloudpilot_ai.deployment.dockerfile.wheels import (
    NOT_COMPILABLE,
    DependencyLimit,
    compiled_from_source,
    python_limits,
)

VENV = "/opt/venv"
ANY_ADDRESS = "0.0.0.0"  # noqa: S104 - a container is reached through its published port
UV_VERSION, POETRY_VERSION, PIPENV_VERSION = "0.14.0", "2.5.3", "2026.14.4"
SERVERS = {"gunicorn": "27.0.1", "uvicorn": "0.58.0"}
IGNORE = ["**/__pycache__", "**/*.pyc", ".venv", "venv", ".pytest_cache", ".mypy_cache", ".tox"]
MANIFESTS = ("requirements.txt", "pyproject.toml", "Pipfile", "setup.py")

# Shared libraries that packages load at run time (Debian 13). Build headers are already in the
# full Python image used by the build stage.
SYSTEM_LIBRARIES = {
    "psycopg2": ("libpq5",),
    "psycopg": ("libpq5",),
    "mysqlclient": ("libmariadb3",),
    "opencv-python": ("libgl1", "libglib2.0-0t64"),
    "opencv-contrib-python": ("libgl1", "libglib2.0-0t64"),
    "weasyprint": ("libpango-1.0-0", "libpangoft2-1.0-0", "libharfbuzz-subset0"),
    "python-magic": ("libmagic1t64",),
    "pyodbc": ("unixodbc",),
    "gdal": ("gdal-bin",),
}


@dataclass
class Installer:
    files: list[str]
    commands: list[str]
    cache: list[str]
    env: dict[str, str] = field(default_factory=dict)
    needs_source: bool = False


def _name(requirement: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9][\w.-]*)", requirement)
    return re.sub(r"[-_.]+", "-", match.group(1)).lower() if match else ""


def declared_packages(repo: RepoView) -> set[str]:
    names: set[str] = set()
    for line in (repo.read("requirements.txt") or "").splitlines():
        text = line.split("#", 1)[0].strip()
        if text and not text.startswith("-"):
            names.add(_name(text))
            # psycopg[binary] ships its own libpq; plain psycopg needs the system library.
            if re.match(r"psycopg\s*\[[^\]]*binary", text):
                names.discard("psycopg")
                names.add("psycopg-binary")
    project = repo.toml("pyproject.toml")
    for spec in (project.get("project") or {}).get("dependencies") or []:
        if isinstance(spec, str):
            names.add("psycopg-binary" if re.match(r"psycopg\[.*binary", spec) else _name(spec))
    poetry = ((project.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
    names |= {_name(n) for n in poetry}
    names |= {_name(n) for n in repo.toml("Pipfile").get("packages") or {}}
    return names - {"", "python"}


def python_constraint(repo: RepoView) -> tuple[str | None, Evidence | None]:
    lines = [ln.strip() for ln in (repo.read(".python-version") or "").splitlines()]
    pinned = next((ln for ln in lines if ln and not ln.startswith("#")), None)
    if pinned:
        return pinned.removeprefix("python-"), repo.evidence(
            ".python-version", "version_file", pinned
        )
    runtime = (repo.read("runtime.txt") or "").strip()
    if runtime.startswith("python-"):
        return runtime.removeprefix("python-"), repo.evidence("runtime.txt", "version_file")
    tool = repo.tool_version("python")
    if tool:
        return tool, repo.evidence(".tool-versions", "version_file", tool)
    project = repo.toml("pyproject.toml")
    requires = (project.get("project") or {}).get("requires-python")
    poetry = ((project.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
    for value in (requires, poetry.get("python")):
        if isinstance(value, str):
            return value, repo.evidence("pyproject.toml", "pyproject", value)
    pipenv = (repo.toml("Pipfile").get("requires") or {}).get("python_version")
    if isinstance(pipenv, str):
        return pipenv, repo.evidence("Pipfile", "pipfile", pipenv)
    return None, None


def installer(ctx: Context) -> Installer:
    repo = ctx.repo

    def chosen(path: str, label: str) -> None:
        ctx.fact("Package manager", label, "detected", evidence=repo.evidence(path, "lockfile"))

    if repo.exists("uv.lock"):
        chosen("uv.lock", f"uv {UV_VERSION}")
        return Installer(
            files=["pyproject.toml", "uv.lock"],
            commands=[
                f"pip install --no-cache-dir uv=={UV_VERSION}",
                "uv sync --frozen --no-dev --no-install-project",
            ],
            cache=["/root/.cache/uv"],
            env={
                "UV_PROJECT_ENVIRONMENT": VENV,
                "UV_LINK_MODE": "copy",
                "UV_PYTHON_DOWNLOADS": "never",
            },
        )
    if repo.exists("poetry.lock"):
        chosen("poetry.lock", f"Poetry {POETRY_VERSION}")
        return Installer(
            files=["pyproject.toml", "poetry.lock"],
            commands=[
                f"pip install --no-cache-dir poetry=={POETRY_VERSION}",
                f"python -m venv {VENV}",
                f". {VENV}/bin/activate",
                "poetry install --only main --no-root --no-interaction",
            ],
            cache=["/root/.cache/pypoetry"],
        )
    if repo.exists("Pipfile.lock"):
        chosen("Pipfile.lock", f"Pipenv {PIPENV_VERSION}")
        return Installer(
            files=["Pipfile", "Pipfile.lock"],
            commands=[
                f"pip install --no-cache-dir pipenv=={PIPENV_VERSION}",
                "pipenv requirements > /tmp/requirements.txt",
                f"python -m venv {VENV}",
                f"{VENV}/bin/pip install -r /tmp/requirements.txt",
            ],
            cache=["/root/.cache/pip"],
        )
    if repo.exists("requirements.txt"):
        chosen("requirements.txt", "pip")
        text = repo.read("requirements.txt") or ""
        nested = re.findall(r"^\s*(?:-r|-c|--requirement|--constraint)\s+(\S+)", text, re.M)
        local = bool(re.search(r"^\s*(-e\s+)?\.(\[|/|\s|$)", text, re.M))
        return Installer(
            files=["requirements.txt"],
            commands=[f"python -m venv {VENV}", f"{VENV}/bin/pip install -r requirements.txt"],
            cache=["/root/.cache/pip"],
            needs_source=bool(nested) or local,
        )
    manifest = "pyproject.toml" if repo.exists("pyproject.toml") else "setup.py"
    chosen(manifest, "pip")
    ctx.assume("Without a lockfile, each build may install newer dependency versions.")
    return Installer(
        files=[manifest],
        commands=[f"python -m venv {VENV}", f"{VENV}/bin/pip install ."],
        cache=["/root/.cache/pip"],
        needs_source=True,
    )


def gunicorn_port(repo: RepoView) -> tuple[int, Evidence] | None:
    """Port written in the Gunicorn configuration, which wins over the PORT variable."""
    command = repo.procfile("web") or ""
    named = re.search(r"gunicorn\b.*?(?:-c|--config)[ =](?:file:)?([\w./-]+)", command)
    path = named.group(1).removeprefix("./") if named else "gunicorn.conf.py"
    bound = re.search(r"^bind\s*=\s*['\"][^'\"]*:(\d{2,5})['\"]", repo.read(path) or "", re.M)
    if not bound:
        return None
    return int(bound.group(1)), repo.evidence(path, "gunicorn_config", bound.group(0))


class PythonProvider:
    name = "python"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.language == "python" and any(repo.exists(m) for m in MANIFESTS)

    def plan(self, ctx: Context) -> BuildPlan:
        constraint, source = python_constraint(ctx.repo)
        limits = python_limits(ctx.repo)
        cycle = ctx.cycle("python", constraint, source, limit=next(iter(limits), None))
        compiled = self._compiled(ctx, limits, cycle)
        install = installer(ctx)
        packages = declared_packages(ctx.repo)
        port = None if ctx.is_worker else ctx.port(8000, gunicorn_port(ctx.repo))
        command, extra = self._start(ctx, packages, port)

        steps: list[Step] = [
            Copy(sources=["."], destination=".")
            if install.needs_source
            else Copy(sources=install.files, destination="./"),
            Run(commands=install.commands, cache=install.cache, env=install.env),
        ]
        if extra:
            wanted = " ".join(f"{p}=={SERVERS[p]}" for p in extra)
            ctx.assume(
                f"{', '.join(extra)} is added because the app declares no production server."
            )
            tool = (
                f"uv pip install --python {VENV} {wanted}"
                if ctx.repo.exists("uv.lock")
                else f"{VENV}/bin/pip install {wanted}"
            )
            steps.append(Run(commands=[tool], cache=install.cache))

        if "psycopg2-binary" in compiled:  # only its ready-made builds bring their own libpq
            packages.add("psycopg2")
        libraries = sorted({lib for p in packages for lib in SYSTEM_LIBRARIES.get(p, ())})
        runtime_steps: list[Step] = []
        if libraries:
            ctx.fact(
                "System libraries",
                ", ".join(libraries),
                "inferred",
                note="Needed at run time by installed packages",
            )
            runtime_steps.append(Run(commands=apt_install(*libraries)))
        runtime_steps += [
            writable_workdir(),
            Copy(sources=[VENV], destination=VENV, from_stage="build"),
            Copy(sources=["."], destination=".", owned=True),
        ]
        collect = self._collect_static(ctx, packages)
        if collect:
            runtime_steps.append(collect)
        env = {
            "PATH": f"{VENV}/bin:$PATH",
            "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            **RUNTIME_HOME,
        }
        if port:
            env["PORT"] = str(port)
            if any("uvicorn" in part for part in command):  # its defaults only listen locally
                env |= {"UVICORN_HOST": ANY_ADDRESS, "UVICORN_PORT": str(port)}
        return BuildPlan(
            provider=self.name,
            stages=[
                BuildStage(name="build", image=ctx.image("python", cycle, "build"), steps=steps),
                BuildStage(
                    name="runtime",
                    image=ctx.image("python", cycle, "runtime"),
                    env=env,
                    steps=runtime_steps,
                    user=RUNTIME_USER,
                ),
            ],
            command=command,
            port=port,
            ignore=IGNORE,
            release_command=self._release(ctx),
        )

    @staticmethod
    def _compiled(ctx: Context, limits: list[DependencyLimit], cycle: str) -> set[str]:
        """Packages pip has to compile; refuses the ones that cannot succeed."""
        compiled = compiled_from_source(limits, cycle)
        for limit in compiled:
            if limit.package in NOT_COMPILABLE:
                raise Unsupported(
                    f"{limit} works only up to Python {limit.newest}, and this image needs "
                    f"{cycle}: older Python releases no longer get security fixes. Update "
                    f"{limit.package} first."
                )
            ctx.assume(
                f"{limit} supports Python up to {limit.newest}, but the image uses {cycle}. "
                "If the build or the start fails, update that package."
            )
        return {limit.package for limit in compiled}

    # ───────────── start command ─────────────
    def _start(
        self, ctx: Context, packages: set[str], port: int | None
    ) -> tuple[list[str], list[str]]:
        """Start command, and production servers to install because none is declared."""
        repo = ctx.repo
        answered, declared = ctx.answer("start"), repo.procfile(ctx.process)
        if answered:
            text = ctx.fact("Start command", answered, "answered")
        elif declared:
            text = ctx.fact(
                "Start command",
                declared,
                "detected",
                evidence=repo.evidence("Procfile", "procfile", declared),
            )
        else:
            text, source = self._infer_start(ctx, packages)
            ctx.fact("Start command", text, "inferred", evidence=source)
        missing = [s for s in SERVERS if re.search(rf"\b{s}\b", text) and s not in packages]
        return shell_command(text), missing

    def _infer_start(self, ctx: Context, packages: set[str]) -> tuple[str, Evidence | None]:
        repo, framework = ctx.repo, ctx.service.framework
        bind = "0.0.0.0:$PORT"
        if ctx.is_worker:
            module, source = self._find(repo, r"^(\w+)\s*=\s*Celery\(")
            if module:
                return f"celery -A {module.split(':')[0]} worker --loglevel=info", source
            raise self._ask_start(ctx)
        if framework == "Django":
            settings = re.search(
                r"DJANGO_SETTINGS_MODULE['\"],\s*['\"]([\w.]+)['\"]", repo.read("manage.py") or ""
            )
            if settings:
                project = settings.group(1).split(".")[0]
                if repo.exists(f"{project}/wsgi.py"):
                    return (
                        f"gunicorn {project}.wsgi --bind {bind}",
                        repo.evidence("manage.py", "django_settings", settings.group(1)),
                    )
            raise self._ask_start(ctx)
        if framework == "Streamlit":
            script = next(
                (p for p, text in repo.sources(".py") if "import streamlit" in text), None
            )
            if script:
                return (
                    f"streamlit run {script} --server.port $PORT --server.address 0.0.0.0",
                    repo.evidence(script, "python_entry", "import streamlit"),
                )
            raise self._ask_start(ctx)
        module, source = self._find(
            repo, r"^(\w+)\s*(?::\s*\w+\s*)?=\s*(?:fastapi\.)?(?:FastAPI|Starlette|Litestar)\("
        )
        if module:
            return f"uvicorn {module} --host 0.0.0.0 --port $PORT", source
        module, source = self._find(repo, r"^(\w+)\s*(?::\s*\w+\s*)?=\s*(?:flask\.)?Flask\(")
        if module:
            return f"gunicorn {module} --bind {bind}", source
        module, source = self._find(repo, r"^def (create_app|make_app)\(")
        if module and framework == "Flask":
            return f"gunicorn '{module}()' --bind {bind}", source
        raise self._ask_start(ctx)

    @staticmethod
    def _ask_start(ctx: Context) -> NeedsAnswer:
        return ctx.ask(
            "start", f"Which command starts '{ctx.service.name}' in production? Use $PORT."
        )

    @staticmethod
    def _find(repo: RepoView, pattern: str) -> tuple[str | None, Evidence | None]:
        """``module:variable`` of the first match, shallowest file first, tests excluded."""
        for path, text in repo.sources(".py"):
            if re.search(r"(^|/)(tests?|migrations|docs?|examples?)/|(^|/)test_", path):
                continue
            match = re.search(pattern, text, re.M)
            if match:
                module = path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
                source = repo.evidence(path, "python_entry", match.group(0))
                return f"{module}:{match.group(1)}", source
        return None, None

    # ───────────── Django extras ─────────────
    @staticmethod
    def _collect_static(ctx: Context, packages: set[str]) -> Run | None:
        if ctx.service.framework != "Django" or "whitenoise" not in packages:
            return None
        settings = [
            (p, t) for p, t in ctx.repo.sources(".py") if "settings" in p and "STATIC_ROOT" in t
        ]
        if not settings:
            return None
        if not re.search(r"^STATIC_ROOT", settings[0][1], re.M):
            ctx.assume(
                "STATIC_ROOT is set only in some environments, so collectstatic does not run in "
                "the build. Set it always if CSS or images are missing."
            )
            return None
        ctx.fact(
            "Static files",
            "collectstatic runs during the build",
            "detected",
            evidence=ctx.repo.evidence(settings[0][0], "django_settings", "STATIC_ROOT"),
        )
        required = set(re.findall(r"environ\[['\"]([A-Z][A-Z0-9_]*)['\"]\]", settings[0][1]))
        placeholders = dict.fromkeys(sorted(required), "build-only-placeholder")
        return Run(
            as_user=True,  # some apps collect again when they start
            commands=["python manage.py collectstatic --noinput"],
            env={**placeholders, **ctx.build_placeholders()},
        )

    @staticmethod
    def _release(ctx: Context) -> str | None:
        declared = ctx.repo.procfile("release")
        if declared:
            return declared
        if ctx.service.framework == "Django" and ctx.repo.exists("manage.py"):
            return "python manage.py migrate --noinput"
        if ctx.repo.exists("alembic.ini"):
            return "alembic upgrade head"
        return None
