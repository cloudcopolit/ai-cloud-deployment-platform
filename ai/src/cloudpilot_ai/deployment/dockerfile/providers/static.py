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
    join_workspace,
    node_constraint,
    package_manager,
    scripts,
)
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput

PORT = 8080
WEB_ROOT = "/usr/share/nginx/html"


def _newest_page(folder: str, skip: str) -> str:
    """The new page closest to the top of a folder; index.csr.html is Angular's name."""
    return (
        f"$(find {folder} {skip} -prune -o -newer /tmp/before -type f "
        "\\( -name index.html -o -name index.csr.html \\) -print "
        "| awk -F/ '{print NF, $0}' | sort -n | head -n 1 | cut -d ' ' -f 2-)"
    )


FIND_PAGE = f"page={_newest_page('.', '-path ./node_modules')}"
# A member of a monorepo may write its site beside itself, for example where a server serves it.
FIND_BESIDE = f"page=${{page:-{_newest_page('/app', '-name node_modules')}}}"
COLLECT_SITE = (
    'test -n "$page"',
    'cp -r "$(dirname "$page")" .site',
    "if [ ! -f .site/index.html ]; then cp .site/index.csr.html .site/index.html; fi",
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
            site = f"{ctx.app}/.site/"
            steps.append(Copy(sources=[site], destination=WEB_ROOT, from_stage="build"))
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
        join_workspace(ctx)
        constraint, source = node_constraint(repo)
        if constraint is None and ctx.workspace:
            constraint, source = node_constraint(ctx.sent)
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
        ctx.fact(
            "Build output",
            "the folder where the build writes index.html",
            "inferred",
            note="Found after the build, so any bundler and any folder name works.",
        )
        args = ctx.public_args()
        if args:
            ctx.assume(
                "Browser variables ("
                + ", ".join(a.name for a in args[:6])
                + ") are fixed when the image is built; changing them needs a rebuild."
            )
        find = [FIND_PAGE, FIND_BESIDE] if ctx.workspace else [FIND_PAGE]
        build = ["touch /tmp/before", f"{manager.run} build", *find, *COLLECT_SITE]
        return BuildStage(
            name="build",
            image=ctx.image("node", cycle, "build"),
            env=manager.env,
            steps=[
                *install_and_copy(ctx, manager),
                *args,
                Run(commands=ctx.inside(build)),
            ],
        )
