"""Ruby on Rails and Rack applications."""

from __future__ import annotations

import re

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
    Run,
    Step,
    Unsupported,
)
from cloudpilot_ai.deployment.dockerfile.providers.node import shell_command
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput

BUNDLE = "/usr/local/bundle"
SYSTEM_LIBRARIES = {
    "pg": ("libpq5",),
    "mysql2": ("libmariadb3",),
    "sqlite3": ("libsqlite3-0",),
    "ruby-vips": ("libvips42t64",),
    "image_processing": ("libvips42t64",),
}
NODE_GEMS = ("jsbundling-rails", "cssbundling-rails", "webpacker", "shakapacker", "vite_rails")


def gems(repo: RepoView) -> set[str]:
    return set(re.findall(r"^\s*gem\s+['\"]([\w-]+)['\"]", repo.read("Gemfile") or "", re.M))


def ruby_constraint(repo: RepoView) -> tuple[str | None, Evidence | None]:
    pinned = (repo.read(".ruby-version") or "").strip().removeprefix("ruby-")
    if pinned:
        return pinned, repo.evidence(".ruby-version", "version_file")
    lock = re.search(r"RUBY VERSION\s+ruby (\d+\.\d+\.\d+)", repo.read("Gemfile.lock") or "")
    if lock:
        return lock.group(1), repo.evidence("Gemfile.lock", "lockfile", "RUBY VERSION")
    line = re.search(r"^ruby\s+(.+)$", repo.read("Gemfile") or "", re.M)
    if line:
        clauses = re.findall(r"['\"]([^'\"]+)['\"]", line.group(1).split("file:")[0])
        if clauses:
            return ", ".join(clauses), repo.evidence("Gemfile", "gemfile", line.group(0))
    return None, None


class RubyProvider:
    name = "ruby"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.language == "ruby" and repo.exists("Gemfile")

    def plan(self, ctx: Context) -> BuildPlan:
        repo = ctx.repo
        names = gems(repo)
        bundled = sorted(names & set(NODE_GEMS))
        if bundled:
            raise Unsupported(
                f"Rails apps that build assets with Node.js ({', '.join(bundled)}) "
                "need a Dockerfile in the repository for now."
            )
        constraint, source = ruby_constraint(repo)
        cycle = ctx.cycle("ruby", constraint, source)
        rails = ctx.service.framework == "Ruby on Rails"
        port = None if ctx.is_worker else ctx.port(3000)
        locked = repo.exists("Gemfile.lock")
        if locked:
            ctx.fact(
                "Package manager",
                "Bundler",
                "detected",
                evidence=repo.evidence("Gemfile.lock", "lockfile"),
            )
        else:
            ctx.assume("Without a lockfile, each build may install newer dependency versions.")

        bundle_env = {
            "BUNDLE_WITHOUT": "development:test",
            "BUNDLE_PATH": BUNDLE,
            "RAILS_ENV": "production",
            "RACK_ENV": "production",
        }
        if locked:
            bundle_env["BUNDLE_DEPLOYMENT"] = "1"
        manifests = [f for f in ("Gemfile", "Gemfile.lock", ".ruby-version") if repo.exists(f)]
        steps: list[Step] = [Copy(sources=manifests, destination="./")]
        if repo.has_dir("vendor") or repo.has_dir("engines"):
            steps = [Copy(sources=["."], destination=".")]
        steps += [
            Run(commands=["bundle install --jobs 4", f"rm -rf {BUNDLE}/ruby/*/cache"]),
            Copy(sources=["."], destination="."),
        ]
        if rails and names & {"propshaft", "sprockets-rails", "sprockets", "sassc-rails"}:
            ctx.fact(
                "Assets",
                "assets:precompile runs during the build",
                "detected",
                evidence=repo.evidence("Gemfile", "gemfile"),
            )
            steps.append(
                Run(
                    commands=["bundle exec rails assets:precompile"],
                    env={
                        "SECRET_KEY_BASE_DUMMY": "1",
                        "SECRET_KEY_BASE": "build-only-placeholder",
                        **ctx.build_placeholders(),
                    },
                )
            )
        libraries = sorted({lib for g in names for lib in SYSTEM_LIBRARIES.get(g, ())})
        runtime_steps: list[Step] = [
            Run(commands=apt_install("libjemalloc2", "libyaml-0-2", *libraries)),
            writable_workdir(),
            Copy(sources=[BUNDLE], destination=BUNDLE, from_stage="build"),
            Copy(sources=["/app"], destination="/app", from_stage="build", owned=True),
        ]
        if rails:
            runtime_steps.append(
                Run(commands=["mkdir -p tmp log storage", "chown -R 10001:10001 tmp log storage"])
            )
        env = {
            **bundle_env,
            **RUNTIME_HOME,
            "RAILS_LOG_TO_STDOUT": "1",
            "RAILS_SERVE_STATIC_FILES": "1",
        }
        if port:
            env["PORT"] = str(port)
        return BuildPlan(
            provider=self.name,
            stages=[
                BuildStage(
                    name="build",
                    image=ctx.image("ruby", cycle, "build"),
                    env=bundle_env,
                    steps=steps,
                ),
                BuildStage(
                    name="runtime",
                    image=ctx.image("ruby", cycle, "runtime"),
                    env=env,
                    steps=runtime_steps,
                    user=RUNTIME_USER,
                ),
            ],
            command=self._start(ctx, rails),
            port=port,
            ignore=["log/*", "tmp/*", "storage/*", "config/master.key", "node_modules", ".bundle"],
            release_command=repo.procfile("release")
            or ("bundle exec rails db:migrate" if rails and repo.has_dir("db/migrate") else None),
        )

    @staticmethod
    def _start(ctx: Context, rails: bool) -> list[str]:
        repo = ctx.repo
        answered, declared = ctx.answer("start"), repo.procfile(ctx.process)
        if answered:
            return shell_command(ctx.fact("Start command", answered, "answered"))
        if declared:
            source = repo.evidence("Procfile", "procfile", declared)
            return shell_command(ctx.fact("Start command", declared, "detected", evidence=source))
        if not ctx.is_worker:
            if rails and repo.exists("config/puma.rb"):
                text = "bundle exec puma -C config/puma.rb"
                source = repo.evidence("config/puma.rb", "puma_config")
                return shell_command(ctx.fact("Start command", text, "inferred", evidence=source))
            if rails:
                text = "bundle exec rails server -b 0.0.0.0 -p $PORT"
                return shell_command(ctx.fact("Start command", text, "inferred"))
            if repo.exists("config.ru"):
                text = "bundle exec rackup --host 0.0.0.0 --port $PORT"
                source = repo.evidence("config.ru", "rack_config")
                return shell_command(ctx.fact("Start command", text, "inferred", evidence=source))
        raise ctx.ask("start", f"Which command starts '{ctx.service.name}' in production?")
