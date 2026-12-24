"""What CloudPilot can fill in by itself, so that nobody has to look it up or paste it.

A value may name something CloudPilot knows: ``{{DB_HOST}}``. The stack puts the real thing there
when it is known, so it stays right when a database or an address is replaced. A secret nobody
needs to know, such as the key that signs sessions, is made up and never shown.
"""

from __future__ import annotations

import base64
import re
import secrets
from collections.abc import Iterable, Set
from typing import Any, Literal

from cloudpilot_ai.automation import MANAGED_CACHES, MANAGED_DATABASES
from pydantic import BaseModel

REFERENCE = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
ADDRESS_FACTS = frozenset({"APP_URL", "APP_HOST"})
DATABASE_FACTS = frozenset({"DB_HOST", "DB_PORT", "DB_NAME", "DB_USER"})
# they stay in Secrets Manager, so they can only be a whole value and never a part of a plain one
DATABASE_SECRETS = frozenset({"DB_PASSWORD", "DATABASE_URL"})
CACHE_FACTS = frozenset({"REDIS_URL", "REDIS_HOST", "REDIS_PORT"})
KNOWN_FACTS = ADDRESS_FACTS | DATABASE_FACTS | DATABASE_SECRETS | CACHE_FACTS
JDBC = {"postgresql": "postgresql", "postgres": "postgresql", "mysql": "mysql", "mariadb": "mysql"}


class KnownValue(BaseModel):
    kind: Literal["plain", "secret"]
    value: str | None = None  # None: made up when it is saved

    @property
    def is_made_up(self) -> bool:
        return self.value is None


def problem_with(value: str) -> str | None:
    """Why a plain value cannot be used as it is."""
    inside = [name for name in REFERENCE.findall(value) if name in DATABASE_SECRETS]
    if inside and value != f"{{{{{inside[0]}}}}}":
        return (
            f"{{{{{inside[0]}}}}} is a secret, so it has to be the whole value. "
            "{{DATABASE_URL}} is the address with user and password in it."
        )
    return None


def facts_of(report: dict[str, Any]) -> frozenset[str]:
    """The names that mean something for this application."""
    engines = {d.get("engine") for d in report.get("data_stores", [])}
    facts = set(ADDRESS_FACTS)
    if engines & MANAGED_DATABASES.keys():
        facts |= DATABASE_FACTS | DATABASE_SECRETS
    if engines & MANAGED_CACHES:
        facts |= CACHE_FACTS
    return frozenset(facts)


def make_up(name: str) -> str:
    if name == "APP_KEY":  # Laravel wants exactly 32 bytes, and says so in this form
        return "base64:" + base64.b64encode(secrets.token_bytes(32)).decode()
    return secrets.token_urlsafe(48)


_DB = r"(?:DB|DATABASE|POSTGRES(?:QL)?|PG|MYSQL|MARIADB|SQL|RDS|DATASOURCE|SPRING_DATASOURCE)"
_CACHE = r"(?:REDIS|CACHE|CELERY_BROKER|CELERY_RESULT_BACKEND|BROKER)"
_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(rf"^(?:\w+_)?{_DB}_?(?:HOST|HOSTNAME|SERVER|ADDRESS|ENDPOINT)$"), "DB_HOST"),
    (re.compile(rf"^(?:\w+_)?{_DB}_?PORT$"), "DB_PORT"),
    (re.compile(rf"^(?:\w+_)?{_DB}_?(?:DB|DATABASE|NAME|DBNAME|DB_NAME)$"), "DB_NAME"),
    (re.compile(rf"^(?:\w+_)?{_DB}_?(?:USER|USERNAME)$"), "DB_USER"),
    (re.compile(rf"^(?:\w+_)?{_DB}_?(?:PASS|PASSWORD|PWD)$"), "DB_PASSWORD"),
    (re.compile(rf"^(?:\w+_)?{_DB}_?(?:URL|URI|DSN|CONNECTION_STRING)$"), "DATABASE_URL"),
    (re.compile(rf"^(?:\w+_)?{_CACHE}_?(?:URL|URI|DSN)$|^CELERY_RESULT_BACKEND$"), "REDIS_URL"),
    (re.compile(rf"^(?:\w+_)?{_CACHE}_?(?:HOST|HOSTNAME|SERVER)$"), "REDIS_HOST"),
    (re.compile(rf"^(?:\w+_)?{_CACHE}_?PORT$"), "REDIS_PORT"),
    (
        re.compile(r"^(?:\w+_)?(?:ALLOWED_HOSTS?|TRUSTED_HOSTS?|SERVER_NAME|APP_DOMAIN)$"),
        "APP_HOST",
    ),
    (
        re.compile(
            r"^(?:NEXTAUTH_URL|AUTH_URL|ORIGIN|(?:\w+_)?(?:APP|SITE|BASE|PUBLIC|FRONTEND|CLIENT|"
            r"SERVER|WEB|ROOT|EXTERNAL)_(?:URL|ORIGIN|HOST)|(?:\w+_)?CORS_(?:ALLOWED_)?ORIGINS?|"
            r"CSRF_TRUSTED_ORIGINS)$"
        ),
        "APP_URL",
    ),
]
# signs or encrypts something of the application's own; keys of other companies are not made up
_OWN_KEY = re.compile(
    r"^(?:\w+_)?(?:SECRET_KEY|SECRET_KEY_BASE|(?:JWT|SESSION|COOKIE|AUTH|NEXTAUTH|APP|TOKEN|CSRF|"
    r"REFRESH|ACCESS|SIGNING|ENCRYPTION|HASH)_(?:\w+_)?(?:SECRET|SALT)|(?:JWT|SIGNING|ENCRYPTION|"
    r"HASH)_KEY|SECRET|APP_KEY|SALT|PEPPER)$"
)
_OTHERS = re.compile(
    r"AWS|GOOGLE|GITHUB|STRIPE|TWILIO|OPENAI|CLIENT|WEBHOOK|S3|AZURE|FACEBOOK|API_"
)
_OWN_API = re.compile(r"(?:API|BACKEND|SERVER)(?:_BASE)?(?:_URL|_HOST|_ORIGIN)?$")
_BUILT_IN = re.compile(r"^(?:NEXT_PUBLIC_|VITE_|REACT_APP_|NUXT_PUBLIC_|PUBLIC_|EXPO_PUBLIC_)")


def suggest(names: Iterable[str], report: dict[str, Any]) -> dict[str, KnownValue]:
    facts = facts_of(report)
    engine = next(
        (JDBC[e] for d in report.get("data_stores", []) if (e := d.get("engine")) in JDBC), None
    )
    services = report.get("services", [])
    java = any(s.get("language") in {"java", "kotlin"} for s in services)
    laravel = any(s.get("framework") == "Laravel" for s in services)
    # the configuration of the containers says which keys any long random text will do for
    random = {
        v["name"]
        for v in (report.get("topology") or {}).get("variables", [])
        if v.get("secret") and v.get("generate")
    }
    found = {}
    for name in names:
        if name in random:
            found[name] = KnownValue(kind="secret")
        elif _BUILT_IN.match(name):
            # files for browsers are built before there is an address, and hold no secrets; the
            # API behind the same address needs none
            if len(services) > 1 and _OWN_API.search(name):
                found[name] = KnownValue(kind="plain", value="")
        elif name == "DB_CONNECTION" and engine and laravel:
            driver = {"postgresql": "pgsql"}.get(engine, engine)
            found[name] = KnownValue(kind="plain", value=driver)
        elif made := _one(name, facts, engine if java else None):
            found[name] = made
    return found


def _one(name: str, facts: Set[str], jdbc: str | None) -> KnownValue | None:
    if _OWN_KEY.match(name) and not _OTHERS.search(name):
        return KnownValue(kind="secret")
    if name == "SPRING_PROFILES_ACTIVE" and jdbc:
        return KnownValue(kind="plain", value={"postgresql": "postgres"}.get(jdbc, jdbc))
    fact = next((fact for pattern, fact in _RULES if pattern.match(name) and fact in facts), None)
    if fact is None:
        return None
    if fact == "DATABASE_URL" and jdbc:
        address = f"jdbc:{jdbc}://{{{{DB_HOST}}}}:{{{{DB_PORT}}}}/{{{{DB_NAME}}}}"
        return KnownValue(kind="plain", value=address)
    return KnownValue(kind="plain", value=f"{{{{{fact}}}}}")
