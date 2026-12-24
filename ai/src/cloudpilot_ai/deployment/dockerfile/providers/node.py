"""Node.js servers and server-rendered frameworks (Express, NestJS, Next.js, Remix, …)."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Any

from cloudpilot_ai.contracts import Evidence
from cloudpilot_ai.deployment.dockerfile.context import (
    RUNTIME_HOME,
    RUNTIME_USER,
    Context,
    writable_workdir,
)
from cloudpilot_ai.deployment.dockerfile.model import (
    BuildPlan,
    BuildStage,
    Copy,
    Run,
    Step,
    Unsupported,
)
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput
from cloudpilot_ai.deployment.dockerfile.workspace import safe_folder, workspace_of

NODE_LANGUAGES = {"javascript", "typescript"}
IGNORE = ["**/node_modules", "**/.next", "**/.nuxt", "**/dist", "**/.turbo", "**/coverage"]

# Versions installed when the repository does not name one in "packageManager".
PNPM_BY_LOCKFILE = {"5": "7.33.7", "6": "8.15.9", "9": "10.34.10"}
YARN_CLASSIC, YARN_BERRY, BUN = "1.22.22", "4.19.0", "1.5.0"
LOCKFILES = (
    "package-lock.json",
    "npm-shrinkwrap.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lock",
    "bun.lockb",
)
# How a framework serves what it built, for repositories that only have "dev" and "build".
SERVES_WITH = {"Next.js": "next start"}
# Packages whose install scripts generate code from files in the repository.
GENERATOR_INPUTS = ("prisma", "patches", "schema.prisma", "prisma.config.ts")


@dataclass(frozen=True)
class Manager:
    name: str
    setup: list[str]
    files: list[str]
    install: str
    prune: str | None
    cache: str
    run: str
    env: dict[str, str] = field(default_factory=dict)


def _pinned(ctx: Context, name: str) -> str | None:
    match = re.match(
        rf"{name}@(\d+\.\d+\.\d+)", str(ctx.sent.json("package.json").get("packageManager") or "")
    )
    return match.group(1) if match else None


def _mapping(manifest: dict[str, Any], section: str) -> dict[str, Any]:
    value = manifest.get(section)
    return value if isinstance(value, dict) else {}


def join_workspace(ctx: Context) -> None:
    """A service without a lockfile of its own may be a member of a monorepo."""
    if not any(map(ctx.repo.exists, LOCKFILES)) and ctx.repo.parent_with(*LOCKFILES) is not None:
        ctx.workspace = workspace_of(ctx.repo, LOCKFILES)
        if ctx.workspace is None:
            raise Unsupported(
                "The dependencies of this service are locked in a folder above it that does not "
                "name it as one of its workspaces. Name it there, or add a Dockerfile."
            )
        folders = [ctx.workspace.member, *ctx.workspace.first]
        if odd := next((f for f in folders if not safe_folder(f)), None):
            raise Unsupported(f"The folder {odd[:100]!r} has a name that is not safe in a build.")
        ctx.fact(
            "Monorepo",
            "built from the folder of the lockfile"
            + (f", after {', '.join(ctx.workspace.first)}" if ctx.workspace.first else ""),
            "detected",
            evidence=ctx.sent.evidence("package.json", "workspaces", '"workspaces"'),
        )


def package_manager(ctx: Context) -> Manager:
    repo = ctx.sent
    manifests = ["package.json"] + [f for f in (".npmrc",) if repo.exists(f)]

    def found(lockfile: str, name: str) -> list[str]:
        ctx.fact("Package manager", name, "detected", evidence=repo.evidence(lockfile, "lockfile"))
        return [*manifests, lockfile]

    if repo.exists("pnpm-lock.yaml"):
        lock = re.search(r"lockfileVersion:\s*'?(\d+)", repo.read("pnpm-lock.yaml") or "")
        version = _pinned(ctx, "pnpm") or PNPM_BY_LOCKFILE.get(
            lock.group(1) if lock else "9", PNPM_BY_LOCKFILE["9"]
        )
        files = found("pnpm-lock.yaml", f"pnpm {version}")
        files += [f for f in ("pnpm-workspace.yaml",) if repo.exists(f)]
        return Manager(
            name="pnpm",
            setup=[f"npm install -g pnpm@{version}"],
            files=files,
            install="pnpm install --frozen-lockfile",
            prune="CI=true pnpm prune --prod --ignore-scripts",  # CI: never ask, there is no TTY
            cache="/root/.local/share/pnpm/store",
            run="pnpm run",
        )
    if repo.exists("yarn.lock"):
        berry = repo.exists(".yarnrc.yml")
        if berry:
            version = _pinned(ctx, "yarn") or YARN_BERRY
            files = [*found("yarn.lock", f"Yarn {version}"), ".yarnrc.yml"]
            if repo.has_dir(".yarn"):
                files.append(".yarn")
            return Manager(
                name="yarn",
                setup=[f"npm install -g --force @yarnpkg/cli-dist@{version}"],
                files=files,
                install="yarn install --immutable",
                prune=None,
                cache="/root/.yarn/berry/cache",
                run="yarn run",
                env={"YARN_NODE_LINKER": "node-modules"},  # plain "node" cannot read Plug'n'Play
            )
        return Manager(
            name="yarn",
            setup=[f"npm install -g --force yarn@{YARN_CLASSIC}"],
            files=found("yarn.lock", f"Yarn {YARN_CLASSIC}"),
            install="yarn install --frozen-lockfile",
            prune="yarn install --production --ignore-scripts --prefer-offline --frozen-lockfile",
            cache="/usr/local/share/.cache/yarn",
            run="yarn run",
        )
    bun = next((name for name in ("bun.lock", "bun.lockb") if repo.exists(name)), None)
    if bun:
        version = _pinned(ctx, "bun") or BUN
        return Manager(
            name="bun",
            setup=[f"npm install -g bun@{version}"],
            files=found(bun, f"Bun {version}"),
            install="bun install --frozen-lockfile",
            prune="rm -rf node_modules && bun install --production --frozen-lockfile "
            "--ignore-scripts",
            cache="/root/.bun/install/cache",
            run="bun run",
        )
    lockfile = next(
        (f for f in ("package-lock.json", "npm-shrinkwrap.json") if repo.exists(f)), None
    )
    if lockfile:
        files, install = found(lockfile, "npm"), "npm ci"
    else:
        ctx.fact("Package manager", "npm", "default", note="No lockfile was found.")
        ctx.assume("Without a lockfile, each build may install newer dependency versions.")
        files, install = manifests, "npm install --no-audit --no-fund"
    return Manager(
        name="npm",
        setup=[],
        files=files,
        install=install,
        prune="npm prune --omit=dev --ignore-scripts",
        cache="/root/.npm",
        run="npm run",
    )


def node_constraint(repo: RepoView) -> tuple[str | None, Evidence | None]:
    for name in (".nvmrc", ".node-version"):
        value = (repo.read(name) or "").strip()
        if value:
            return value, repo.evidence(name, "version_file")
    pinned = repo.tool_version("nodejs", "node")
    if pinned:
        return pinned, repo.evidence(".tool-versions", "version_file", pinned)
    manifest = repo.json("package.json")
    for section in ("volta", "engines"):
        declared = _mapping(manifest, section).get("node")
        if isinstance(declared, str) and declared:
            return declared, repo.evidence("package.json", f"package_json_{section}", declared)
    return None, None


def scripts(repo: RepoView) -> dict[str, str]:
    declared = _mapping(repo.json("package.json"), "scripts")
    return {name: body for name, body in declared.items() if isinstance(body, str)}


def installs_from_source(repo: RepoView) -> bool:
    """The install step needs more than the manifests: workspaces, local packages, own scripts."""
    manifest = repo.json("package.json")
    packages = re.search(r"^packages:", repo.read("pnpm-workspace.yaml") or "", re.M)
    if manifest.get("workspaces") or packages:
        return True
    specs = [
        str(spec)
        for section in ("dependencies", "devDependencies")
        for spec in _mapping(manifest, section).values()
    ]
    if any(spec.startswith(("file:", "link:", "./", "../")) for spec in specs):
        return True
    hooks = [scripts(repo).get(name, "") for name in ("preinstall", "postinstall", "prepare")]
    return any(h and not re.match(r"(husky|prisma generate|npx prisma)\b", h) for h in hooks)


def install_and_copy(ctx: Context, manager: Manager) -> list[Step]:
    """Dependencies first, so editing the code does not reinstall them, then the source."""
    steps: list[Step] = []
    if manager.setup:
        steps.append(Run(commands=manager.setup))
    if ctx.workspace or installs_from_source(ctx.repo):
        steps.append(Copy(sources=["."], destination="."))
        steps.append(Run(commands=[manager.install], cache=[manager.cache]))
        for package in ctx.workspace.first if ctx.workspace else ():
            steps.append(Run(commands=[f"cd /app/{package}", f"{manager.run} build"]))
        return steps
    if manager.files[-1] == ".yarn":  # directories keep their name only when copied on their own
        steps.append(Copy(sources=manager.files[:-1], destination="./"))
        steps.append(Copy(sources=[".yarn"], destination="./.yarn"))
    else:
        steps.append(Copy(sources=manager.files, destination="./"))
    for path in GENERATOR_INPUTS:
        if ctx.repo.has_dir(path):
            steps.append(Copy(sources=[path], destination=f"./{path}"))
        elif ctx.repo.exists(path):
            steps.append(Copy(sources=[path], destination="./"))
    steps.append(Run(commands=[manager.install], cache=[manager.cache]))
    steps.append(Copy(sources=["."], destination="."))
    return steps


class NodeProvider:
    name = "node"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return (
            service.language in NODE_LANGUAGES
            and not service.static_site
            and repo.exists("package.json")
        )

    def plan(self, ctx: Context) -> BuildPlan:
        repo = ctx.repo
        join_workspace(ctx)
        constraint, source = node_constraint(repo)
        if constraint is None and ctx.workspace:
            constraint, source = node_constraint(ctx.sent)
        cycle = ctx.cycle("node", constraint, source)
        manager = package_manager(ctx)
        commands = scripts(repo)
        nextjs = ctx.service.framework == "Next.js"
        port = None if ctx.is_worker else ctx.port(3000)
        start, keep_dev = self._start(ctx, commands)

        build_steps = [*install_and_copy(ctx, manager), *ctx.public_args()]
        if "build" in commands:
            ctx.fact(
                "Build command",
                f"{manager.run} build",
                "detected",
                evidence=repo.evidence("package.json", "package_json_scripts", '"build"'),
            )
            placeholders = ctx.build_placeholders()
            if placeholders:
                ctx.assume(
                    "The build gets placeholder connection strings, so pages must not read the "
                    "database while building."
                )
            clean = ["rm -rf .next/cache"] if nextjs else []
            commands_ = ctx.inside([f"{manager.run} build", *clean])
            build_steps.append(Run(commands=commands_, env=placeholders))
        if ctx.workspace:
            ctx.assume(
                "The image keeps development dependencies: they are shared by the whole monorepo."
            )
        elif manager.prune and not keep_dev:
            build_steps.append(Run(commands=[manager.prune], cache=[manager.cache]))
        if keep_dev and not ctx.workspace:
            ctx.assume("The start command uses a development dependency, so none are removed.")

        own = f"{ctx.app}/node_modules/.bin:" if ctx.workspace else ""
        telemetry = {"NEXT_TELEMETRY_DISABLED": "1"} if nextjs else {}
        runtime_env = {"NODE_ENV": "production", **RUNTIME_HOME, **telemetry}
        if port:
            runtime_env |= {"PORT": str(port), "HOSTNAME": "0.0.0.0"}  # noqa: S104 - container
        return BuildPlan(
            provider=self.name,
            stages=[
                BuildStage(
                    name="build",
                    image=ctx.image("node", cycle, "build"),
                    env={**manager.env, **telemetry},
                    steps=build_steps,
                ),
                BuildStage(
                    name="runtime",
                    image=ctx.image("node", cycle, "runtime"),
                    env={**runtime_env, "PATH": f"{own}/app/node_modules/.bin:$PATH"},
                    workdir=ctx.app if ctx.workspace else None,
                    steps=[
                        writable_workdir(),
                        Copy(sources=["/app"], destination="/app", from_stage="build", owned=True),
                    ],
                    user=RUNTIME_USER,
                ),
            ],
            command=start,
            port=port,
            ignore=IGNORE,
            release_command=self._release(ctx),
        )

    def _start(self, ctx: Context, commands: dict[str, str]) -> tuple[list[str], bool]:
        """Start command and whether it needs development dependencies."""
        repo = ctx.repo
        answered = ctx.answer("start")
        from_procfile = repo.procfile(ctx.process)
        if answered:
            text = ctx.fact("Start command", answered, "answered")
        elif from_procfile:
            text = ctx.fact(
                "Start command",
                from_procfile,
                "detected",
                evidence=repo.evidence("Procfile", "procfile", from_procfile),
            )
        else:
            names = ("worker", "start:worker") if ctx.is_worker else ("start:prod", "start")
            script = next((n for n in names if n in commands), None)
            if script is None:
                main = str(repo.json("package.json").get("main") or "")
                entry = next(
                    (f for f in (main, "server.js", "index.js", "app.js") if f and repo.exists(f)),
                    None,
                )
                known = SERVES_WITH.get(ctx.service.framework or "")
                if known and not ctx.is_worker:
                    ctx.assume(f"No script starts it, so it starts with {known}.")
                    return known.split(), False
                if entry is None or ctx.is_worker:
                    raise ctx.ask(
                        "start", f"Which command starts '{ctx.service.name}' in production?"
                    )
                text = ctx.fact(
                    "Start command",
                    f"node {entry}",
                    "inferred",
                    evidence=repo.evidence(entry, "entry_file"),
                )
            else:
                body = commands[script]
                ctx.fact(
                    "Start command",
                    body,
                    "detected",
                    evidence=repo.evidence("package.json", "package_json_scripts", f'"{script}"'),
                )
                if re.search(r"&&|\|\||;|\b(npm|yarn|pnpm|npx)\b|^\w+=", body):
                    return ["npm", "run", "--silent", script], self._uses_dev(repo, body)
                text = body
        if re.match(r"\s*bunx?\b", text):
            raise Unsupported("Apps that run on the Bun runtime are not built automatically yet.")
        return shell_command(text), self._uses_dev(repo, text)

    @staticmethod
    def _uses_dev(repo: RepoView, command: str) -> bool:
        manifest = repo.json("package.json")
        dev = set(_mapping(manifest, "devDependencies")) - set(_mapping(manifest, "dependencies"))
        words = set(re.findall(r"[@\w./-]+", command))
        tools = {"nest": "@nestjs/cli", "ts-node": "ts-node", "tsx": "tsx", "nodemon": "nodemon"}
        return bool(words & dev) or any(w in words and pkg in dev for w, pkg in tools.items())

    @staticmethod
    def _release(ctx: Context) -> str | None:
        declared = ctx.repo.procfile("release")
        if declared:
            return declared
        runtime = _mapping(ctx.repo.json("package.json"), "dependencies")
        if ctx.repo.has_dir("prisma/migrations") and "prisma" in runtime:
            return "prisma migrate deploy"
        return None


def shell_command(text: str) -> list[str]:
    """Exec form when the command is plain words; otherwise one shell that execs the command, so
    the application still receives stop signals."""
    if re.search(r"[$|&;<>()`*?\\~\[\]{}#!]|^\s*\w+=", text):
        prefix = "" if re.search(r"[|&;]|^\s*\w+=", text) else "exec "
        return ["sh", "-c", f"{prefix}{text}"]
    return shlex.split(text)
