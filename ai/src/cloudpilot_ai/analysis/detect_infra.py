"""Container, compose, configuration, environment, port, health and static-site detectors.
Text in, facts out. YAML is parsed with yaml.safe_load only."""

from __future__ import annotations

import posixpath
import re
import shlex
from typing import Any

import yaml

from cloudpilot_ai.analysis.facts import ConfigKind, Facts, Process, directory_of, line_of
from cloudpilot_ai.analysis.files import Kind, in_non_service_dir, is_tooling_dockerfile
from cloudpilot_ai.analysis.secrets import redact
from cloudpilot_ai.contracts import Evidence, ServiceType, Severity

# image name fragment -> data store engine (compose "image:" services are infrastructure)
IMAGE_STORES = {
    "postgres": "postgresql",
    "postgis": "postgresql",
    "timescale": "postgresql",
    "mysql": "mysql",
    "mariadb": "mariadb",
    "mongo": "mongodb",
    "redis": "redis",
    "valkey": "redis",
    "memcached": "memcached",
    "rabbitmq": "rabbitmq",
    "cp-kafka": "kafka",
    "bitnami/kafka": "kafka",
    "apache/kafka": "kafka",
    "redpanda": "kafka",
    "elasticsearch": "elasticsearch",
    "opensearch": "elasticsearch",
    "minio": "minio",
    "nats": "nats",
    "cassandra": "cassandra",
}
# compose services that only support local development
DEV_TOOL_IMAGES = (
    "zookeeper",
    "kafka-ui",
    "kafdrop",
    "adminer",
    "pgadmin",
    "mailhog",
    "mailpit",
    "localstack",
    "redis-commander",
    "mongo-express",
    "jaeger",
    "prometheus",
    "grafana",
    "zipkin",
    "portainer",
    "traefik",
    "nginx-proxy",
)
BASE_IMAGE_LANGUAGE = {
    "python": "python",
    "node": "javascript",
    "golang": "go",
    "eclipse-temurin": "java",
    "openjdk": "java",
    "amazoncorretto": "java",
    "maven": "java",
    "gradle": "java",
    "ruby": "ruby",
    "php": "php",
    "rust": "rust",
    "mcr.microsoft.com/dotnet": "csharp",
}

NEST_HEALTH = re.compile(
    r"""@Controller\(\s*["'`]/?((?:api/)?(?:health\w*|ready\w*|live\w*|status))["'`]"""
)
HEALTH_ROUTE = re.compile(
    r"""(?:["'`])(/(?:api/)?(?:v\d+/)?(?:health(?:z|check)?|healthy|ready|readyz|livez|ping|status|actuator/health))(?:["'`])"""
)
# the address a container's own health check asks, in Compose or in a Dockerfile
PROBED = re.compile(r"https?://[\w.\-\[\]${}]+(?::[\w${}]+)?(/[\w./-]*)?(?=[\s\"'`,;|&?)\]]|$)")
ENV_REFS = [
    re.compile(r"""os\.(?:environ\.get|getenv)\(\s*["']([A-Z][A-Z0-9_]{1,127})["']"""),
    re.compile(r"""os\.environ\[\s*["']([A-Z][A-Z0-9_]{1,127})["']\s*\]"""),
    re.compile(r"""process\.env\.([A-Z][A-Z0-9_]{1,127})"""),
    re.compile(r"""process\.env\[\s*["']([A-Z][A-Z0-9_]{1,127})["']\s*\]"""),
    re.compile(r"""os\.Getenv\(\s*"([A-Z][A-Z0-9_]{1,127})"\s*\)"""),
    re.compile(r"""System\.getenv\(\s*"([A-Z][A-Z0-9_]{1,127})"\s*\)"""),
    re.compile(r"""\$\{([A-Z][A-Z0-9_]{1,127})(?::[^}]*)?\}"""),  # Spring / compose placeholders
    re.compile(r"""import\.meta\.env\.([A-Z][A-Z0-9_]{1,127})"""),
]
DB_URL_SIGNALS = [
    (
        re.compile(r"sqlite(?:\+\w+)?:///|sqlite3\.connect\(|django\.db\.backends\.sqlite3"),
        "sqlite",
    ),
    (re.compile(r"postgres(?:ql)?(?:\+\w+)?://|django\.db\.backends\.postgresql"), "postgresql"),
    (re.compile(r"mysql(?:\+\w+)?://|django\.db\.backends\.mysql"), "mysql"),
    (re.compile(r"mongodb(?:\+srv)?://"), "mongodb"),
    (re.compile(r"\bredis://"), "redis"),
]
# Env keys that name the application's own listening port (DATABASE_PORT etc. do not).
APP_PORT_KEYS = frozenset({"PORT", "APP_PORT", "SERVER_PORT", "HTTP_PORT", "API_PORT", "WEB_PORT"})
PORT_IN_CODE = [
    re.compile(r"""(?:environ\.get|getenv|Getenv)\(\s*["']PORT["']\s*,\s*["']?(\d{2,5})"""),
    re.compile(r"""\.listen\(\s*(?:process\.env\.PORT\s*(?:\|\||\?\?)\s*)?(\d{2,5})"""),
    re.compile(r"""PORT\s*(?:\|\||\?\?|or)\s*["']?(\d{2,5})"""),
    re.compile(
        r"""\b(?:uvicorn\.run|app\.run|runserver|serve|createServer|HTTPServer)\b[^\n]*\bport\s*=\s*(\d{2,5})\b"""
    ),
    re.compile(r"""(?:--port|-p)\s+(\d{2,5})\b"""),
    re.compile(r"""ListenAndServe\(\s*":(\d{2,5})\""""),
    re.compile(r"""\.Run\(\s*":(\d{2,5})\""""),
]


def _service_for(facts: Facts, path: str, *, create: bool = True):
    """The service whose root contains `path` (deepest match), or a new one at its directory."""
    directory = directory_of(path)
    best = None
    for root, svc in facts.services.items():
        contains = root == "." or directory == root or directory.startswith(root + "/")
        if contains and (best is None or len(root) > len(best.root)):
            best = svc
    if best is not None and (best.root == directory or not create):
        return best
    return facts.service(directory) if create else best


# ───────────────────────── Dockerfile ─────────────────────────
def _built_from(facts: Facts, path: str, text: str) -> str | None:
    """The repository's root, when the files it copies are there and not beside it."""
    folder = directory_of(path)
    if folder == ".":
        return None
    sources = {
        part.removeprefix("./").strip("/")
        for line in re.findall(r"^\s*COPY\s+(?!.*--from)(.+)$", text, re.M | re.I)
        for part in re.sub(r"--\w+=\S+\s+", "", line).split()[:-1]
        if not re.search(r"[*?\[\"$<]", part)
    } - {"", "."}

    def there(prefix: str) -> bool:
        paths = facts.snapshot.kinds
        return all(
            f"{prefix}{s}" in paths or any(p.startswith(f"{prefix}{s}/") for p in paths)
            for s in sources
        )

    return "." if sources and not there(f"{folder}/") and there("") else None


def detect_dockerfiles(facts: Facts) -> None:
    for path in facts.snapshot.of_kind(Kind.DOCKERFILE):
        text = facts.snapshot.files[path]
        facts.config(path, "dockerfile", "dockerfile")
        if in_non_service_dir(path) and not path.startswith(("docker/", "deploy/")):
            continue
        if is_tooling_dockerfile(path):
            continue  # test, CI or developer-tool image
        bases = re.findall(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", text, re.M | re.I)
        final = bases[-1].lower() if bases else ""
        store = next(
            (e for f, e in IMAGE_STORES.items() if final.startswith(f) or f"/{f}" in final), None
        )
        if store is not None:
            facts.data_store(
                store,
                f"{path} builds a {final[:60]} image",
                0.9,
                facts.evidence(path, "dockerfile_from"),
            )
            continue
        root = directory_of(path)
        if root in {"docker", "deploy", ".docker"}:
            root = "."  # Dockerfiles kept in a docker/ folder usually build the repository root
        svc = facts.service(root)
        if svc.dockerfile is None:
            svc.dockerfile, svc.build_context = path, _built_from(facts, path, text)
        svc.add_evidence(facts.evidence(path, "dockerfile"))
        svc.confidence = max(svc.confidence, 0.7)
        stages = re.findall(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", text, re.M | re.I)
        if stages and svc.language is None:
            last = stages[-1].lower()
            for prefix, language in BASE_IMAGE_LANGUAGE.items():
                if prefix in last:
                    svc.language = language
            if any(s in last for s in ("nginx", "httpd", "caddy")) and svc.service_type is None:
                svc.service_type = ServiceType.WEB
                svc.static_site = True
                svc.set_port(8080 if "unprivileged" in last else 80, 0.6, f"{last[:60]} default")
        # Parse EXPOSE from the final stage in multi-stage Dockerfiles (fallback to all stages).
        stage_chunks = re.split(r"(?mi)^\s*FROM\s+", text)
        final_stage_text = stage_chunks[-1] if len(stage_chunks) > 1 else text
        expose_re = re.compile(r"^\s*EXPOSE\s+(\d{2,5})", re.M | re.I)
        exposed_match = expose_re.search(final_stage_text) or expose_re.search(text)
        exposed = [exposed_match.group(1)] if exposed_match else []
        if exposed_match:
            offset = (
                text.rfind(final_stage_text) + exposed_match.start()
                if exposed_match.re.search(final_stage_text)
                else exposed_match.start()
            )
            line = line_of(text, offset)
            svc.set_port(int(exposed[0]), 0.9, f"EXPOSE in {path}")
            svc.add_evidence(facts.evidence(path, "dockerfile_expose", line))
        cmd = re.findall(r"^\s*(CMD|ENTRYPOINT)\s+(.+)$", text, re.M | re.I)
        if cmd:
            command = redact(cmd[-1][1].strip())
            facts.entry(path, command, 0.9, "dockerfile_cmd")
            svc.entry_command = svc.entry_command or command[:255]
            port = re.search(
                r"(?:--port|-p|--bind\s+[\d.]*:|-b\s+[\d.]*:)[ =]?['\"]?(\d{2,5})", command
            )
            if port:
                svc.set_port(int(port.group(1)), 0.85, f"CMD in {path}")
        check = re.search(r"^[ \t]*HEALTHCHECK\s(?:.*\\\r?\n)*.*", text, re.M | re.I)
        if check:
            said = _probed_path(check.group(0))
            route = HEALTH_ROUTE.search(text) or re.search(r"(/[\w/-]*health[\w/-]*)", text)
            svc.health = svc.health or said or (route.group(1) if route else None)
        if svc.service_type is None and exposed:
            svc.service_type = ServiceType.API
        # no EXPOSE and no known framework: server or worker is ambiguous -> asked in assemble


def _probed_path(command: str) -> str | None:
    """What a health check asks over HTTP, or None when it does something else."""
    asked = PROBED.search(command[:2000])
    return (asked.group(1) or "/")[:255] if asked else None


# ───────────────────────── Compose ─────────────────────────
def _compose_ports(value: Any) -> list[int]:
    ports: list[int] = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict) and str(item.get("target", "")).isdigit():
            ports.append(int(item["target"]))
            continue
        text = str(item).split("/")[0]
        container = text.rsplit(":", 1)[-1]
        if container.split("-")[0].isdigit():
            ports.append(int(container.split("-")[0]))
    return ports


def _environment_keys(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [str(k) for k in value]
    if isinstance(value, list):
        return [str(v).split("=", 1)[0] for v in value]
    return []


class _ComposeLoader(yaml.SafeLoader):
    """safe_load plus Compose's custom tags (!reset, !override): tagged nodes load as plain
    values. Nothing is constructed beyond scalars, lists and dicts."""


def _tagged(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_scalar(node)  # type: ignore[arg-type]


_ComposeLoader.add_multi_constructor("!", _tagged)


def _compose_root(facts: Facts, base: str, name: str, build: Any) -> str | None:
    """Directory a compose service builds. A shared Dockerfile built from the repository root
    with a build arg naming the service (common in monorepos) maps to that service's folder."""
    context = (
        build
        if isinstance(build, str)
        else build.get("context", ".")
        if isinstance(build, dict)
        else "."
    )
    root = posixpath.normpath(posixpath.join(base, str(context)))
    if root.startswith(".."):
        return None
    if root != "." or not isinstance(build, dict):
        return root
    hints = {name.lower()}
    args = build.get("args")
    values = (
        args.values() if isinstance(args, dict) else [str(a).split("=", 1)[-1] for a in args or []]
    )
    hints.update(str(v).lower() for v in values if v)
    for candidate in facts.services:
        if candidate != "." and posixpath.basename(candidate).lower() in hints:
            return candidate
    return root


# Commands for a developer's machine, not for a running environment.
DEVELOPMENT_COMMAND = re.compile(
    r"--reload|runserver|\b(npm|pnpm|yarn|bun)\s+(run\s+)?(dev|test|watch)\b|\bpytest\b|\btail -f\b"
    r"|\bsleep\b"
)


def _process(facts: Facts, root: str, name: str, command: str, ev: Evidence) -> None:
    known = any(p.name == name and p.root == root for p in facts.processes)
    if command and not known and len(command) <= 255 and not DEVELOPMENT_COMMAND.search(command):
        facts.processes.append(Process(name[:63], root, redact(command), ev))


def _compose_processes(facts: Facts, builds: dict[str, list[tuple[str, Any, Evidence]]]) -> None:
    """Compose often runs one image several times: the server, and workers with a command. A
    service without ports beside others that have some works in the background."""
    published = {
        root
        for root, entries in builds.items()
        if any(spec.get("ports") or spec.get("expose") for _, spec, _ in entries)
    }
    for root in builds.keys() - published if published else ():
        svc = facts.services.get(root)
        if svc is not None and svc.service_type is None and svc.port is None:
            svc.service_type = ServiceType.WORKER
            svc.assumed_worker = builds[root][0][2].file_path
    for root, entries in builds.items():
        if len(entries) < 2 or root not in facts.services:
            continue
        server = next((e for e in entries if e[1].get("ports")), None) or next(
            (e for e in entries if not e[1].get("command")), entries[0]
        )
        svc = facts.services[root]
        if svc.name in {name for name, _, _ in entries}:
            svc.name = server[0][:255]
        svc.compose_name = server[0][:255]
        for name, spec, ev in entries:
            if name != server[0]:
                command = spec.get("command") or ""
                text = shlex.join(map(str, command)) if isinstance(command, list) else str(command)
                _process(facts, root, name, " ".join(text.split()), ev)


def detect_compose(facts: Facts) -> None:
    for path in facts.snapshot.of_kind(Kind.COMPOSE):
        builds: dict[str, list[tuple[str, Any, Evidence]]] = {}
        text = facts.snapshot.files[path]
        facts.config(path, "compose", "compose")
        try:
            data = yaml.load(text, Loader=_ComposeLoader)  # noqa: S506 - SafeLoader subclass
        except yaml.YAMLError:
            facts.finding(
                "INVALID_COMPOSE_FILE",
                Severity.WARNING,
                f"{path} is not valid YAML; it was ignored.",
                evidence=[facts.evidence(path, "compose")],
            )
            continue
        services = data.get("services") if isinstance(data, dict) else None
        if not isinstance(services, dict):
            continue
        base = directory_of(path)
        for name, spec in services.items():
            if not isinstance(spec, dict):
                continue
            line = line_of(text, text.find(f"{name}:"))
            ev = facts.evidence(path, "compose_service", line)
            for key in _environment_keys(spec.get("environment")):
                facts.env(key, path)
            build = spec.get("build")
            image = str(spec.get("image") or "").lower()
            if build:
                dockerfile_ref = build.get("dockerfile") if isinstance(build, dict) else None
                if dockerfile_ref and is_tooling_dockerfile(str(dockerfile_ref)):
                    continue  # test or developer-tool image, not the application
                root = _compose_root(facts, base, str(name), build)
                if root is None:
                    continue
                if root == "." and dockerfile_ref and "/" in str(dockerfile_ref):
                    root = posixpath.dirname(
                        posixpath.normpath(posixpath.join(base, str(dockerfile_ref)))
                    )
                context = build if isinstance(build, str) else build.get("context", ".")
                context_dir = posixpath.normpath(posixpath.join(base, str(context)))
                dockerfile = posixpath.normpath(
                    posixpath.join(context_dir, str(dockerfile_ref or "Dockerfile"))
                )
                if facts.snapshot.exists(dockerfile) and root not in facts.services:
                    # The Dockerfile detector already judged this image (tooling or a data
                    # store such as FROM postgres); compose does not turn it into a service.
                    continue
                if facts.snapshot.exists(dockerfile) and root != ".":
                    target = facts.services[root]
                    target.dockerfile = target.dockerfile or dockerfile
                    if target.dockerfile == dockerfile and directory_of(dockerfile) != context_dir:
                        target.build_context = context_dir
                    if context_dir == ".":  # one root Dockerfile built once per service
                        facts.shared_dockerfiles.add(dockerfile)
                svc = facts.service(root or ".", default_name=str(name))
                builds.setdefault(svc.root, []).append((str(name), spec, ev))
                svc.compose_name = str(name)[:255]
                if svc.name in {facts.repo_name, posixpath.basename(svc.root)}:
                    svc.name = str(name)[:255]
                svc.add_evidence(ev)
                svc.confidence = max(svc.confidence, 0.8)
                builds_other = (
                    dockerfile_ref is not None
                    and svc.dockerfile is not None
                    and posixpath.basename(str(dockerfile_ref))
                    != posixpath.basename(svc.dockerfile)
                )
                for port in _compose_ports(spec.get("ports") or spec.get("expose")):
                    if not builds_other:
                        svc.set_port(port, 0.8, f"ports in {path}")
                    break
                probe = spec.get("healthcheck")
                if isinstance(probe, dict) and not builds_other:
                    test = probe.get("test")
                    words = test if isinstance(test, list) else [test]
                    if said := _probed_path(" ".join(str(word) for word in words)):
                        svc.health = said
                        svc.add_evidence(facts.evidence(path, "health_route", line))
                if isinstance(build, dict) and build.get("dockerfile"):
                    svc.dockerfile = svc.dockerfile or posixpath.normpath(
                        posixpath.join(root, str(build["dockerfile"]))
                    )
                continue
            if any(tool in image for tool in DEV_TOOL_IMAGES):
                continue
            for fragment, engine in IMAGE_STORES.items():
                if fragment in image:
                    facts.data_store(engine, f"image {image[:80]} in {path}", 0.95, ev)
                    facts.compose_stores[str(name)] = engine
                    break
            else:
                if image:
                    facts.finding(
                        "PREBUILT_IMAGE_SERVICE",
                        Severity.INFO,
                        f"Compose service '{name}' runs the prebuilt image {image[:80]}; it is "
                        "listed as a dependency, not a service CloudPilot builds.",
                        evidence=[ev],
                    )
        _compose_processes(facts, builds)


def detect_k8s_images(facts: Facts) -> None:
    for path in facts.snapshot.of_kind(Kind.K8S):
        text = facts.snapshot.files[path]
        for m in re.finditer(r"^\s*image:\s*[\"']?([\w./:@-]+)", text, re.M):
            image = m.group(1).lower()
            if any(tool in image for tool in DEV_TOOL_IMAGES):
                continue
            for fragment, engine in IMAGE_STORES.items():
                if image.startswith(fragment) or f"/{fragment}" in image:
                    ev = facts.evidence(path, "k8s_image", line_of(text, m.start()))
                    facts.data_store(engine, f"image {image[:80]} in {path}", 0.85, ev)
                    break


# ───────────────────────── environment variables ─────────────────────────
def detect_env(facts: Facts) -> None:
    snap = facts.snapshot
    for path in snap.of_kind(Kind.ENV_EXAMPLE, Kind.ENV_FILE):
        facts.config(path, "env_example", "env_file")
        owner = _service_for(facts, path, create=False)
        for number, raw in enumerate(snap.files[path].splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.removeprefix("export ").partition("=")
            key, value = key.strip(), value.strip().strip("\"'")
            facts.env(key, path)
            # PORT=3001 (or APP_PORT=…) in a service's own env example is a strong port signal
            if (
                key in APP_PORT_KEYS
                and value.isdigit()
                and owner is not None
                and owner.root == directory_of(path)
            ):
                owner.set_port(int(value), 0.75, f"PORT in {path}")
                owner.add_evidence(facts.evidence(path, "env_example_port", number))
    scanned = snap.of_kind(Kind.SOURCE, Kind.ENTRY, Kind.APP_CONFIG, Kind.DOCKERFILE)
    for path in scanned:
        text = snap.files[path]
        for pattern in ENV_REFS:
            for name in pattern.findall(text):
                facts.env(name, path)


# ───────────────────────── ports, health routes, app config ─────────────────────────
READS_ENVIRONMENT = re.compile(r"env|\$\{", re.I)


def detect_compose_hosts(facts: Facts) -> None:
    """Code that connects to "db" or "redis" by the name it has in docker compose. That name exists
    nowhere else, so the application would start and then fail to reach its data."""
    names = [n for n, e in facts.compose_stores.items() if e in facts.data_stores]
    if not names:
        return
    any_name = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    host = re.compile(
        rf"""(?:\bhost["']?\s*[=:]\s*["']|(?:Server|Host|Data\ Source)=|://(?:[^/"'\s]*@)?|"""
        rf"""\b(?:connect|Open\w*)\(["'])({any_name})(?=[:/"';,])""",
        re.I,
    )
    for path in facts.snapshot.of_kind(Kind.SOURCE, Kind.ENTRY, Kind.APP_CONFIG):
        if in_non_service_dir(path):
            continue
        for number, line in enumerate(facts.snapshot.files[path].splitlines(), start=1):
            found = host.search(line) if len(line) < 1000 else None
            if found and not READS_ENVIRONMENT.search(line):
                variable = (
                    "REDIS_URL"
                    if facts.compose_stores[found.group(1)] == "redis"
                    else ("DATABASE_URL")
                )
                facts.finding(
                    "HARDCODED_HOST",
                    Severity.WARNING,
                    f"{path} connects to '{found.group(1)}', a name that exists only in docker "
                    "compose. The application would not find its data on AWS.",
                    evidence=[facts.evidence(path, "compose_host", number)],
                    action=f"Read the address from {variable} and keep "
                    f"'{found.group(1)}' as the default for development.",
                )
                break


# '/api/orders', "/api", 'api/' (Django) in the code of a server.
API_ROUTE = re.compile(r"""["'`]/?api(/[^"'`\n]*)?["'`]""")


def detect_code_signals(facts: Facts) -> None:
    snap = facts.snapshot
    for path in snap.of_kind(Kind.SOURCE, Kind.ENTRY, Kind.PLATFORM, Kind.APP_CONFIG):
        text = snap.files[path]
        for pattern, engine in DB_URL_SIGNALS if not in_non_service_dir(path) else []:
            m = pattern.search(text)
            if m:
                ev = facts.evidence(path, "database_url", line_of(text, m.start()))
                facts.data_store(engine, f"database configuration in {path}", 0.85, ev)
        svc = _service_for(facts, path, create=False)
        if svc is None:
            continue
        if path.endswith("schema.prisma"):
            provider = re.search(
                r'provider\s*=\s*"(postgresql|mysql|mongodb|sqlite|cockroachdb)"', text
            )
            if provider:
                engine = {"cockroachdb": "postgresql"}.get(provider.group(1), provider.group(1))
                facts.data_store(
                    engine,
                    f"Prisma datasource in {path}",
                    0.95,
                    facts.evidence(path, "prisma_schema"),
                )
            continue
        name = path.rsplit("/", 1)[-1]
        if name.startswith("application.") or name.startswith("bootstrap."):
            port = re.search(r"server\.port\s*[=:]\s*(\d{2,5})", text) or re.search(
                r"^server:[ \t]*\r?\n(?:[ \t]+[^\n]*\n)*?"
                r"[ \t]+port:[ \t]*\$?\{?(?:[A-Z_]+:)?(\d{2,5})",
                text,
                re.M,
            )
            if port:
                svc.set_port(int(port.group(1)), 0.9, f"server.port in {path}")
                svc.add_evidence(facts.evidence(path, "spring_config", line_of(text, port.start())))
            continue
        if name == "Procfile":
            web = re.search(r"^web:\s*(.+)$", text, re.M)
            if web:
                web_cmd = redact(web.group(1).strip())
                facts.entry(path, web_cmd, 0.9, "procfile")
                svc.entry_command = svc.entry_command or web_cmd[:255]
            for other in re.finditer(r"^([A-Za-z][\w-]*):[ \t]*(\S.*)$", text, re.M):
                if other.group(1) not in {"web", "release"}:
                    ev = facts.evidence(path, "procfile", line_of(text, other.start()))
                    _process(facts, svc.root, other.group(1), other.group(2).strip(), ev)
            continue
        if API_ROUTE.search(text):
            svc.serves_api_path = True
        for pattern in PORT_IN_CODE:
            m = pattern.search(text)
            if m and 80 <= int(m.group(1)) < 65536:
                svc.set_port(int(m.group(1)), 0.7, f"listen call in {path}")
                svc.add_evidence(facts.evidence(path, "port_in_code", line_of(text, m.start())))
                break
        route = HEALTH_ROUTE.search(text)
        nest = NEST_HEALTH.search(text)
        if svc.health is None and (route or nest):
            if route:
                svc.health = route.group(1)
                where = route.start()
            else:
                assert nest is not None  # noqa: S101 - one of the two matched
                svc.health = "/" + nest.group(1)
                where = nest.start()
            svc.add_evidence(facts.evidence(path, "health_route", line_of(text, where)))
        if snap.kinds.get(path) is Kind.ENTRY:
            facts.entry(path, None, 0.6, "entry_file")


# ───────────────────────── static sites ─────────────────────────
STATIC_DIRS = (".", "public", "site", "www", "docs", "static")


def detect_static(facts: Facts) -> None:
    snap = facts.snapshot
    for path in sorted(snap.of_kind(Kind.STATIC_INDEX), key=lambda p: p.count("/")):
        root = directory_of(path)
        if root not in STATIC_DIRS:
            continue
        servers = [s for s in facts.services.values() if not s.static_site]
        if servers:
            return  # a server application serves its own HTML
        svc = facts.service(".", default_name=facts.repo_name)
        svc.static_site = True
        svc.service_type = ServiceType.WEB
        svc.language = svc.language or "html"
        # plain HTML/CSS/JS: there is no framework to report
        svc.framework_kind = "frontend"
        svc.confidence = max(svc.confidence, 0.85)
        svc.add_evidence(facts.evidence(path, "static_index"))
        svc.entry_command = None
        facts.entry(path, None, 0.85, "static_index")
        return


# ───────────────────────── files git keeps outside the commit ─────────────────────────
SUBMODULE_PATH = re.compile(r"^[ \t]*path[ \t]*=[ \t]*(\S.*)$", re.MULTILINE)
# on GitHub, or beside this repository (../name)
PUBLIC_SUBMODULE = re.compile(
    r"^[ \t]*url[ \t]*=[ \t]*(?:https://github\.com/|git@github\.com:|\.\./)", re.MULTILINE
)
LARGE_FILES = re.compile(r"^[ \t]*([^\s#]\S*)[ \t][^\n]*\bfilter=lfs\b", re.MULTILINE)


def detect_files_outside_the_commit(facts: Facts) -> None:
    """A build starts from the commit's archive, which has no submodules and only pointers to
    large files. CloudPilot adds the submodules it can read; for the rest the build may still
    work, so this warns before the first failed one."""
    snap = facts.snapshot
    for path in snap.of_kind(Kind.GIT):
        submodules = path == ".gitmodules"
        found = (SUBMODULE_PATH if submodules else LARGE_FILES).findall(snap.files[path])
        if not found:
            continue
        names = ", ".join(name.strip()[:60] for name in found[:3])
        if submodules and len(PUBLIC_SUBMODULE.findall(snap.files[path])) == len(found):
            facts.finding(
                "GIT_SUBMODULES",
                Severity.INFO,
                f"The build also gets the submodules, if they are public: {names}.",
                evidence=[facts.evidence(path, "git")],
            )
            continue
        facts.finding(
            "GIT_SUBMODULES" if submodules else "GIT_LARGE_FILES",
            Severity.WARNING,
            f"Some submodules are not on GitHub; the build gets the commit without them: {names}."
            if submodules
            else f"The build gets pointers in place of the files Git LFS stores: {names}.",
            evidence=[facts.evidence(path, "git")],
            action="If the application needs them, build the image in your own CI, where git can "
            "fetch them, and deploy that image.",
        )


# ───────────────────────── config files (CI, IaC, k8s, platforms) ─────────────────────────
CONFIG_KINDS: dict[Kind, ConfigKind] = {
    Kind.CI: "ci",
    Kind.TERRAFORM: "terraform",
    Kind.K8S: "k8s",
    Kind.PLATFORM: "other",
    Kind.LOCKFILE: "build",
}


def detect_config_files(facts: Facts) -> None:
    for path, kind in sorted(facts.snapshot.kinds.items()):
        mapped = CONFIG_KINDS.get(kind)
        if mapped:
            facts.config(path, mapped, f"{kind.value}_file")
