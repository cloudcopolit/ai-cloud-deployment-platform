"""PHP: Laravel, Symfony and plain PHP. Apache is part of the official image, so one container
serves pages and files, and what an application says in ``.htaccess`` goes on working."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from cloudpilot_ai.contracts import Evidence
from cloudpilot_ai.deployment.dockerfile.context import (
    RUNTIME_HOME,
    RUNTIME_USER,
    SECRET_NAME,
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
    WriteFile,
)
from cloudpilot_ai.deployment.dockerfile.providers.node import (
    node_constraint,
    package_manager,
    scripts,
    shell_command,
)
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput
from cloudpilot_ai.deployment.dockerfile.versions import UnreadableRange, parse, satisfies
from cloudpilot_ai.deployment.dockerfile.wheels import DependencyLimit


@dataclass(frozen=True)
class Extension:
    """What a PHP extension needs besides itself."""

    build: tuple[str, ...] = ()  # Debian packages to compile it
    run: tuple[str, ...] = ()  # and to use it
    configure: str = ""
    pecl: bool = False


EXTENSIONS = {
    "bcmath": Extension(),
    "calendar": Extension(),
    "exif": Extension(),
    "gettext": Extension(),
    "mysqli": Extension(),
    "pcntl": Extension(),
    "pdo_mysql": Extension(),
    "sockets": Extension(),
    "gd": Extension(
        ("libfreetype-dev", "libjpeg62-turbo-dev", "libpng-dev", "libwebp-dev"),
        ("libfreetype6", "libjpeg62-turbo", "libpng16-16t64", "libwebp7"),
        "docker-php-ext-configure gd --with-freetype --with-jpeg --with-webp",
    ),
    "gmp": Extension(("libgmp-dev",), ("libgmp10",)),
    "intl": Extension(("libicu-dev",), ("libicu76",)),
    "pdo_pgsql": Extension(("libpq-dev",), ("libpq5",)),
    "pgsql": Extension(("libpq-dev",), ("libpq5",)),
    "soap": Extension(("libxml2-dev",)),
    "xsl": Extension(("libxslt1-dev",), ("libxslt1.1",)),
    "zip": Extension(("libzip-dev",), ("libzip5",)),
    "apcu": Extension(pecl=True),
    "mongodb": Extension(("libssl-dev",), pecl=True),
    "redis": Extension(pecl=True),
}
# functions and classes of code without a composer.json that says what it needs
USED = {
    "mysqli": r"\bmysqli\b|\bmysqli_\w+\(",
    "pdo_mysql": r"['\"]mysql:",
    "pdo_pgsql": r"['\"]pgsql:",
    "pgsql": r"\bpg_\w+\(",
    "gd": r"\bimagecreate\w*\(",
    "redis": r"\bnew \\?Redis\(",
    "intl": r"\bnew \\?(?:NumberFormatter|IntlDateFormatter)\(",
}
FOLDERS = ("public", "web", "webroot", "public_html", "htdocs", "www")
FRAMEWORKS = {"laravel/framework": "Laravel", "symfony/framework-bundle": "Symfony"}

PORTS = "Listen ${PORT}\n"
SITE = """ServerName localhost
ServerTokens Prod
ServerSignature Off
# the way to the application is encrypted up to the balancer, which says so here
SetEnvIf X-Forwarded-Proto https HTTPS=on

<IfModule mpm_prefork_module>
    StartServers 3
    MinSpareServers 2
    MaxSpareServers 6
    MaxRequestWorkers 24
    MaxConnectionsPerChild 1000
</IfModule>

<VirtualHost *:${{PORT}}>
    DocumentRoot {root}
    <Directory {root}>
        AllowOverride All
        Options -Indexes +FollowSymLinks
        Require all granted
{front}    </Directory>
    <DirectoryMatch "/(vendor|node_modules|storage/framework|\\.git)/">
        <FilesMatch "\\.(php|json|lock|ya?ml|sh)$">
            Require all denied
        </FilesMatch>
    </DirectoryMatch>
    <FilesMatch "^(\\.|composer\\.|package(-lock)?\\.json)">
        Require all denied
    </FilesMatch>
    ErrorLog /dev/stderr
    CustomLog /dev/stdout combined
</VirtualHost>
"""
SETTINGS = """expose_php = Off
; variables of the environment reach $_ENV, where Symfony looks for them
variables_order = EGPCS
log_errors = On
error_log = /dev/stderr
opcache.enable = 1
opcache.validate_timestamps = 0
"""
EMPTY_KEY = "base64:" + "A" * 43 + "="  # only so that Laravel starts while the image is built
PORT = 8080
COMPOSER_CACHE = "/root/.composer/cache"


def _defaults(ctx: Context) -> str:
    """What stands in .env, which Symfony keeps in the repository for this: defaults that the
    environment overrules. Whatever could be a secret or holds a password stays out."""
    found, left_out = {}, []
    for line in (ctx.repo.read(".env") or "").splitlines():
        match = re.fullmatch(r"\s*([A-Z][A-Z0-9_]*)=(?:\"([^\"]*)\"|'([^']*)'|([^\s#]*))\s*", line)
        if not match or match[1] in {"APP_ENV", "APP_DEBUG"}:
            continue
        name, value = match[1], next((v for v in match.groups()[1:] if v is not None), "")
        if SECRET_NAME.search(name) or re.search(r"://[^/\s]*@", value) or len(value) > 200:
            left_out.append(name)
        elif value and "$" not in value:
            found[name] = value
    if left_out:
        ctx.assume(f"Not taken from .env, to be set as variables: {', '.join(left_out[:8])}.")
    rows = "".join(
        "    '{}' => '{}',\n".format(name, value.replace("\\", "\\\\").replace("'", "\\'"))
        for name, value in sorted(found.items())
    )
    return f"<?php return [\n{rows}];\n"[:4000]


def _requires(manifest: dict[str, Any]) -> dict[str, str]:
    found = manifest.get("require")
    return {str(k): str(v) for k, v in found.items()} if isinstance(found, dict) else {}


def _locked(repo: RepoView) -> Iterator[tuple[str, str, dict[str, str]]]:
    packages = repo.json("composer.lock").get("packages")
    for package in packages if isinstance(packages, list) else []:
        if isinstance(package, dict):
            yield (
                str(package.get("name", "")),
                str(package.get("version", "")),
                _requires(package),
            )


def _range(text: str) -> str:
    """Composer's way to write a range in the words of ``versions``."""
    text = re.sub(r"(?<!\|)\|(?!\|)", "||", text)
    return re.sub(r"~(\d+\.\d+)(?![\d.])", r"~>\1", text)  # ~8.1 is everything below 9


def php_constraint(repo: RepoView) -> tuple[str | None, Evidence | None]:
    manifest = repo.json("composer.json")
    config = manifest.get("config")
    platform = config.get("platform") if isinstance(config, dict) else None
    if isinstance(platform, dict) and platform.get("php"):
        cycle = ".".join(str(platform["php"]).split(".")[:2])
        return cycle, repo.evidence("composer.json", "composer_json", '"platform"')
    declared = _requires(manifest).get("php")
    if declared:
        return _range(declared), repo.evidence("composer.json", "composer_json", '"php"')
    pinned = repo.tool_version("php") or (repo.read(".php-version") or "").strip()
    return (pinned, None) if pinned else (None, None)


def _newest_that_all_accept(ctx: Context) -> DependencyLimit | None:
    """The lockfile was made for some version of PHP, and packages may refuse a newer one."""
    cycles = ctx.catalog.cycles("php")
    limit = DependencyLimit(cycles[0], "", "")
    for name, version, needs in _locked(ctx.repo):
        try:
            fits = [c for c in cycles if satisfies(f"{c}.99", _range(needs.get("php", "*")))]
        except UnreadableRange:
            continue
        if fits and parse(fits[0]) < parse(limit.newest):
            limit = DependencyLimit(fits[0], name, version)
    return limit if limit.package else None


class PhpProvider:
    name = "php"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.language == "php"

    def plan(self, ctx: Context) -> BuildPlan:
        repo = ctx.repo
        needs = _requires(repo.json("composer.json"))
        framework = next((label for name, label in FRAMEWORKS.items() if name in needs), None)
        constraint, source = php_constraint(repo)
        cycle = ctx.cycle("php", constraint, source, _newest_that_all_accept(ctx))
        image = ctx.image("php", cycle, "build")
        port = None
        if not ctx.is_worker:
            port = PORT
            ctx.fact("Port", str(port), "detected", note="Apache listens here; PORT changes it.")
        extensions = self._extensions(ctx, needs, framework)
        stages, steps = self._tools(ctx, extensions)
        if repo.exists("composer.json"):
            steps += self._dependencies(ctx, framework)
        else:
            steps.append(Copy(sources=["."], destination="."))
        if self._has_assets(repo):
            steps += self._assets(ctx, framework)
        packages = sorted({p for e in extensions for p in EXTENSIONS[e].run})
        runtime: list[Step] = [Run(commands=apt_install(*packages))] if packages else []
        runtime += [
            writable_workdir(),
            *(
                Copy(sources=[path], destination=path, from_stage="build")
                for path in ("/usr/local/lib/php/extensions", "/usr/local/etc/php/conf.d")
            ),
            Run(
                commands=[
                    "a2enmod -q rewrite headers",
                    "cp /usr/local/etc/php/php.ini-production /usr/local/etc/php/php.ini",
                ]
            ),
            WriteFile(destination="/usr/local/etc/php/conf.d/zz-app.ini", content=SETTINGS),
        ]
        if port:
            root, front = self._document_root(ctx, framework)
            site = SITE.format(
                root=root, front="        FallbackResource /index.php\n" if front else ""
            )
            runtime += [
                WriteFile(destination="/etc/apache2/ports.conf", content=PORTS),
                WriteFile(
                    destination="/etc/apache2/sites-available/000-default.conf", content=site
                ),
            ]
        runtime.append(Copy(sources=["/app"], destination="/app", from_stage="build", owned=True))
        env = {**RUNTIME_HOME, **self._environment(framework)}
        if port:
            env["PORT"] = str(port)
        return BuildPlan(
            provider=self.name,
            stages=[
                *stages,
                BuildStage(
                    name="build",
                    image=image,
                    env={"COMPOSER_ALLOW_SUPERUSER": "1", "COMPOSER_CACHE_DIR": COMPOSER_CACHE},
                    steps=steps,
                ),
                BuildStage(name="runtime", image=image, env=env, steps=runtime, user=RUNTIME_USER),
            ],
            command=self._start(ctx, framework),
            port=port,
            ignore=["vendor", "**/node_modules", "public/build", "public/hot", "var/*"],
            release_command=self._release(repo, framework),
        )

    # ───────────── what it needs ─────────────
    @staticmethod
    def _extensions(ctx: Context, needs: dict[str, str], framework: str | None) -> list[str]:
        repo = ctx.repo
        wanted = {name.removeprefix("ext-") for name in needs if name.startswith("ext-")}
        for _, _, theirs in _locked(repo):
            wanted |= {name.removeprefix("ext-") for name in theirs if name.startswith("ext-")}
        if framework:  # whichever database the environment gets
            wanted |= {"bcmath", "intl", "pdo_mysql", "pdo_pgsql", "zip"}
            wanted |= {"pcntl"} if framework == "Laravel" else set()
        if "predis/predis" not in needs and any("REDIS" in name for name in repo.env_names):
            wanted.add("redis")
        if not repo.exists("composer.json"):
            text = "\n".join(text for _, text in repo.sources(".php"))
            wanted |= {name for name, used in USED.items() if re.search(used, text)}
        found = sorted(wanted & EXTENSIONS.keys())
        if found:
            ctx.fact("PHP extensions", ", ".join(found), "inferred")
        if "imagick" in wanted:
            ctx.assume("The imagick extension is not installed; images are changed with GD.")
        return found

    @staticmethod
    def _tools(ctx: Context, extensions: list[str]) -> tuple[list[BuildStage], list[Step]]:
        """Composer, Node.js for the front end, and the extensions, in the image of PHP."""
        stages, steps = [], list[Step]()
        if ctx.repo.exists("composer.json"):
            stages.append(BuildStage(name="composer", image=ctx.catalog.shared("composer")))
            steps.append(
                Copy(sources=["/usr/bin/composer"], destination="/usr/bin/", from_stage="composer")
            )
        if PhpProvider._has_assets(ctx.repo):
            constraint, source = node_constraint(ctx.repo)
            node = ctx.image("node", ctx.cycle("node", constraint, source), "build")
            stages.append(BuildStage(name="node", image=node))
            # some front ends ask the application for its routes while they are built, so both
            # have to be in one place
            modules = "/usr/local/lib/node_modules"
            steps += [
                Copy(
                    sources=["/usr/local/bin/node"],
                    destination="/usr/local/bin/",
                    from_stage="node",
                ),
                Copy(sources=[modules], destination=modules, from_stage="node"),
                Run(
                    commands=[
                        f"ln -s {modules}/npm/bin/{name}-cli.js /usr/local/bin/{name}"
                        for name in ("npm", "npx")
                    ]
                ),
            ]
        libraries = {p for e in extensions for p in EXTENSIONS[e].build}
        steps.append(Run(commands=apt_install("git", "unzip", *libraries)))
        compiled = [e for e in extensions if not EXTENSIONS[e].pecl]
        added = [e for e in extensions if EXTENSIONS[e].pecl]
        commands = [EXTENSIONS[e].configure for e in compiled if EXTENSIONS[e].configure]
        if compiled:
            commands.append(f"docker-php-ext-install -j$(nproc) {' '.join(compiled)}")
        if added:
            commands += [
                f"pecl install {' '.join(added)}",
                f"docker-php-ext-enable {' '.join(added)}",
            ]
        if commands:
            steps.append(Run(commands=commands))
        return stages, steps

    @staticmethod
    def _dependencies(ctx: Context, framework: str | None) -> list[Step]:
        repo, steps = ctx.repo, list[Step]()
        locked = repo.exists("composer.lock")
        if locked:
            ctx.fact(
                "Package manager",
                "Composer",
                "detected",
                evidence=repo.evidence("composer.lock", "lockfile"),
            )
        else:
            ctx.assume("Without a lockfile, each build may install newer dependency versions.")
        install = (
            "composer install --no-dev --no-interaction --prefer-dist --no-scripts --no-autoloader"
        )
        if '"path"' in (repo.read("composer.json") or ""):  # packages inside the repository
            steps.append(Copy(sources=["."], destination="."))
        else:
            files = ["composer.json", *(["composer.lock"] if locked else [])]
            files += ["symfony.lock"] if repo.exists("symfony.lock") else []
            steps.append(Copy(sources=files, destination="./"))
        steps.append(Run(commands=[install], cache=[COMPOSER_CACHE]))
        steps.append(Copy(sources=["."], destination="."))
        env = {**ctx.build_placeholders(), **PhpProvider._while_building(framework)}
        if framework == "Laravel":
            folders = " ".join(
                f"storage/framework/{name}" for name in ("cache/data", "sessions", "views")
            )
            steps.append(Run(commands=[f"mkdir -p {folders} storage/logs bootstrap/cache"]))
        commands = ["composer dump-autoload --optimize --no-dev"]
        if framework == "Symfony":
            # Symfony reads .env.local.php in place of .env, which never goes into an image
            steps.append(WriteFile(destination=".env.local.php", content=_defaults(ctx)))
            commands.append("composer run-script --no-dev post-install-cmd")
            if "symfony/asset-mapper" in _requires(repo.json("composer.json")):
                commands.append("php bin/console asset-map:compile")
        steps.append(Run(commands=commands, env=env))
        return steps

    @staticmethod
    def _has_assets(repo: RepoView) -> bool:
        return any(name in scripts(repo) for name in ("build", "production"))

    @staticmethod
    def _assets(ctx: Context, framework: str | None) -> list[Step]:
        manager = package_manager(ctx)
        script = "build" if "build" in scripts(ctx.repo) else "production"
        ctx.fact(
            "Front end",
            f"{manager.run} {script}",
            "detected",
            evidence=ctx.repo.evidence("package.json", "package_json", f'"{script}"'),
        )
        env = {**ctx.build_placeholders(), **PhpProvider._while_building(framework)}
        steps: list[Step] = [Run(commands=manager.setup)] if manager.setup else []
        return [
            *steps,
            Run(commands=[manager.install], cache=[manager.cache], env=manager.env),
            *ctx.public_args(),
            Run(commands=[f"{manager.run} {script}", "rm -rf node_modules"], env=env),
        ]

    # ───────────── how it runs ─────────────
    @staticmethod
    def _while_building(framework: str | None) -> dict[str, str]:
        if framework == "Laravel":
            return {"APP_KEY": EMPTY_KEY, "DB_CONNECTION": "sqlite", "CACHE_STORE": "array"}
        if framework == "Symfony":
            # Doctrine reads the release of the database from its address
            address = "postgresql://build:build@localhost:5432/build?serverVersion=17"
            return {
                "APP_ENV": "prod",
                "APP_SECRET": "build-only-placeholder",
                "DATABASE_URL": address,
            }
        return {}

    @staticmethod
    def _environment(framework: str | None) -> dict[str, str]:
        if framework == "Laravel":
            return {"APP_ENV": "production", "APP_DEBUG": "false", "LOG_CHANNEL": "stderr"}
        return {"APP_ENV": "prod", "APP_DEBUG": "0"} if framework == "Symfony" else {}

    @staticmethod
    def _document_root(ctx: Context, framework: str | None) -> tuple[str, bool]:
        """The folder whose files visitors may see, and whether one page answers for all."""
        repo = ctx.repo
        answered = ctx.answer("folder")
        if answered and re.fullmatch(r"[\w./-]+", answered) and ".." not in answered:
            folder = ctx.fact("Folder of the site", answered.strip("/") or ".", "answered")
        else:
            having = [f for f in FOLDERS if repo.exists(f"{f}/index.php")]
            if not having and repo.exists("index.php"):
                having = ["."]
            if not having:
                raise ctx.ask(
                    "folder", f"Which folder of '{ctx.service.name}' holds its index.php?"
                )
            page = "index.php" if having[0] == "." else f"{having[0]}/index.php"
            folder = ctx.fact(
                "Folder of the site",
                having[0],
                "detected",
                evidence=repo.evidence(page, "front_page"),
            )
        front = framework is not None or (folder != "." and repo.exists("composer.json"))
        return ("/app" if folder == "." else f"/app/{folder}"), front

    @staticmethod
    def _start(ctx: Context, framework: str | None) -> list[str]:
        answered, declared = ctx.answer("start"), ctx.repo.procfile(ctx.process)
        if answered:
            return shell_command(ctx.fact("Start command", answered, "answered"))
        if not ctx.is_worker:
            return ["apache2-foreground"]
        if declared:
            source = ctx.repo.evidence("Procfile", "procfile", declared)
            return shell_command(ctx.fact("Start command", declared, "detected", evidence=source))
        if framework == "Laravel":
            text = "php artisan queue:work --tries=3 --max-time=3600"
            return shell_command(ctx.fact("Start command", text, "inferred"))
        if framework == "Symfony":
            text = "php bin/console messenger:consume async --time-limit=3600"
            return shell_command(ctx.fact("Start command", text, "inferred"))
        raise ctx.ask("start", f"Which command starts '{ctx.service.name}' in production?")

    @staticmethod
    def _release(repo: RepoView, framework: str | None) -> str | None:
        if declared := repo.procfile("release"):
            return declared
        if framework == "Laravel" and repo.has_dir("database/migrations"):
            return "php artisan migrate --force"
        if framework == "Symfony" and repo.has_dir("migrations"):
            return (
                "php bin/console doctrine:migrations:migrate --no-interaction --allow-no-migration"
            )
        return None
