"""Rust services: one program on a small Debian image."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from cloudpilot_ai.deployment.dockerfile.context import (
    RUNTIME_USER,
    Context,
    apt_install,
    writable_workdir,
)
from cloudpilot_ai.deployment.dockerfile.model import BuildPlan, BuildStage, Copy, Run, Step
from cloudpilot_ai.deployment.dockerfile.providers.golang import ASSET_DIRS
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput
from cloudpilot_ai.deployment.dockerfile.workspace import Workspace, safe_folder

# crates that call a library of the system: packages to build with, packages to run with
SYSTEM_LIBRARIES = {
    "openssl-sys": ((), ("libssl3t64",)),
    "pq-sys": (("libpq-dev",), ("libpq5",)),
    "mysqlclient-sys": (("libmariadb-dev",), ("libmariadb3",)),
    "libsqlite3-sys": (("libsqlite3-dev",), ("libsqlite3-0",)),
    "rdkafka-sys": (("cmake", "libsasl2-dev"), ("libsasl2-2", "zlib1g")),
    "aws-lc-sys": (("cmake",), ()),
    "prost-build": (("protobuf-compiler",), ()),
}
LINKERS = ("clang", "lld", "mold")  # .cargo/config.toml may ask for one of them
# a manifest that was changed without its lockfile: only what belongs to this repository is brought
# up to date there, every other version stays
BRING_UP_TO_DATE = (
    "(cargo metadata --locked --format-version 1 > /dev/null 2>&1 || cargo update --workspace)"
)
NAME = re.compile(r"[A-Za-z0-9_-]+")


def _table(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    for key in keys:
        found = data.get(key)
        data = found if isinstance(found, dict) else {}
    return data


class RustProvider:
    name = "rust"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.language == "rust" and repo.exists("Cargo.toml")

    def plan(self, ctx: Context) -> BuildPlan:
        repo = ctx.repo
        self._join_workspace(ctx)
        manifest = repo.toml("Cargo.toml")
        package = str(_table(manifest, "package").get("name") or "")
        program = self._program(ctx, manifest, package)
        cycle = ctx.cycle("rust", None)
        if any(repo.exists(name) for name in ("rust-toolchain", "rust-toolchain.toml")):
            ctx.assume("The toolchain that the repository names is fetched while it is built.")
        port = None if ctx.is_worker else ctx.port(8080)
        lock = ctx.sent.read("Cargo.lock") or ""
        crates = set(re.findall(r'^name = "([^"]+)"', lock, re.M))
        crates |= set(_table(manifest, "dependencies"))
        libraries = [SYSTEM_LIBRARIES[c] for c in sorted(crates & SYSTEM_LIBRARIES.keys())]
        to_build = {p for build, _ in libraries for p in build}
        settings = ctx.sent.read(".cargo/config.toml") or ""
        to_build |= {name for name in LINKERS if re.search(rf"\b{name}\b", settings)}
        to_run = {p for _, run in libraries for p in run}
        locked = " --locked" if ctx.sent.exists("Cargo.lock") else ""
        if not locked:
            ctx.assume("Without a lockfile, each build may install newer dependency versions.")
        of = f" --package {package}" if ctx.workspace else ""
        steps: list[Step] = [Run(commands=apt_install(*to_build))] if to_build else []
        steps += [
            Copy(sources=["."], destination="."),
            Run(
                commands=[
                    *([BRING_UP_TO_DATE] if locked else []),
                    f"cargo build --release{locked}{of} --bin {program}",
                    "mkdir -p /out",
                    f"cp target/release/{program} /out/server",
                ],
                cache=["/usr/local/cargo/registry", "/app/target"],
                env={"SQLX_OFFLINE": "true"} if ctx.sent.has_dir(".sqlx") else {},
            ),
        ]
        assets = [d for d in self._mentioned_dirs(repo) if self._has_data(repo, d)]
        if assets:
            ctx.fact(
                "Files next to the program",
                ", ".join(assets),
                "inferred",
                note="Folders servers commonly read at run time",
            )
        inside = f"{ctx.workspace.member}/" if ctx.workspace else ""
        runtime: list[Step] = [
            Run(commands=apt_install("ca-certificates", *to_run)),
            writable_workdir(),
            Copy(sources=["/out/server"], destination="/usr/local/bin/server", from_stage="build"),
            *(Copy(sources=[f"{inside}{d}"], destination=f"./{d}", owned=True) for d in assets),
        ]
        env = {}
        if port:
            env["PORT"] = str(port)
        if port and ctx.service.framework == "Rocket":
            env |= {"ROCKET_ADDRESS": "0.0.0.0", "ROCKET_PORT": str(port)}  # noqa: S104
        return BuildPlan(
            provider=self.name,
            stages=[
                BuildStage(name="build", image=ctx.image("rust", cycle, "build"), steps=steps),
                BuildStage(
                    name="runtime",
                    image=ctx.catalog.shared("debian-slim"),
                    env=env,
                    steps=runtime,
                    user=RUNTIME_USER,
                ),
            ],
            command=["server"],
            port=port,
            ignore=["target", "**/target"],
        )

    @staticmethod
    def _mentioned_dirs(repo: RepoView) -> list[str]:
        """Usual asset folders, plus folders whose name stands in a string of the code."""
        names = set(ASSET_DIRS)
        for path, text in repo.sources(".rs"):
            if path.startswith("src/"):
                names |= set(re.findall(r'"(?:\./)?([\w-]+)(?:/[^"\n]*)?"', text))
        return sorted(n for n in names - {"src", "tests", "target"} if repo.has_dir(n))

    @staticmethod
    def _has_data(repo: RepoView, directory: str) -> bool:
        return any(p.startswith(f"{directory}/") and not p.endswith(".rs") for p in repo.listing())

    @staticmethod
    def _join_workspace(ctx: Context) -> None:
        """A member of a workspace is locked and built further up."""
        repo = ctx.repo
        folder = None if repo.exists("Cargo.lock") else repo.parent_with("Cargo.lock")
        if folder is None:
            return
        top = replace(repo, root=folder)
        if "workspace" not in top.toml("Cargo.toml"):
            return
        member = repo.root if folder == "." else repo.root.removeprefix(f"{folder}/")
        if safe_folder(member):
            ctx.workspace = Workspace(top=top, member=member, first=())

    @staticmethod
    def _program(ctx: Context, manifest: dict[str, Any], package: str) -> str:
        repo = ctx.repo
        declared = manifest.get("bin")
        names = [
            str(b["name"])
            for b in (declared if isinstance(declared, list) else [])
            if isinstance(b, dict) and b.get("name")
        ]
        if (
            repo.exists("src/main.rs")
            and package
            and not any(
                isinstance(b, dict) and b.get("path") == "src/main.rs" for b in declared or []
            )
        ):
            names.append(package)
        names += [
            path.removeprefix("src/bin/").removesuffix("/main.rs").removesuffix(".rs")
            for path in repo.listing()
            if re.fullmatch(r"src/bin/[^/]+(\.rs|/main\.rs)", path)
        ]
        found = sorted({n for n in names if NAME.fullmatch(n)})
        answered = ctx.answer("main")
        if answered in found:
            return ctx.fact("Program", answered or "", "answered")
        chosen = str(_table(manifest, "package").get("default-run") or "")
        for name in (chosen, package, ctx.service.name, "server", "api", "web"):
            if name in found:
                return ctx.fact(
                    "Program",
                    name,
                    "detected",
                    evidence=repo.evidence("Cargo.toml", "cargo_toml", name),
                )
        if len(found) == 1:
            return ctx.fact("Program", found[0], "detected")
        raise ctx.ask("main", f"Which program of '{ctx.service.name}' should run?", found[:20])
