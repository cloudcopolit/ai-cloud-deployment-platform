"""Who makes the tables of the database? A Dockerfile that CloudPilot wrote comes with the command
(``GeneratedDockerfile.release_command``). A Dockerfile of the repository only starts the
application, and often nothing but the author's own pipeline prepares the database: the application
would start, pass its health check and fail at the first question it asks."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass

from cloudpilot_ai.analysis.dockerfiles import repo_view
from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate
from cloudpilot_ai.analysis.files import Kind
from cloudpilot_ai.automation import MANAGED_DATABASES
from cloudpilot_ai.contracts import Severity
from cloudpilot_ai.deployment.dockerfile import RepoView

MIGRATES = re.compile(
    r"\balembic\b|\bmigrat|\bdb:(?:prepare|migrate|setup)\b|\bprestart\b|\bflyway\b|\bliquibase\b",
    re.I,
)
# scripts that by their name stand in front of the application
SCRIPTS = ("scripts/prestart.sh", "prestart.sh", "scripts/migrate.sh", "bin/migrate.sh")
STARTS = re.compile(r"(?mi)^\s*(?:CMD|ENTRYPOINT)\s+(.+(?:\\\n.*)*)")
PLAIN = re.compile(r"[\w./:@=+-]+(?: [\w./:@=+-]+)*")  # words, and nothing a shell reads as more


@dataclass(frozen=True)
class Migration:
    command: str
    evidence: str  # the file that says so


def plan_migrations(
    facts: Facts, services: list[ServiceCandidate], answers: dict[str, str]
) -> dict[str, str]:
    """The command before each release, by service, for services with a Dockerfile of their own."""
    found: dict[str, str] = {}
    if not MANAGED_DATABASES.keys() & set(facts.data_stores):
        return found
    for svc in services:
        if svc.dockerfile is None:
            continue
        view = repo_view(facts, svc.root)
        ways = _ways(facts, svc, view)
        if not ways or _starts_with_it(facts, svc, view):
            continue
        command = _settle(facts, svc.name, f"The Dockerfile of '{svc.name}'", ways, answers)
        if command:
            found[svc.name] = command
    return found


def plan_for_images(facts: Facts, names: list[str], answers: dict[str, str]) -> dict[str, str]:
    """The same for containers of an image from elsewhere: there is no code to look at, only what
    the authors tell people to type."""
    found = {}
    for name in names:
        ways = [w for w in _by_compose(facts, name) if PLAIN.fullmatch(w.command)]
        if ways and (command := _settle(facts, name, f"The image of '{name}'", ways, answers)):
            found[name] = command
    return found


def _settle(
    facts: Facts, name: str, what: str, ways: list[Migration], answers: dict[str, str]
) -> str | None:
    key = f"migrations:{name}"
    choices = {way.command: f"Run: {way.command}" for way in ways}
    choice = answers.get(key, "").strip()
    command = choice if choice in choices or choice == "none" else ways[0].command
    said = (
        "You answered that nothing has to run before a release."
        if command == "none"
        else f"CloudPilot runs `{command}` before each release."
    )
    facts.finding(
        "MIGRATIONS_BEFORE_RELEASE",
        Severity.INFO,
        f"{what} does not prepare the database, and {ways[0].evidence} says how. {said}",
        evidence=[facts.evidence(ways[0].evidence, "migrations")],
    )
    facts.ask(
        key,
        f"What should run before each release of '{name}', to prepare the database?",
        required=False,
        options={**choices, "none": "Nothing: the application does it by itself"},
    )
    return None if command == "none" else command


def _ways(facts: Facts, svc: ServiceCandidate, view: RepoView) -> list[Migration]:
    """The author's own words first, then what the tool in the repository always needs."""
    prefix = "" if svc.root in {"", "."} else f"{svc.root}/"
    ways = [Migration(c, f"{prefix}Procfile") for c in [view.procfile("release")] if c]
    ways += _by_compose(facts, svc.compose_name)
    ways += [
        Migration(f"bash {name}", f"{prefix}{name}")
        for name in SCRIPTS
        if MIGRATES.search(view.read(name) or "")
    ]
    if svc.framework == "Django" and view.exists("manage.py"):
        ways.append(Migration("python manage.py migrate --noinput", f"{prefix}manage.py"))
    if view.exists("alembic.ini"):
        ways.append(Migration("alembic upgrade head", f"{prefix}alembic.ini"))
    if view.exists("prisma/schema.prisma") and view.has_dir("prisma/migrations"):
        ways.append(Migration("npx prisma migrate deploy", f"{prefix}prisma/schema.prisma"))
    if view.has_dir("db/migrate") and view.exists("config/application.rb"):
        ways.append(Migration("bundle exec rails db:migrate", f"{prefix}config/application.rb"))
    safe = {w.command: w for w in reversed(ways) if PLAIN.fullmatch(w.command)}
    return list(reversed(safe.values()))[:5]


def _by_compose(facts: Facts, name: str | None) -> list[Migration]:
    """docker compose run --rm backend bash scripts/prestart.sh, in the authors' own pipeline or in
    their README. It is shown and can be changed before it runs, in a container of the customer."""
    if not name:
        return []
    runs = re.compile(
        rf"(?m)\bcompose\b.*\b(?:run|exec)\s+(?:-\S+\s+)*{re.escape(name)}\s+(\S.*?)\s*$"
    )
    return [
        Migration(command, path)
        for kind in (Kind.CI, Kind.INSTRUCTIONS)
        for path in facts.snapshot.of_kind(kind)
        for command in runs.findall(facts.snapshot.files[path])
        if MIGRATES.search(command)
    ]


def _starts_with_it(facts: Facts, svc: ServiceCandidate, view: RepoView) -> bool:
    """The image prepares the database itself when it starts."""
    text = facts.snapshot.files.get(svc.dockerfile or "", "")
    starts = " ".join(STARTS.findall(text)) + " " + (svc.entry_command or "")
    if MIGRATES.search(starts):
        return True
    called = {posixpath.basename(word) for word in re.findall(r"[\w./-]+", starts)}
    scripts = {p for p in view.listing() if posixpath.basename(p) in called}
    if any(MIGRATES.search(view.read(path) or "") for path in scripts):
        return True
    npm = view.json("package.json").get("scripts")
    return isinstance(npm, dict) and any(
        MIGRATES.search(str(npm.get(name, ""))) for name in ("start", "prestart") if "npm" in called
    )
