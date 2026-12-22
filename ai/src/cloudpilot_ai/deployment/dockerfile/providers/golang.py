"""Go services: one static binary on a distroless image."""

from __future__ import annotations

import re

from cloudpilot_ai.deployment.dockerfile.context import (
    RUNTIME_USER,
    Context,
    apt_install,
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

# Directories a server commonly opens at run time, relative to its working directory.
ASSET_DIRS = (
    "assets",
    "config",
    "configs",
    "i18n",
    "locales",
    "migrations",
    "public",
    "static",
    "templates",
    "tmpl",
    "views",
    "web",
    "www",
)


class GoProvider:
    name = "go"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.language == "go" and repo.exists("go.mod")

    def plan(self, ctx: Context) -> BuildPlan:
        repo = ctx.repo
        module = repo.read("go.mod") or ""
        declared = re.search(r"^go\s+(\d+\.\d+)", module, re.M)
        cycle = ctx.cycle(
            "go",
            f">={declared.group(1)}" if declared else None,
            repo.evidence("go.mod", "go_mod", declared.group(0)) if declared else None,
        )
        package = self._main_package(ctx)
        port = None if ctx.is_worker else ctx.port(8080)
        cgo = "github.com/mattn/go-sqlite3" in module or any(
            re.search(r'^import "C"$', text, re.M) for _, text in repo.sources(".go")
        )
        if cgo:
            ctx.assume("The app uses C code, so it runs on Debian instead of a distroless image.")

        manifests = ["go.mod"] + (["go.sum"] if repo.exists("go.sum") else [])
        modules, build = "/go/pkg/mod", "/root/.cache/go-build"
        steps: list[Step] = [
            Copy(sources=manifests, destination="./"),
            Run(commands=["go mod download"], cache=[modules]),
            Copy(sources=["."], destination="."),
            Run(
                commands=[
                    f"CGO_ENABLED={int(cgo)} go build -trimpath -ldflags='-s -w' "
                    f"-o /out/server {package}"
                ],
                cache=[modules, build],
            ),
        ]
        assets = [d for d in self._mentioned_dirs(repo) if self._has_data(repo, d)]
        if assets:
            ctx.fact(
                "Files next to the binary",
                ", ".join(assets),
                "inferred",
                note="Folders servers commonly read at run time",
            )
        runtime_steps: list[Step] = []
        if cgo:
            runtime_steps = [Run(commands=apt_install("ca-certificates")), writable_workdir()]
        runtime_steps.append(
            Copy(sources=["/out/server"], destination="/server", from_stage="build")
        )
        runtime_steps += [Copy(sources=[d], destination=f"./{d}") for d in assets]
        return BuildPlan(
            provider=self.name,
            stages=[
                BuildStage(name="build", image=ctx.image("go", cycle, "build"), steps=steps),
                BuildStage(
                    name="runtime",
                    image=ctx.catalog.shared("debian-slim" if cgo else "distroless-static"),
                    env={"PORT": str(port)} if port else {},
                    steps=runtime_steps,
                    user=RUNTIME_USER,
                ),
            ],
            command=["/server"],
            port=port,
            ignore=["bin", "tmp"],
        )

    @staticmethod
    def _mentioned_dirs(repo: RepoView) -> list[str]:
        """Usual asset folders, plus folders named in a string such as "resources/*.html"."""
        names = set(ASSET_DIRS)
        for path, text in repo.sources(".go"):
            if not path.endswith("_test.go"):
                names |= set(re.findall(r'"(?:\./)?([\w-]+)(?:/[^"\n]*)?"', text))
        return sorted(name for name in names if repo.has_dir(name))

    @staticmethod
    def _has_data(repo: RepoView, directory: str) -> bool:
        return any(p.startswith(f"{directory}/") and not p.endswith(".go") for p in repo.listing())

    @staticmethod
    def _main_package(ctx: Context) -> str:
        repo = ctx.repo
        answered = ctx.answer("main")
        if answered and re.fullmatch(r"\.?/?[\w./-]+", answered) and ".." not in answered:
            return ctx.fact("Main package", f"./{answered.lstrip('./')}", "answered")
        mains: dict[str, str] = {}
        for path, text in repo.sources(".go"):
            if path.endswith("_test.go") or not re.search(r"^package main\b", text, re.M):
                continue
            if re.search(r"^func main\(\)", text, re.M) and "//go:build ignore" not in text:
                directory = path.rsplit("/", 1)[0] if "/" in path else "."
                mains.setdefault(directory, path)
        if not mains:
            raise ctx.ask("main", f"Which folder of '{ctx.service.name}' holds its main package?")
        if "." in mains:
            chosen = "."
        elif len(mains) == 1:
            chosen = next(iter(mains))
        else:
            names = [ctx.service.name, "server", "api", "web", "app", "main"]
            by_name = {d.rsplit("/", 1)[-1]: d for d in sorted(mains, reverse=True)}
            match = next((by_name[n] for n in names if n in by_name), None)
            if match is None:
                raise ctx.ask(
                    "main",
                    f"'{ctx.service.name}' has several programs: {', '.join(sorted(mains)[:10])}. "
                    "Which one should run?",
                    sorted(mains)[:20],
                )
            chosen = match
        if not re.fullmatch(r"[\w./-]+", chosen):  # it becomes part of a shell command
            raise Unsupported(
                "The folder of the main package has a name that is not safe to build."
            )
        package = "." if chosen == "." else f"./{chosen}"
        return ctx.fact(
            "Main package",
            package,
            "detected",
            evidence=repo.evidence(mains[chosen], "go_main", "func main()"),
        )
