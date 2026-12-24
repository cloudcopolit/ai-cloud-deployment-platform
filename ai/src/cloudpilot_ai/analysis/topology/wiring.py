"""The addresses between the containers. In Compose a database is a name; on AWS it is a managed
service with an address and a password that nobody has seen. Here every value of an environment
becomes a text with gaps that the deployment fills."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from cloudpilot_ai.analysis.topology.raw import (
    FROM_OUTSIDE,
    GAP,
    WHOLE_GAP,
    Gaps,
    Raw,
    is_secret,
)
from cloudpilot_ai.contracts import Bucket, OpenVariable

_PORT = r"(?::(?:\d+|\$\{\w+-?\}))?"
_USER = re.compile(r"(^|_)(USER|USERNAME|USR|LOGIN|UID)$", re.I)
_PASSWORD = re.compile(r"(PASSWORD|PASSWD|PASS|PWD|AUTH|SECRET)$", re.I)
_DATABASE = re.compile(r"(^|_)(DB|DATABASE|DBNAME|DB_NAME|NAME|SCHEMA|DATABASE_NAME)$", re.I)
_ABOUT_DATA = re.compile(r"(DB|DATABASE|POSTGRES|PG|MYSQL|MARIA|SQL|TYPEORM|JDBC|DATASOURCE)", re.I)
_SQL_SCHEMES = re.compile(r"(postgres|postgresql|psql|mysql|mysql2|mariadb|postgis|pgsql)\b", re.I)
_OWN_ADDRESS = re.compile(
    r"^(CORS_\w*|\w*ORIGINS?|\w*(APP|SITE|PUBLIC|FRONTEND|WEB|BASE|EXTERNAL|SERVER|ROOT|CLIENT|HOST|"
    r"NEXTAUTH|AUTH|DOMAIN|API|CONSOLE)_(URL|URI))$"
)
_OWN_HOST = re.compile(
    r"^(\w*_)?(ALLOWED_HOSTS?|DOMAIN|DOMAIN_NAME|PUBLIC_HOST|VIRTUAL_HOST|APP_HOST)$"
)
_KEYS_OF_AWS = {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"}
_REGION = re.compile(r"^(AWS_(DEFAULT_)?REGION|S3_REGION|AWS_S3_REGION(_NAME)?|MINIO_REGION)$")
_BUCKET = re.compile(r"BUCKET(_NAME)?S?$|^BUCKET_")
_BUCKET_WORDS = re.compile(r"AWS|S3|STORAGE|BUCKETS?|NAME|MINIO")
_BUCKET_URL = re.compile(
    r"^(?=.*(S3|AWS|BUCKET|MEDIA|CDN|ASSETS?|FILES?|UPLOADS?|MINIO|STORAGE))"
    r"\w*(PUBLIC\w*_URL|CDN_URL|BASE_URL|MEDIA_URL|ASSETS?_URL|PUBLIC_ENDPOINT)$"
)


@dataclass
class Store:
    """A container of the authors that a service of Amazon replaces."""

    raw: Raw
    engine: str
    user: str = ""
    password: str = ""
    database: str = ""

    @classmethod
    def of(cls, raw: Raw, engine: str) -> Store:
        said = raw.environment

        def first(*names: str) -> str:
            return next((said[n] for n in names if said.get(n)), "")

        user = first("POSTGRES_USER", "POSTGRESQL_USERNAME", "MYSQL_USER", "MARIADB_USER")
        password = first(
            *("POSTGRES_PASSWORD", "POSTGRESQL_PASSWORD", "MYSQL_PASSWORD", "MARIADB_PASSWORD"),
            *("MYSQL_ROOT_PASSWORD", "MARIADB_ROOT_PASSWORD"),
        )
        database = first("POSTGRES_DB", "POSTGRESQL_DATABASE", "MYSQL_DATABASE", "MARIADB_DATABASE")
        return cls(raw, engine, user, password, database)


@dataclass
class Wiring:
    """Knows where each name of the network leads now."""

    databases: list[Store] = field(default_factory=list)
    caches: list[Store] = field(default_factory=list)
    buckets_of: list[Store] = field(default_factory=list)  # MinIO and its kind
    gone: set[str] = field(default_factory=set)  # names of what is left out
    names: set[str] = field(default_factory=set)  # of the containers that stay
    elsewhere: set[str] = field(default_factory=set)  # stores that somebody has already
    found_databases: dict[tuple[str, str], str] = field(default_factory=dict)
    buckets: dict[str, Bucket] = field(default_factory=dict)
    lost: dict[str, set[str]] = field(default_factory=dict)  # what is left out: variables with it
    outside: dict[int, str] = field(
        default_factory=dict
    )  # port of a developer's machine: who answers
    store_names: dict[str, str] = field(
        default_factory=dict
    )  # known to the code, not to a variable

    # ───────────── databases
    def database(self, store: Store, name: str) -> str:
        """The name of a logical database, its own even where two servers had one of that name."""
        name = name.strip("/") or store.database or "app"
        if GAP.search(name) or not re.fullmatch(r"[\w-]{1,60}", name):
            name = "app"
        key = (store.raw.name, name)
        if key not in self.found_databases:
            taken = set(self.found_databases.values())
            new = (
                name
                if name not in taken
                else f"{re.sub(r'[^a-z0-9]+', '_', store.raw.name.lower())}_{name}"
            )
            self.found_databases[key] = new[:60]
        return self.found_databases[key]

    def _to_database(self, text: str, store: Store) -> str:
        host = _host(store.raw)
        login = "{{DB_USER}}:{{DB_PASSWORD}}@"

        def url(match: re.Match[str]) -> str:
            scheme, who, rest = match["scheme"], match["who"], match["rest"]
            sql = bool(_SQL_SCHEMES.match(scheme.removeprefix("jdbc:")))
            jdbc = scheme.startswith("jdbc:")
            name = self.database(store, rest.strip("/")) if sql else rest.strip("/")
            put = login if who or (sql and not jdbc) else ""
            return f"{scheme}://{put}{{{{DB_HOST}}}}:{{{{DB_PORT}}}}/{name}"

        new = re.sub(
            rf"(?P<scheme>(?:jdbc:)?[a-z][a-z0-9+.]*)://(?P<who>[^/@\s\"']*@)?{host}{_PORT}(?P<rest>/[^?\s\"',;&]*)?",
            lambda m: url(m) if m["rest"] is not None else url_without(m, store, self, login),
            text,
        )
        # Go's driver for MySQL: user:password@tcp(host:3306)/name
        new = re.sub(
            rf"[^\s:@/]*:[^\s@/]*@tcp\({host}{_PORT}\)/([\w-]*)",
            lambda m: (
                "{{DB_USER}}:{{DB_PASSWORD}}@tcp({{DB_HOST}}:{{DB_PORT}})/"
                + self.database(store, m[1])
            ),
            new,
        )
        if re.search(rf"(?i)\b(host|server|data source|addr|address)\s*=\s*{host}", new):
            new = self._key_values(new, store, host)
        return re.sub(rf"(?<![\w.@/-]){host}(?P<port>{_PORT})(?![\w.-]|://)", _address("DB"), new)

    def _key_values(self, text: str, store: Store, host: str) -> str:
        """``Host=db;Username=app;Database=shop`` and ``host=db user=app dbname=shop``."""
        stop = r"[^;\s]*"
        text = re.sub(
            rf"(?i)\b(host|server|data source|addr|address)(\s*=\s*){host}{_PORT}",
            r"\1\2{{DB_HOST}}",
            text,
        )
        text = re.sub(
            rf"(?i)\b(user ?name|user ?id|user|uid)(\s*=\s*){stop}", r"\1\2{{DB_USER}}", text
        )
        text = re.sub(rf"(?i)\b(password|pwd)(\s*=\s*){stop}", r"\1\2{{DB_PASSWORD}}", text)
        return re.sub(
            rf"(?i)\b(dbname|database|initial catalog)(\s*=\s*)({stop})",
            lambda m: f"{m[1]}{m[2]}{self.database(store, m[3])}",
            text,
        )

    # ───────────── one environment
    def rewrite(self, raw: Raw, gaps: Gaps) -> dict[str, str]:
        new: dict[str, str] = {}
        for name, text in raw.environment.items():
            value = self._value(name, text)
            if value is not None:
                new[name] = _known_credentials(name, value, gaps)
        self._siblings(raw, new)
        if any(n.startswith("OTEL_EXPORTER_OTLP") and self._gone_in(v) for n, v in new.items()):
            # the one name every OpenTelemetry library knows; otherwise it looks for its collector
            # for ever and fills the log with that
            new.setdefault("OTEL_SDK_DISABLED", "true")
        everything = "\n".join(new.values())
        for stores, kind, mark in (
            (self.databases, "database", "{{DB_"),
            (self.caches, "cache", "{{REDIS_"),
        ):
            for store in stores:
                if store.raw.name in raw.after and mark not in everything:
                    self.store_names[store.raw.name] = kind  # no variable says where it is
        return new

    def _gone_in(self, text: str) -> list[str]:
        return [
            lost
            for lost in self.gone - self.elsewhere
            if re.search(rf"(?<![\w.-]){re.escape(lost)}(?=[:/]|$)", text)
        ]

    def _value(self, name: str, text: str) -> str | None:
        if name in _KEYS_OF_AWS:
            return None  # the task's own role is asked instead
        if _REGION.match(name):
            return "{{REGION}}"
        for store in self.databases:
            text = self._to_database(text, store)
        for store in self.caches:
            host = _host(store.raw)
            text = re.sub(
                rf"rediss?://(?:[^/@\s]*@)?{host}{_PORT}",
                "redis://{{REDIS_HOST}}:{{REDIS_PORT}}",
                text,
            )
            text = re.sub(
                rf"(?<![\w.@/-]){host}(?P<port>{_PORT})(?![\w.-]|://)", _address("REDIS"), text
            )
        for store in self.buckets_of:
            host = _host(store.raw)
            text = re.sub(rf"https?://{host}{_PORT}", "https://s3.{{REGION}}.amazonaws.com", text)
            text = re.sub(
                rf"(?<![\w.@/-]){host}{_PORT}(?![\w.-]|://)", "s3.{{REGION}}.amazonaws.com", text
            )
        for own in self.elsewhere:
            if re.search(rf"(?<![\w.-]){re.escape(own)}(?=[:/,]|$)", text):
                return f"${{{name}}}"
        for lost in self._gone_in(text):
            # the value stays: a client that finds nobody goes on without
            self.lost.setdefault(lost, set()).add(name)
        text = self._from_localhost(name, text)
        if _BUCKET.search(name) and (
            not text or WHOLE_GAP.fullmatch(text) or re.fullmatch(r"[\w.-]+", text)
        ):
            if not text or re.fullmatch(r"\$\{\w+-\}", text):
                return text
            return f"{{{{BUCKET_{self._bucket(name)}}}}}"
        if _BUCKET_URL.match(name) and WHOLE_GAP.fullmatch(text) and not text.endswith("-}"):
            key = self._bucket_of_url(name)
            if key:
                return f"{{{{BUCKET_{key}_URL}}}}"
        if (gap := WHOLE_GAP.fullmatch(text)) and not gap[2]:
            if _OWN_ADDRESS.match(name) and not is_secret(name):
                return "{{APP_URL}}"
            if _OWN_HOST.match(name):
                return "{{APP_HOST}}"
        return text

    def _from_localhost(self, name: str, text: str) -> str:
        """What a developer opens at localhost:8080 has the address of the application on AWS."""

        def one(match: re.Match[str]) -> str:
            who = self.outside.get(int(match["port"] or 80))
            return f"{{{{URL_OF:{who}}}}}" if who else match[0]

        text = re.sub(r"https?://(?:localhost|127\.0\.0\.1)(?::(?P<port>\d+))?(?![\w.])", one, text)
        if "localhost" not in text and "127.0.0.1" not in text:
            return text
        if re.search(r"ALLOWED_HOSTS?$", name):
            return f"{text},{{{{APP_HOST}}}}"
        if re.search(r"(ORIGINS?|CORS\w*)$", name) and "://" in text:
            return f"{text},{{{{APP_URL}}}}"
        return text

    def _bucket(self, variable: str) -> str:
        words = [w for w in _BUCKET_WORDS.sub("", variable).split("_") if w]
        name = "-".join(words).lower()[:20].strip("-") or "files"
        self.buckets.setdefault(name, Bucket(name=name))
        return name.upper().replace("-", "_")

    def _bucket_of_url(self, variable: str) -> str | None:
        """The bucket whose files visitors read at this address."""
        if not self.buckets:
            return None
        open_one = next(
            (b for b in self.buckets if b in {"files", "media", "public", "uploads", "assets"}),
            None,
        )
        name = open_one or next(iter(self.buckets))
        self.buckets[name] = Bucket(name=name, public=True)
        return name.upper().replace("-", "_")

    def _siblings(self, raw: Raw, new: dict[str, str]) -> None:
        """DB_USER, DB_PASSWORD and DB_NAME say nothing by themselves; DB_HOST beside them does."""
        for store in self.databases:
            hosts = [
                n for n, v in raw.environment.items() if re.fullmatch(_host(store.raw) + _PORT, v)
            ]
            if not hosts and store.raw.name in raw.after:
                hosts = [""]  # the code knows the name itself; the login still comes from variables
            for host in hosts:
                prefix = re.sub(r"(HOSTNAME|HOST|ADDRESS|ADDR|SERVER|ENDPOINT|URL)$", "", host)
                for name in list(new):
                    near = bool(prefix) and name.startswith(prefix)
                    if not near and not _ABOUT_DATA.search(name):
                        continue
                    before = raw.environment[name]
                    if _USER.search(name) and before and (near or before == store.user):
                        new[name] = "{{DB_USER}}"
                    elif _PASSWORD.search(name) and before and (near or before == store.password):
                        new[name] = "{{DB_PASSWORD}}"
                    elif _DATABASE.search(name) and before and (near or before == store.database):
                        new[name] = self.database(store, before)
        for store in self.caches:
            hosts = [
                n for n, v in raw.environment.items() if re.fullmatch(_host(store.raw) + _PORT, v)
            ]
            for host in hosts:
                prefix = re.sub(r"(HOSTNAME|HOST|ADDRESS|ADDR|SERVER|ENDPOINT|URL)$", "", host)
                for name in list(new):
                    if (
                        name.startswith(prefix)
                        and prefix
                        and (_PASSWORD.search(name) or _USER.search(name))
                    ):
                        new[name] = (
                            ""  # the network lets nobody else in, and a password would be refused
                        )


def url_without(match: re.Match[str], store: Store, wiring: Wiring, login: str) -> str:
    """An address of a database without the name of one: the server's own is meant."""
    scheme = match["scheme"]
    if not _SQL_SCHEMES.match(scheme.removeprefix("jdbc:")):
        return f"{scheme}://{{{{DB_HOST}}}}:{{{{DB_PORT}}}}"
    put = "" if scheme.startswith("jdbc:") else login
    return f"{scheme}://{put}{{{{DB_HOST}}}}:{{{{DB_PORT}}}}/{wiring.database(store, '')}"


def _host(raw: Raw) -> str:
    names = "|".join(re.escape(n) for n in sorted(raw.names, key=len, reverse=True))
    return rf"(?:{names})(?:\.[\w-]+(?:\.svc(?:\.cluster\.local)?)?(?=[:/\s]|$))?"


def _address(kind: str) -> str:
    def put(match: re.Match[str]) -> str:
        return f"{{{{{kind}_HOST}}}}" + (f":{{{{{kind}_PORT}}}}" if match["port"] else "")

    return put  # type: ignore[return-value]


_LOGIN = re.compile(r"(?P<before>\w[\w+.]*://(?P<user>[^:/@\s]*):)(?P<password>[^/@\s{$][^/@\s]*)@")


def _known_credentials(name: str, text: str, gaps: Gaps) -> str:
    """A password inside an address. The report holds none: it becomes the variable that the store's
    own container reads, or the whole address becomes one that a person sets."""

    def one(match: re.Match[str]) -> str:
        password = match["password"]
        if password in gaps.literal:
            return f"{match['before']}${{{gaps.literal[password]}}}@"
        if password == match["user"]:
            return match[0]  # guest:guest, which every manual names
        raise LookupError

    try:
        return _LOGIN.sub(one, text)
    except LookupError:
        gaps.with_default.add(name)
        return f"${{{name}}}"


# ───────────────────────── what a person still has to say ─────────────────────────
def close_gaps(
    environments: dict[str, dict[str, str]], gaps: Gaps, own_secrets: set[str]
) -> tuple[list[OpenVariable], list[str]]:
    """The open variables, and the secrets that the deployment makes up itself: those that stand
    inside a longer text, and those that only containers of the environment share.
    ``own_secrets``: gaps in the environments of data stores."""
    inside_a_text: set[str] = set()
    where: dict[str, list[str]] = {}
    empty_allowed: dict[str, bool] = {}
    for service, values in environments.items():
        for text in values.values():
            whole = WHOLE_GAP.fullmatch(text)
            for gap in GAP.finditer(text):
                if service not in where.setdefault(gap[1], []):
                    where[gap[1]].append(service)
                empty_allowed[gap[1]] = empty_allowed.get(gap[1], True) and bool(gap[2])
                if not whole and is_secret(gap[1]):
                    inside_a_text.add(gap[1])
    generated = sorted(
        n
        for n in inside_a_text | own_secrets
        if n in where and is_secret(n) and not FROM_OUTSIDE.search(n)
    )
    for values in environments.values():
        for name, text in values.items():
            for made in generated:
                text = re.sub(rf"\$\{{{made}-?\}}", f"{{{{RANDOM_{made}}}}}", text)
            values[name] = text
    variables = [
        OpenVariable(
            name=name[:255],
            secret=is_secret(name),
            required=name in gaps.demanded
            or not (empty_allowed[name] or FROM_OUTSIDE.search(name)),
            generate=is_secret(name) and not empty_allowed[name] and not FROM_OUTSIDE.search(name),
            used_by=services[:60],
        )
        for name, services in sorted(where.items())
        if name not in generated
    ]
    return variables, generated
