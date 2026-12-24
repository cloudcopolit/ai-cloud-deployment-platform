"""Which variables the application reads, and which of them it cannot do without.

People have to fill in what is listed as required before a release, so a name belongs there only
when the code reads it and has no value of its own for it. Names that belong to a database's
container, to a build, to tests or to the platform are nobody's question.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from cloudpilot_ai.analysis.detect_infra import service_for
from cloudpilot_ai.analysis.facts import Facts, directory_of
from cloudpilot_ai.analysis.files import Kind

NAME = r"([A-Z][A-Z0-9_]{1,127})"
QUOTED = rf"""\(\s*["'`]{NAME}["'`]"""
APP_PORT_KEYS = frozenset({"PORT", "APP_PORT", "SERVER_PORT", "HTTP_PORT", "API_PORT", "WEB_PORT"})
# Set by the platform, the framework's own tools or a build; asking a person makes no sense.
NOT_A_QUESTION = frozenset(
    {
        *("CI", "HOME", "PATH", "PWD", "USER", "SHELL", "TERM", "HOSTNAME", "TMPDIR", "LANG", "TZ"),
        *("NODE_ENV", "DEV", "PROD", "MODE", "SSR", "BASE_URL_PATH", "FASTAPI_ENV", "FLASK_ENV"),
        *("RAILS_ENV", "RACK_ENV", "PYTHONPATH", "PYTHONUNBUFFERED", "VIRTUAL_ENV", "GOPATH"),
        *("BUILDPLATFORM", "BUILDOS", "BUILDARCH", "TARGETPLATFORM", "TARGETOS", "TARGETARCH"),
        *("NEXT_RUNTIME", "NEXT_PHASE", "VERCEL", "VERCEL_ENV", "VERCEL_URL", "NETLIFY", "DYNO"),
        *("RENDER", "FLY_APP_NAME", "K_SERVICE", "ANALYZE", "DEBUG_PRINT_LIMIT"),
    }
)
NOT_THE_APPLICATION = re.compile(
    r"(?i)(^|/)(tests?|__tests__|specs?|e2e|cypress|playwright|\.devcontainer|\.github|\.circleci|"
    r"fixtures|__mocks__|benchmarks?|docs?)/|"
    r"(^|/)(test_[^/]+|conftest\.py|[^/]+[._-](test|spec|stories)\.\w+|"
    r"(playwright|vitest|jest|cypress|karma|commitlint|eslint|prettier|renovate)[^/]*)$"
)


@dataclass(frozen=True)
class Reader:
    """One way a language reads a variable. ``own`` matches what follows the name when the code has
    a value of its own, or only looks whether the variable is there."""

    languages: frozenset[str]
    read: re.Pattern[str]
    own: re.Pattern[str]


def _reader(languages: str, read: str, own: str) -> Reader:
    return Reader(frozenset(languages.split()), re.compile(read), re.compile(own))


JS = "js jsx ts tsx mjs cjs mts cts vue svelte astro"
_JS_OWN = r"""["'`]?\]?\s*(\|\||\?\?|\?(?!\.)|[!=]==?|\)\s*(\{|&&|\?|\|\|))"""
_ARGUMENT = r"\s*,"  # a second argument is the value to take when there is none
READERS = [
    _reader("py", r"os\.environ\[\s*[\"']" + NAME + r"[\"']\s*\]", r"\s*(==|!=)"),
    _reader(
        "py",
        r"(?:environ\.get|getenv)" + QUOTED,
        r"\s*(,|\)\s*(or\b|==|!=|is\b|in\b|:|\)?\s*:))",
    ),
    # django-environ, python-decouple, Starlette
    _reader(
        "py",
        r"\b(?:env|config)(?:\.[a-z_]+)?" + QUOTED,
        r"\s*,(?:[^()]|\([^()]*\))*?\bdefault\s*=|\s*,(?!\s*[a-z_]+\s*=)",
    ),
    _reader(JS, r"process\.env\.?(?:\[\s*[\"'`])?" + NAME + r"\b", _JS_OWN),
    _reader(JS, r"import\.meta\.env\.?(?:\[\s*[\"'`])?" + NAME + r"\b", _JS_OWN),
    _reader(JS, r"(?i:config)\w*\.get(?:OrThrow)?(?:<[^>()]*>)?" + QUOTED, _ARGUMENT),
    _reader("go", r"os\.Getenv" + QUOTED, r"\)\s*(==|!=)"),
    _reader("go", r"os\.LookupEnv" + QUOTED, r""),
    _reader("java kt scala groovy", r"System\.getenv" + QUOTED, r"\)\s*(==|!=|\?:)"),
    _reader("java kt scala groovy", r"getenv\(\)\.getOrDefault" + QUOTED, r""),
    _reader("java kt scala groovy", r"\$\{" + NAME, r":"),
    _reader(
        "rb", r"ENV\[\s*[\"']" + NAME + r"[\"']\s*\]", r"\s*(\|\||\?|==|!=|\.(present|blank|nil)\?)"
    ),
    _reader("rb", r"ENV\.fetch" + QUOTED, r"\s*(,|\)\s*(\{|do\b))"),
    _reader("rb", r"ENV\.key\?" + QUOTED, r""),
    _reader("php", r"\b(?:env|getenv)" + QUOTED, r"\s*(,|\)\s*(\?:|\?\?|==|!=))"),
    _reader("php", r"\$_(?:ENV|SERVER)\[\s*[\"']" + NAME + r"[\"']\s*\]", r"\s*\?"),
    _reader("cs", r"GetEnvironmentVariable" + QUOTED, r"\)\s*(\?\?|==|!=|is\b)"),
    _reader("rs", r"\benv::var(?:_os)?" + QUOTED, r"\)\s*\.(unwrap_or|ok|is_ok|is_err|map)"),
    _reader("ex exs", r"System\.(?:get_env|fetch_env!)" + QUOTED, r"\s*(,|\)\s*(\|\||==|!=))"),
]
# "if" in front of it, or a "not": the code only wants to know whether it is there
LOOKED_AT = re.compile(r"(!|Boolean\(|cmp\.Or\(|\b(?:if|unless|elif|elsif|not)\s)\s*$")
# a value of its own that is only right on the computer of the person who wrote it
FOR_DEVELOPMENT = re.compile(r"(?i)localhost|127\.0\.0\.1|change[-_ ]?me|insecure")
# getEnv("LOG_LEVEL", "info"): nearly every project has a function like this
OWN_HELPER = re.compile(r"\b\w*[eE]nv\w*" + QUOTED + r"\s*,\s*[^)\s]")
# x := os.Getenv("X") and then a value for the case that there is none
GO_FALLBACK = re.compile(
    r'(\w+)\s*:?=\s*os\.Getenv\(\s*"' + NAME + r'"\s*\)\s*;?\s*(?:if\s+)?\1\s*==\s*""\s*\{\s*\1\s*='
)
JS_DESTRUCTURED = re.compile(r"\{([^{}]{1,2000})\}\s*=\s*process\.env\b")
SCHEMA_FIELD = re.compile(
    rf"(?m)^\s*{NAME}\s*:\s*((?:z|Joi|v)\.|(?:str|num|port|url|bool|host|email|json)\()(.*)$"
)
SCHEMA_OWN = re.compile(r"\.default\(|\.optional\(|\.nullish\(|\bdefault\s*:|\bdevDefault\s*:")
SETTINGS_CLASS = re.compile(
    r"(?m)^class\s+\w+\([^)]*\bBaseSettings\b[^)]*\)\s*:\s*\n((?:[ \t]+.*\n|[ \t]*\n)+)"
)
SETTINGS_FIELD = re.compile(r"(?m)^(?: {2,4}|\t)([A-Za-z]\w*)\s*:\s*([^=\n#]+?)\s*(?:=\s*(.+))?$")
SETTINGS_PREFIX = re.compile(r"env_prefix\s*=\s*[\"'](\w*)[\"']")
PLACEHOLDER = re.compile(r"\$\{" + NAME + r"(:[^}]*)?\}")  # Spring, and shells
PROFILE = re.compile(
    r"(^|/)src/main/resources/application-(mysql|postgres(ql)?)\.(properties|ya?ml)$"
)
# Laravel: 'key' => env('MAILGUN_SECRET') is how a setting says that it may be missing
LARAVEL_SETTINGS = re.compile(r"(^|/)config/[^/]+\.php$")
# what each request says about itself stands in $_SERVER too
OF_THE_REQUEST = re.compile(
    r"HTTPS?(_|$)|(REQUEST|SERVER|REMOTE|PHP|SCRIPT|CONTENT|REDIRECT|AUTH|DOCUMENT)_|"
    r"(ORIG_)?PATH_INFO$|PATH_TRANSLATED$|QUERY_STRING$|GATEWAY_INTERFACE$"
)
# Symfony: '%env(resolve:DATABASE_URL)%', with the default in the .env of the repository
SYMFONY = re.compile(r"%env\(((?:[a-z_]*:)*)" + NAME + r"\)%")
PLACEHOLDER_FILES = (".yml", ".yaml", ".properties", ".xml", ".conf", ".toml")


@dataclass(frozen=True)
class Reference:
    name: str
    path: str
    required: bool


def _settings(text: str) -> Iterator[tuple[str, bool]]:
    """Fields of pydantic settings: the name is the variable, whatever its case."""
    for body in SETTINGS_CLASS.findall(text):
        prefix = SETTINGS_PREFIX.search(body)
        for name, _, value in SETTINGS_FIELD.findall(body):
            if name in {"model_config", "Config"}:
                continue
            given = value.strip()
            asked = not given or (given.startswith("Field(") and _field_without_value(given))
            yield f"{prefix.group(1) if prefix else ''}{name}".upper(), asked


def _field_without_value(field: str) -> bool:
    if re.search(r"\bdefault(_factory)?\s*=", field):
        return False
    first = field.removeprefix("Field(").lstrip()
    return first.startswith(("...", ")")) or re.match(r"[a-z_]+\s*=", first) is not None


def _javascript(text: str) -> Iterator[tuple[str, bool]]:
    for names in JS_DESTRUCTURED.findall(text):
        for part in names.split(","):
            name, own, _ = part.partition("=")
            yield name.split(":")[0].strip(), not own
    if "process.env" in text or "createEnv" in text or "cleanEnv" in text:
        for name, _, rest in SCHEMA_FIELD.findall(text):
            yield name, SCHEMA_OWN.search(rest) is None


def _in_code(path: str, text: str) -> Iterator[tuple[str, bool]]:
    language = posixpath.splitext(path)[1].removeprefix(".").lower()
    for reader in READERS:
        if language not in reader.languages:
            continue
        for found in reader.read.finditer(text):
            rest = text[found.end() : found.end() + 200]
            if re.match(r"[\"'`]?\s*\]?\s*=(?![=>~])", rest):
                continue  # the program sets it itself
            before = text[max(0, found.start() - 12) : found.start()]
            looked_at = LOOKED_AT.search(before) is not None
            own = reader.own.match(rest) and not FOR_DEVELOPMENT.search(rest.split("\n", 1)[0])
            if (
                language == "php"
                and "$_" in found.group(0)
                and OF_THE_REQUEST.match(found.group(1))
            ):
                continue
            yield found.group(1), not (looked_at or own)
    for found in OWN_HELPER.finditer(text):
        rest = text[found.end() : found.end() + 200].split("\n", 1)[0]
        yield found.group(1), FOR_DEVELOPMENT.search(rest) is not None
    if language == "py":
        yield from _settings(text)
    elif language in JS.split():
        yield from _javascript(text)
    elif language == "go":
        for _, name in GO_FALLBACK.findall(text):
            yield name, False


def _in_dockerfile(text: str) -> Iterator[tuple[str, bool]]:
    """Only what the command reads when the container starts; the rest belongs to the build."""
    own = set(re.findall(rf"(?mi)^\s*(?:ARG|ENV)\s+{NAME}", text))
    for line in re.findall(r"(?mi)^\s*(?:CMD|ENTRYPOINT)\s+(.+)$", text):
        for name, default in re.findall(r"\$\{?" + NAME + r"(:?-[^}]*)?", line):
            if name not in own:
                yield name, not default


def _in_configuration(path: str, text: str) -> Iterator[tuple[str, bool]]:
    """Placeholders of Spring and others. A file for one profile is only read when somebody chose
    that profile, so nothing in it is needed by itself."""
    one_profile = re.search(r"(^|/)application-[^/]+$", path) is not None
    for name, default in PLACEHOLDER.findall(text):
        yield name, not one_profile and (not default or bool(FOR_DEVELOPMENT.search(default)))


def _laravel_needs(facts: Facts) -> set[str]:
    """Its settings name every mail service and queue that somebody may use, each with a computer
    of its own as the default. An application needs its key, its address and the stores it uses."""
    needs = {"APP_KEY", "APP_URL"}
    if {"mysql", "postgresql"} & set(facts.data_stores):
        needs |= {"DB_HOST", "DB_CONNECTION"}
    return needs | ({"REDIS_HOST"} if "redis" in facts.data_stores else set())


def _in_symfony(facts: Facts, path: str, text: str) -> Iterator[tuple[str, bool]]:
    """A default for everybody goes along with the image. One with a password, or that names the
    computer of the person who wrote it, does not."""
    names = SYMFONY.findall(text)
    if not names:
        return
    before = path.split("config/", 1)[0]
    given = dict(
        re.findall(
            r"(?m)^([A-Z]\w*)=[\"']?([^\"'\n]+)", facts.snapshot.files.get(f"{before}.env", "")
        )
    )
    for ways, name in names:
        value = given.get(name, "") or ("default" in ways and "given")
        own = value and "@" not in value and not re.search("SECRET|PASS|KEY|TOKEN", name)
        yield name, not own


def _references(facts: Facts) -> Iterator[Reference]:
    snap = facts.snapshot
    laravel = any(s.framework == "Laravel" for s in facts.services.values())
    for path in snap.of_kind(Kind.SOURCE, Kind.ENTRY, Kind.APP_CONFIG, Kind.DOCKERFILE):
        if NOT_THE_APPLICATION.search(path):
            continue
        text = snap.files[path]
        if snap.kinds[path] is Kind.DOCKERFILE:
            found: Iterable[tuple[str, bool]] = _in_dockerfile(text)
        elif path.endswith(PLACEHOLDER_FILES):
            found = (*_in_configuration(path, text), *_in_symfony(facts, path, text))
        else:
            found = _in_code(path, text)
        needed = _laravel_needs(facts) if laravel and LARAVEL_SETTINGS.search(path) else None
        for name, required in found:
            yield Reference(name, path, required and (needed is None or name in needed))


def _from_examples(facts: Facts) -> Iterator[tuple[str, str]]:
    snap = facts.snapshot
    for path in snap.of_kind(Kind.ENV_EXAMPLE, Kind.ENV_FILE):
        facts.config(path, "env_example", "env_file")
        owner = service_for(facts, path, create=False)
        for number, raw in enumerate(snap.files[path].splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.removeprefix("export ").partition("=")
            key, value = key.strip(), value.strip().strip("\"'")
            yield key, path
            # PORT=3001 (or APP_PORT=…) in a service's own env example is a strong port signal
            if (
                key in APP_PORT_KEYS
                and value.isdigit()
                and owner is not None
                and owner.root == directory_of(path)
            ):
                owner.set_port(int(value), 0.75, f"PORT in {path}")
                owner.add_evidence(facts.evidence(path, "env_example_port", number))


def _of_frameworks(facts: Facts) -> Iterator[Reference]:
    """Keys a framework reads by itself, and does not start without in production."""
    for service in facts.services.values():
        folder = "" if service.root == "." else f"{service.root}/"
        if service.framework == "Ruby on Rails":
            sealed = (
                f"{folder}config/credentials.yml.enc",
                f"{folder}config/credentials/production.yml.enc",
            )
            credentials = next((path for path in sealed if facts.snapshot.exists(path)), None)
            # the key of the credentials; the application's own key stands in them
            name = "RAILS_MASTER_KEY" if credentials else "SECRET_KEY_BASE"
            yield Reference(name, credentials or f"{folder}config/application.rb", True)
        if service.framework == "Spring Boot" and {"mysql", "postgresql"} & set(facts.data_stores):
            # Spring takes these before anything that is written in its files
            place = f"{folder}src/main/resources/application.properties"
            for name in ("URL", "USERNAME", "PASSWORD"):
                yield Reference(f"SPRING_DATASOURCE_{name}", place, True)
            profiles = [
                p for p in facts.snapshot.kinds if p.startswith(folder) and PROFILE.search(p)
            ]
            if profiles:
                yield Reference("SPRING_PROFILES_ACTIVE", min(profiles), True)
        if service.framework == "Phoenix":
            yield Reference("SECRET_KEY_BASE", f"{folder}config/runtime.exs", True)


def detect_env(facts: Facts) -> None:
    found: dict[str, Reference] = {}
    for one in (*_references(facts), *_of_frameworks(facts)):
        known = found.get(one.name)
        # a value of its own anywhere means that the code can do without
        if known is None or (known.required and not one.required):
            found[one.name] = one
    words = _words_of_the_code(facts)
    for name, path in _from_examples(facts):
        if name not in found:
            # read in a way we do not know, or only by a tool: the code decides
            found[name] = Reference(name, path, words is None or name in words)
    for name in [n for n, v in facts.env_vars.items() if n not in found]:  # from Compose
        path = facts.env_vars[name].referenced_in or ""
        found[name] = Reference(name, path, words is None or name in words)
    facts.env_vars.clear()
    settled = NOT_A_QUESTION
    if {"Laravel", "Symfony"} & {s.framework for s in facts.services.values()}:
        settled |= {"APP_ENV", "APP_DEBUG", "TEST_TOKEN", "VAR_DUMPER_SERVER"}  # by the image
    for one in found.values():
        if one.name not in settled:
            facts.env(one.name, one.path, required=one.required)


def _words_of_the_code(facts: Facts) -> set[str] | None:
    """Every name that stands in the code, or None when a part of it was not read: that part is
    taken to know each of them. Large applications have hundreds of variables and thousands of
    files, so the files are read once and not once for each variable."""
    snap = facts.snapshot
    words: set[str] = set()
    for path, kind in snap.kinds.items():
        if kind not in {Kind.SOURCE, Kind.ENTRY} or NOT_THE_APPLICATION.search(path):
            continue
        if path not in snap.files:
            return None
        words.update(re.findall(r"[A-Za-z0-9_]+", snap.files[path]))
    return words
