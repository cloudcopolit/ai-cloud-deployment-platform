"""What a Compose file or a manifest of Kubernetes says about one container, before anybody decides
what becomes of it on AWS."""

from __future__ import annotations

import copy
import posixpath
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from cloudpilot_ai.contracts import Evidence

# ${NAME}, ${NAME:-default}, ${NAME?message}, $NAME and the escaped $$
_GAP = re.compile(
    r"\$(?:(?P<escaped>\$)|(?P<plain>[A-Za-z_]\w*)|"
    r"\{(?P<name>[A-Za-z_]\w*)(?:(?P<rule>:?[-?+])(?P<rest>(?:[^{}]|\{[^{}]*\})*))?\})"
)
# a value that is one gap and nothing else
WHOLE_GAP = re.compile(r"\$\{([A-Za-z_]\w*)(-?)\}")
GAP = re.compile(r"\$\{([A-Za-z_]\w*)(-?)\}")
DOLLAR = "\ue000"  # stands for "$$" until every gap has been read

SECRET_NAME = re.compile(
    r"(SECRET|PASSWORD|PASSWD|PASSPHRASE|TOKEN|CREDENTIAL|PRIVATE_?KEY|API_?KEY|ACCESS_?KEY|"
    r"ENCRYPTION|HMAC|SALT|PEPPER|(^|_)(PASS|PWD|AUTH|KEY|DSN)$)",
    re.I,
)
# about a secret, but not one
NOT_SECRET = re.compile(
    r"(PUBLIC|_(ENABLED?|DISABLED?|EXPIR\w*|TTL|SECONDS|MINUTES|HOURS|DAYS|LIFETIME|MAX\w*|MIN\w*|"
    r"LENGTH|SIZE|URL|URI|HOST|PORT|FILE|PATH|DIR|NAME|PREFIX|HEADER|ALGORITHM|ALGO|METHOD|MODE|"
    r"TYPE|ISSUER|AUDIENCE|REGION|ENDPOINT|PROVIDER|ROUNDS|COUNT|LIMIT|USER|USERNAME|SCHEME)$|"
    r"MAX_TOKENS)",
    re.I,
)
# only the one who gives it knows it: random text is no use
FROM_OUTSIDE = re.compile(
    r"(STRIPE|PAYPAL|PAYMOB|BRAINTREE|ADYEN|OPENAI|ANTHROPIC|CLAUDE|GROQ|GEMINI|MISTRAL|COHERE|"
    r"HUGGING|AZURE|AWS|S3_|GCP|GOOGLE|FACEBOOK|TWITTER|APPLE|LINKEDIN|DISCORD|SLACK|TELEGRAM|"
    r"GITHUB|GITLAB|BITBUCKET|GITEA|SENDGRID|MAILGUN|POSTMARK|RESEND|TWILIO|VONAGE|FIREBASE|FCM|"
    r"SMTP|EMAIL|MAIL_|SENTRY|DATADOG|NEW_?RELIC|POSTHOG|MIXPANEL|CLOUDINARY|MAPBOX|MAPS|LICENSE|"
    r"OAUTH|OIDC|SAML|LDAP|CLIENT_|SES_|SNS_|DSN|UNSPLASH|ALGOLIA|AUTH0|CLERK|SUPABASE)",
    re.I,
)
# in an example: right on the machine of the person who wrote it, or for somebody to replace
_PLACEHOLDER = re.compile(
    r"(?i)localhost|127\.0\.0\.1|change[-_ ]?me|your[-_ ]|<[^>]+>|xxx|example\."
)
_NUMBER_OR_FLAG = re.compile(r"(?i)(true|false|yes|no|on|off|none|null|\d{1,7}(\.\d+)?)?")


def is_secret(name: str, value: str = "") -> bool:
    """Whether a variable holds something nobody else may know. ``value`` is only looked at here."""
    if not SECRET_NAME.search(name) or NOT_SECRET.search(name):
        return False
    return not (value and _NUMBER_OR_FLAG.fullmatch(value.strip()))


@dataclass
class Mount:
    source: str  # a path of the repository, or the name of a volume
    target: str
    kind: str  # "file" (of the repository), "volume" or "other"


@dataclass
class Raw:
    """One container."""

    name: str
    evidence: Evidence
    image: str | None = None
    context: str | None = None  # of a build; None: a ready-made image
    dockerfile: str | None = None
    target: str | None = None
    build_args: dict[str, str] = field(default_factory=dict)
    command: list[str] | None = None
    entrypoint: list[str] | None = None
    environment: dict[str, str] = field(default_factory=dict)
    accepts: set[str] = field(default_factory=set)
    ports: dict[int, int] = field(default_factory=dict)  # as the others see it: of the container
    published: bool = False
    outside: dict[int, int] = field(default_factory=dict)  # port of the machine: of the container
    health: list[str] | None = None
    health_path: str | None = None
    after: dict[str, str] = field(default_factory=dict)  # name: what it waits for
    mounts: list[Mount] = field(default_factory=list)
    memory_mb: int | None = None
    ends: bool = False  # it does its work once
    scheduled: bool = False
    aliases: set[str] = field(default_factory=set)

    @property
    def names(self) -> set[str]:
        return {self.name, *self.aliases}


class Gaps:
    """Fills ``${NAME}`` the way Compose does, and keeps open what only a person can say."""

    def __init__(
        self, values: Mapping[str, str], examples: Mapping[str, str] | None = None
    ) -> None:
        self.values = dict(values)
        # of a file for the developer's own machine: they count where nothing else says anything
        self.examples = dict(examples or {})
        self.with_default: set[str] = set()  # a secret for which the files hold a value
        # the same secret text in two places is one variable, named after the first
        self.literal: dict[str, str] = {}
        self.demanded: set[str] = set()  # ${NAME:?…}: nothing starts without it
        self._asked: list[str] = []

    def inside(self, values: Mapping[str, str]) -> Gaps:
        """For the lines of a file with variables, which may name each other."""
        inner = copy.copy(self)
        inner.values = {**values, **self.values}
        return inner

    def _replace(self, text: str, answer: Callable[[str, str, str], str], depth: int = 0) -> str:
        def one(match: re.Match[str]) -> str:
            if match["escaped"]:
                return DOLLAR
            name = match["plain"] or match["name"]
            rest = match["rest"] or ""
            if depth < 4 and "$" in rest:
                rest = self._replace(rest, answer, depth + 1)
            return answer(name, match["rule"] or "", rest)

        return _GAP.sub(one, text)

    def _value(self, name: str, answer: Callable[[str, str, str], str]) -> str | None:
        """What the files say about a variable; its text may name others, but not itself."""
        value = self.values.get(name)
        if name in self._asked:
            return None
        if value and "$" in value:
            self._asked.append(name)
            try:
                value = self._replace(value, answer)
            finally:
                self._asked.pop()
        return value

    def settled(self, text: object) -> str:
        """For what has to be known now: an image, a port, a path. Nothing stays open."""

        def answer(name: str, rule: str, rest: str) -> str:
            value = self._value(name, answer) or (rest if rule.endswith("-") else "")
            return value or self.examples.get(name, "")

        return self._replace(str(text), answer).replace(DOLLAR, "$")

    def opened(self, text: object) -> str:
        """For an environment: a secret stays a gap even when the files know a value for it."""

        def answer(name: str, rule: str, rest: str) -> str:
            value = self._value(name, answer)
            if rule.endswith("+"):
                return rest if value else ""
            if rule.endswith("?") and not value:
                self.demanded.add(name)
            known = value if value or (value == "" and not rule.startswith(":")) else None
            if known is None and rule.endswith("-"):
                known = rest
            example = self.examples.get(name, "")
            if known is None and example and not _PLACEHOLDER.search(example):
                known = self._replace(example, answer, 3) if "$" in example else example
            if known and is_secret(name, known):
                self.with_default.add(name)
                return f"${{{name}}}"
            if known:
                return known
            if known == "":
                return f"${{{name}-}}"
            return f"${{{name}}}"

        return self._replace(str(text), answer)


def closed(text: str) -> str:
    """The escaped dollars again, once every gap has been read."""
    return text.replace(DOLLAR, "$")


def inside(base: str, path: str) -> str | None:
    """A path of the repository, or None when it lies outside of it."""
    joined = posixpath.normpath(posixpath.join(base, path))
    return None if joined.startswith("..") or joined.startswith("/") else joined
