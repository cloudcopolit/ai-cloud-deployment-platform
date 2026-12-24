"""Shared state while a provider plans one service: inputs, recorded facts and assumptions."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from cloudpilot_ai.contracts import (
    AnswerOption,
    BuildFact,
    Evidence,
    FactStatus,
    MissingInfo,
    ServiceType,
)
from cloudpilot_ai.deployment.dockerfile.catalog import Catalog, Runtime
from cloudpilot_ai.deployment.dockerfile.model import (
    BuildArg,
    NeedsAnswer,
    Run,
    Unsupported,
)
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput
from cloudpilot_ai.deployment.dockerfile.versions import UnreadableRange
from cloudpilot_ai.deployment.dockerfile.wheels import DependencyLimit
from cloudpilot_ai.deployment.dockerfile.workspace import Workspace

# Names that must never be stored in an image, whatever their value.
SECRET_NAME = re.compile(r"SECRET|PASSWORD|PASSWD|PRIVATE_KEY|ACCESS_TOKEN|CREDENTIAL|AUTH_TOKEN")

RUNTIME_LABEL: dict[Runtime, str] = {
    "node": "Node.js",
    "python": "Python",
    "go": "Go",
    "java": "Java",
    "ruby": "Ruby",
    "php": "PHP",
    "dotnet": ".NET",
    "rust": "Rust",
}
RUNTIME_USER = "10001:10001"
# The runtime user has no home folder; tools that need one get the only place that is always there.
RUNTIME_HOME = {"HOME": "/tmp"}  # noqa: S108

# Values that only make framework build steps start. They are not credentials and are set for one
# RUN command, never stored in the image configuration.
_PLACEHOLDERS = (
    (
        re.compile(r"(POSTGRES|PG|DATABASE|DB).*(URL|URI|DSN)|^(DATABASE|POSTGRES)_?UR[LI]$"),
        "postgresql://build:build@localhost:5432/build",
    ),
    (re.compile(r"MONGO.*(URL|URI)"), "mongodb://localhost:27017/build"),
    (re.compile(r"REDIS.*(URL|URI)"), "redis://localhost:6379/0"),
    (re.compile(r"MYSQL.*(URL|URI)"), "mysql://build:build@localhost:3306/build"),
)
_PUBLIC_PREFIXES = ("NEXT_PUBLIC_", "VITE_", "REACT_APP_", "PUBLIC_", "NUXT_PUBLIC_", "GATSBY_")


@dataclass
class Context:
    repo: RepoView
    service: ServiceInput
    catalog: Catalog
    answers: Mapping[str, str]
    facts: list[BuildFact] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    workspace: Workspace | None = None  # the monorepo it is built from, when it is a member of one

    @property
    def sent(self) -> RepoView:
        """The folder that the build gets."""
        return self.workspace.top if self.workspace else self.repo

    @property
    def app(self) -> str:
        """Where the service lies in the image."""
        return f"/app/{self.workspace.member}" if self.workspace else "/app"

    def inside(self, commands: list[str]) -> list[str]:
        """Commands that run in the folder of the service."""
        return [f"cd {self.app}", *commands] if self.workspace else commands

    # ───────────── recording ─────────────
    def fact(
        self,
        name: str,
        value: str,
        status: FactStatus,
        *,
        evidence: Evidence | None = None,
        note: str | None = None,
    ) -> str:
        self.facts.append(
            BuildFact(
                name=name,
                value=value[:500],
                status=status,
                note=note,
                evidence=[evidence] if evidence else [],
            )
        )
        return value

    def assume(self, statement: str) -> None:
        if statement not in self.assumptions:
            self.assumptions.append(statement[:500])

    # ───────────── decisions shared by providers ─────────────
    def answer(self, topic: str) -> str | None:
        return self.answers.get(f"{topic}:{self.service.name}", "").strip() or None

    def ask(self, topic: str, question: str, options: list[str] | None = None) -> NeedsAnswer:
        return NeedsAnswer(
            MissingInfo(
                key=f"{topic}:{self.service.name}"[:255],
                question=question[:500],
                options=[AnswerOption(value=o, label=o) for o in options or []],
            )
        )

    def cycle(
        self,
        runtime: Runtime,
        constraint: str | None,
        source: Evidence | None = None,
        limit: DependencyLimit | None = None,
    ) -> str:
        """Supported release cycle for the service, or a question when none fits."""
        label = RUNTIME_LABEL[runtime]
        answered = self.answer("runtime")
        if answered and answered in self.catalog.cycles(runtime):
            return self.fact(f"{label} version", answered, "answered")
        newest = limit.newest if limit else None
        try:
            choice = self.catalog.choose(runtime, constraint, newest)
        except UnreadableRange:
            self.assume(f"The {label} version '{constraint}' is not a range; the default is used.")
            choice = self.catalog.choose(runtime, None, newest)
        if choice is None:
            suggested = self.catalog.nearest(runtime, constraint or "")
            raise self.ask(
                "runtime",
                f"'{self.service.name}' asks for {label} {constraint}, which has no supported "
                f"release. Which version should it run on (suggested: {suggested})?",
                self.catalog.cycles(runtime),
            )
        if limit and choice.reason == "limited":
            return self.fact(
                f"{label} version",
                choice.cycle,
                "inferred",
                note=f"{limit} supports {label} up to {limit.newest}.",
            )
        if choice.reason == "default":
            return self.fact(
                f"{label} version",
                choice.cycle,
                "default",
                note="The repository does not pin a version.",
            )
        return self.fact(
            f"{label} version",
            choice.cycle,
            "detected",
            evidence=source,
            note=f"The repository asks for {constraint}.",
        )

    def image(self, runtime: Runtime, cycle: str, role: str) -> str:
        image = self.catalog.image(runtime, cycle, role)
        if image is None:
            raise Unsupported(f"No {role} image for {RUNTIME_LABEL[runtime]} {cycle}.")
        return image

    def port(self, fallback: int, configured: tuple[int, Evidence] | None = None) -> int:
        """Port of the service. ``configured`` is one the start command sets by itself."""
        if configured:
            self.fact("Port", str(configured[0]), "detected", evidence=configured[1])
            return configured[0]
        detected = self.service.port
        # Ports below 1024 need extra rights; an app that reads PORT can listen on a normal one.
        if detected and (detected >= 1024 or "PORT" not in self.repo.env_names):
            self.fact("Port", str(detected), "detected")
            return detected
        self.fact("Port", str(fallback), "default", note="Passed to the app as PORT.")
        return fallback

    @property
    def is_worker(self) -> bool:
        return self.service.service_type is ServiceType.WORKER

    @property
    def process(self) -> str:
        return "worker" if self.is_worker else "web"

    def build_placeholders(self) -> dict[str, str]:
        """Connection strings that frameworks read while building; never real values."""
        found: dict[str, str] = {}
        for name in sorted(self.repo.env_names):
            value = next((v for pattern, v in _PLACEHOLDERS if pattern.search(name)), None)
            if value:
                found[name] = value
        return found

    def public_args(self) -> list[BuildArg]:
        """Variables bundlers copy into browser code: public by design, given at build time."""
        names = sorted(
            n
            for n in self.repo.env_names
            if n.startswith(_PUBLIC_PREFIXES) and n != "PUBLIC_URL"  # set by the bundler itself
        )
        for name in filter(SECRET_NAME.search, names):
            self.assume(
                f"{name} looks like a secret, but its prefix publishes it to every visitor. It is "
                "not passed to the build; rename it and read it on the server."
            )
        return [BuildArg(name=name) for name in names if not SECRET_NAME.search(name)]


def writable_workdir() -> Run:
    """Apps write uploads, caches and pid files next to their code; WORKDIR belongs to root."""
    return Run(commands=[f"chown {RUNTIME_USER} /app"])


def apt_install(*packages: str) -> list[str]:
    """Commands that install Debian packages without leaving the package index in the layer."""
    return [
        "apt-get update",
        f"apt-get install -y --no-install-recommends {' '.join(sorted(set(packages)))}",
        "rm -rf /var/lib/apt/lists/*",
    ]
