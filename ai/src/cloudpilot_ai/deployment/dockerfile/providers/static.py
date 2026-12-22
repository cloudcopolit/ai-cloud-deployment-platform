"""Sites served as files: plain HTML and single-page applications built by a bundler."""

from __future__ import annotations

import re

from cloudpilot_ai.deployment.dockerfile.context import Context
from cloudpilot_ai.deployment.dockerfile.model import (
    BuildPlan,
    BuildStage,
    Copy,
    Run,
    Step,
    WriteFile,
)
from cloudpilot_ai.deployment.dockerfile.providers.node import (
    IGNORE,
    install_and_copy,
    node_constraint,
    package_manager,
    scripts,
)
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput

PORT = 8080
WEB_ROOT = "/usr/share/nginx/html"
OUTPUT_BY_TOOL = (
    ("react-scripts", "build"),
    ("gatsby", "public"),
    ("vite", "dist"),
    ("astro", "dist"),
    ("@vue/cli-service", "dist"),
    ("parcel", "dist"),
    ("webpack", "dist"),
)

NGINX = """server {{
    listen {port};
    root {root};
    server_tokens off;

    location / {{
        try_files $uri $uri.html $uri/ {fallback};
    }}
    location ~* \\.(js|css|woff2?|png|jpe?g|gif|svg|webp|ico)$ {{
        expires 7d;
    }}
}}
"""


def exports_static_next(repo: RepoView, service: ServiceInput) -> bool:
    """Next.js with ``output: 'export'`` produces files, not a server."""
    return service.framework == "Next.js" and any(
        re.search(r"output:\s*['\"]export['\"]", repo.read(name) or "")
        for name in ("next.config.js", "next.config.mjs", "next.config.ts")
    )


class StaticProvider:
    name = "static"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.static_site or exports_static_next(repo, service)

    def plan(self, ctx: Context) -> BuildPlan:
        ctx.fact("Port", str(PORT), "default", note="Served by nginx as a non-root user.")
        exported = exports_static_next(ctx.repo, ctx.service)
        built = exported or (ctx.service.needs_build and ctx.repo.exists("package.json"))
        stages = [self._build_stage(ctx)] if built else []
        fallback = "/index.html" if built else "=404"
        steps: list[Step] = [
            WriteFile(
                destination="/etc/nginx/conf.d/default.conf",
                content=NGINX.format(port=PORT, root=WEB_ROOT, fallback=fallback),
            )
        ]
        if built:
            steps.append(Copy(sources=["/app/.site/"], destination=WEB_ROOT, from_stage="build"))
        else:
            steps.append(Copy(sources=["."], destination=WEB_ROOT))
        stages.append(
            BuildStage(
                name="runtime",
                image=ctx.catalog.shared("static"),
                steps=steps,
                user="101:101",
            )
        )
        return BuildPlan(
            provider=self.name,
            stages=stages,
            command=["nginx", "-g", "daemon off;"],
            port=PORT,
            ignore=[*IGNORE, "README.md"],
        )

    def _build_stage(self, ctx: Context) -> BuildStage:
        repo = ctx.repo
        constraint, source = node_constraint(repo)
        cycle = ctx.cycle("node", constraint, source)
        manager = package_manager(ctx)
        if "build" not in scripts(repo):
            raise ctx.ask("build", f"Which npm script builds '{ctx.service.name}'?")
        ctx.fact(
            "Build command",
            f"{manager.run} build",
            "detected",
            evidence=repo.evidence("package.json", "package_json_scripts", '"build"'),
        )
        output = self._output(ctx)
        args = ctx.public_args()
        if args:
            ctx.assume(
                "Browser variables ("
                + ", ".join(a.name for a in args[:6])
                + ") are fixed when the image is built; changing them needs a rebuild."
            )
        return BuildStage(
            name="build",
            image=ctx.image("node", cycle, "build"),
            env=manager.env,
            steps=[
                *install_and_copy(ctx, manager),
                *args,
                Run(commands=[f"{manager.run} build", *output]),
            ],
        )

    @staticmethod
    def _output(ctx: Context) -> list[str]:
        """Commands that move the built site to one known place, whatever the bundler calls it."""
        repo = ctx.repo
        manifest = repo.json("package.json")
        deps = {
            **(manifest.get("dependencies") or {}),
            **(manifest.get("devDependencies") or {}),
        }
        if "@angular/core" in deps:
            ctx.fact("Build output", "dist/**/index.html", "inferred", note="Angular layout")
            return [
                "page=$(find dist -name index.html -o -name index.csr.html | sort | head -n 1)",
                'test -n "$page"',
                'dir=$(dirname "$page")',
                'cp -r "$dir" .site',
                "if [ -f .site/index.csr.html ]; then cp .site/index.csr.html .site/index.html; fi",
            ]
        if exports_static_next(repo, ctx.service):
            ctx.fact("Build output", "out", "detected", note="Next.js static export")
            return ["cp -r out .site"]
        configured = None
        for name in ("vite.config.ts", "vite.config.js", "vite.config.mts", "vite.config.mjs"):
            match = re.search(r"outDir:\s*['\"]([\w./-]+)['\"]", repo.read(name) or "")
            if match and ".." not in match.group(1):
                configured = (match.group(1), name)
        if configured:
            folder, name = configured
            ctx.fact(
                "Build output", folder, "detected", evidence=repo.evidence(name, "vite", "outDir")
            )
        else:
            folder = next((out for tool, out in OUTPUT_BY_TOOL if tool in deps), "dist")
            ctx.fact("Build output", folder, "inferred", note="Default folder of the bundler")
        return [f"cp -r {folder.strip('/').removeprefix('./')} .site"]
