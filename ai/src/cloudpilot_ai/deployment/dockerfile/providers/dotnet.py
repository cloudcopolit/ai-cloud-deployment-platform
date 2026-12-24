"""ASP.NET Core and .NET workers. A project is built together with the projects it refers to, so
the build gets the folder that holds all of them."""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import replace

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
    WriteFile,
)
from cloudpilot_ai.deployment.dockerfile.providers.node import shell_command
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput
from cloudpilot_ai.deployment.dockerfile.workspace import Workspace, safe_folder

# read by the build from every folder above a project
SHARED_FILES = (
    "Directory.Build.props",
    "Directory.Build.targets",
    "Directory.Packages.props",
    "NuGet.config",
    "nuget.config",
    "NuGet.Config",
    "global.json",
    ".config/dotnet-tools.json",
)
RUNS = re.compile(r'Sdk="Microsoft\.NET\.Sdk\.(Web|Worker)"|<OutputType>\s*Exe\s*<', re.I)
MOST_PROJECTS = 200


def _at_top(repo: RepoView) -> RepoView:
    return replace(repo, root=".")


def _projects(repo: RepoView) -> list[str]:
    """Projects in the folder of the service that make a program, the shallowest first."""
    return [
        path
        for path, text in repo.sources(".csproj")
        if RUNS.search(text) and not re.search(r"test", path, re.I)
    ]


def _closure(whole: RepoView, project: str) -> set[str]:
    """The project and every project it refers to, directly or through others."""
    seen: set[str] = set()
    todo = [project]
    while todo and len(seen) < MOST_PROJECTS:
        path = todo.pop()
        text = whole.read(path)
        if path in seen or text is None:
            continue
        seen.add(path)
        for found in re.findall(r'<ProjectReference\s+Include="([^"]+)"', text):
            todo.append(
                posixpath.normpath(
                    posixpath.join(posixpath.dirname(path), found.replace("\\", "/"))
                )
            )
    return seen


def _common(folders: set[str]) -> str:
    parts = [f.split("/") if f not in {"", "."} else [] for f in folders]
    shared: list[str] = []
    for level in zip(*parts, strict=False):
        if len(set(level)) > 1:
            break
        shared.append(level[0])
    return "/".join(shared) or "."


class DotnetProvider:
    name = "dotnet"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.language == "csharp" and bool(_projects(repo))

    def plan(self, ctx: Context) -> BuildPlan:
        project = self._project(ctx)
        whole = _at_top(ctx.repo)
        path = project if ctx.repo.root in {"", "."} else f"{ctx.repo.root}/{project}"
        self._take_together(ctx, whole, _closure(whole, path))
        text = ctx.repo.read(project) or ""
        target = self._target(ctx, whole, path, text)
        cycle, forward = self._cycle(ctx, project, target)
        port = None if ctx.is_worker else ctx.port(8080)
        inside = path if ctx.sent.root == "." else path.removeprefix(f"{ctx.sent.root}/")
        if not safe_folder(inside):
            raise Unsupported("The path of the project has a name that is not safe to build.")
        publish = f"dotnet publish {inside} -c Release -o /out -p:UseAppHost=false"
        if len(self._targets(text)) > 1:
            publish += f" -f {target}"
        steps: list[Step] = [Copy(sources=["."], destination=".")]
        pinned = ctx.sent.json("global.json")
        if pinned.pop("sdk", None):
            ctx.assume("global.json asks for one release of the SDK; the newest one builds it.")
            steps.append(WriteFile(destination="global.json", content=json.dumps(pinned)[:4000]))
        commands = [publish]
        if ctx.sent.exists(".config/dotnet-tools.json"):  # a build may call them
            commands.insert(0, "dotnet tool restore")
        steps.append(
            Run(
                commands=commands,
                cache=["/root/.nuget/packages"],
                env=ctx.build_placeholders(),  # a project may make its migrations into a program
            )
        )
        env = {
            **RUNTIME_HOME,
            "DOTNET_EnableDiagnostics": "0",
            # the balancer speaks HTTP to it and says in a header what the visitor used
            "ASPNETCORE_FORWARDEDHEADERS_ENABLED": "true",
        }
        if forward:
            env["DOTNET_ROLL_FORWARD"] = "Major"
        if port:
            env |= {"PORT": str(port), "ASPNETCORE_HTTP_PORTS": str(port)}
        answered = ctx.answer("start")
        named = re.search(r"<AssemblyName>\s*([\w.-]+)\s*<", text)
        assembly = named.group(1) if named else posixpath.basename(project).removesuffix(".csproj")
        return BuildPlan(
            provider=self.name,
            stages=[
                BuildStage(
                    name="build",
                    image=ctx.image("dotnet", cycle, "build"),
                    env={"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"},
                    steps=steps,
                ),
                BuildStage(
                    name="runtime",
                    image=ctx.image("dotnet", cycle, "runtime"),
                    env=env,
                    steps=[
                        writable_workdir(),
                        Copy(sources=["/out"], destination="/app", from_stage="build", owned=True),
                    ],
                    user=RUNTIME_USER,
                ),
            ],
            command=shell_command(ctx.fact("Start command", answered, "answered"))
            if answered
            else ["dotnet", f"{assembly}.dll"],
            port=port,
            ignore=["**/bin", "**/obj", "**/TestResults", "**/appsettings.Development.json"],
        )

    @staticmethod
    def _project(ctx: Context) -> str:
        found = _projects(ctx.repo)
        answered = ctx.answer("main")
        if answered in found:
            return ctx.fact("Project", answered or "", "answered")
        web = [p for p in found if "Sdk.Web" in (ctx.repo.read(p) or "")]
        candidates = found if ctx.is_worker else web or found
        nearest = [p for p in candidates if p.count("/") == candidates[0].count("/")]
        if len(nearest) > 1:
            raise ctx.ask(
                "main",
                f"'{ctx.service.name}' has several programs: {', '.join(nearest[:10])}. "
                "Which one should run?",
                nearest[:20],
            )
        return ctx.fact(
            "Project",
            nearest[0],
            "detected",
            evidence=ctx.repo.evidence(nearest[0], "csproj", "Sdk="),
        )

    @staticmethod
    def _take_together(ctx: Context, whole: RepoView, projects: set[str]) -> None:
        """Everything that the project needs has to lie in what is sent to the build."""
        folders = {posixpath.dirname(p) or "." for p in projects}
        top = _common(folders | {ctx.repo.root or "."})
        above = top
        while above != ".":  # settings for all projects stand further up
            above = posixpath.dirname(above) or "."
            if any(
                whole.exists(name if above == "." else f"{above}/{name}") for name in SHARED_FILES
            ):
                top = above
        root = ctx.repo.root or "."
        if top != root:
            member = root if top == "." else root.removeprefix(f"{top}/")
            ctx.workspace = Workspace(top=replace(ctx.repo, root=top), member=member, first=())

    @staticmethod
    def _targets(text: str) -> list[str]:
        found = re.search(r"<TargetFrameworks?>\s*([^<]+?)\s*<", text)
        return [t.strip() for t in found.group(1).split(";") if t.strip()] if found else []

    def _target(self, ctx: Context, whole: RepoView, path: str, text: str) -> str:
        targets = self._targets(text)
        above = posixpath.dirname(path) or "."
        while not targets:
            name = "Directory.Build.props" if above == "." else f"{above}/Directory.Build.props"
            targets = self._targets(whole.read(name) or "")
            if above == ".":
                break
            above = posixpath.dirname(above) or "."
        modern = [t for t in targets if re.fullmatch(r"net(\d+)\.0|netcoreapp\d\.\d", t)]
        if targets and not modern:
            raise Unsupported(
                f"'{ctx.service.name}' is made for {targets[0]}, which runs on Windows only."
            )
        return max(modern, key=lambda t: [int(n) for n in re.findall(r"\d+", t)], default="")

    @staticmethod
    def _cycle(ctx: Context, project: str, target: str) -> tuple[str, bool]:
        """The release it runs on, and whether that is newer than the one it was made for."""
        asked = int((re.findall(r"\d+", target) or ["0"])[0])
        cycles = sorted(int(c) for c in ctx.catalog.cycles("dotnet"))
        source = ctx.repo.evidence(project, "csproj", target) if target else None
        if asked and asked < cycles[0]:
            ctx.assume(
                f"The application is made for .NET {asked}, which gets no security fixes any "
                f"longer. It runs on .NET {cycles[0]}."
            )
            cycle = ctx.fact(
                ".NET version",
                str(cycles[0]),
                "inferred",
                evidence=source,
                note=f"Made for {target}.",
            )
            return cycle, True
        return ctx.cycle("dotnet", str(asked) if asked else None, source), False
