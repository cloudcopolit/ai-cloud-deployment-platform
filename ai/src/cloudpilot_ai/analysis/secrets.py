"""Committed-secret detection and redaction (08 §6, A2.7).

Findings carry the file path, line and secret KIND. The matched value never leaves this
module: it is not logged, stored, returned or put into a prompt. `redact` is the same
pattern set, used by the LLM gateway before any text reaches a provider.
"""

from __future__ import annotations

import re

from cloudpilot_ai.analysis.facts import Facts
from cloudpilot_ai.analysis.files import Kind
from cloudpilot_ai.contracts import Severity
from cloudpilot_ai.intelligence.security import (
    PATTERNS,
    PLACEHOLDER,
    REDACTED,
    SENSITIVE_KEY,
    SecretHit,
    find_secrets_hardened,
    redact_hardened,
)

__all__ = [
    "PATTERNS",
    "PLACEHOLDER",
    "REDACTED",
    "SENSITIVE_KEY",
    "SecretHit",
    "detect_secrets",
    "find_secrets",
    "redact",
]


def find_secrets(path: str, text: str, *, env_file: bool) -> list[SecretHit]:
    return find_secrets_hardened(path, text, key_value_file=env_file)


def _is_local_only(text: str, line: int) -> bool:
    """The value sits under ``development:`` or ``test:`` in a YAML file (Rails and others)."""
    for raw in reversed(text.splitlines()[: line - 1]):
        section = re.match(r"([A-Za-z_][\w-]*):", raw)  # a key without indentation
        if section:
            return section.group(1) in {"development", "dev", "test", "testing", "local"}
    return False


_ADDRESS = re.compile(r"[a-zA-Z][\w+.-]*://[^:/\s@]+:([^@\s\"']+)@([\w.-]+|\$\{?\w+)")
_CODE = (".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".kt", ".go", ".rb", ".php", ".cs", ".rs")
_TESTS = re.compile(
    r"(?i)(^|/)(tests?|__tests__|specs?|e2e|fixtures|mocks?)/|[._-](test|spec)\.\w+$|e2e"
)


def _only_on_this_machine(text: str) -> bool:
    """Every password in an address opens something without a public name: localhost, or a container
    that has a short name in Compose. Nobody else can reach it."""
    hosts = [m[2] for m in _ADDRESS.finditer(text) if not PLACEHOLDER.match(m[1])]
    return bool(hosts) and all("." not in h or h.startswith("127.") for h in hosts)


_FOR_TESTS = re.compile(
    r"(^|/)\.env\.(test|testing|ci|dist)$"
)  # Symfony keeps one in every project


def _harmless(path: str, text: str, hit: SecretHit) -> bool:
    if _FOR_TESTS.search(path):
        return True
    if hit.kind == "embedded URI password":
        return _only_on_this_machine(text)
    return hit.kind == "private key" and bool(_TESTS.search(path))


def detect_secrets(facts: Facts) -> None:
    snap = facts.snapshot
    for path, text in sorted(snap.files.items()):
        kind = snap.kinds.get(path)
        if kind in {Kind.LOCKFILE, Kind.ENV_EXAMPLE, Kind.INSTRUCTIONS}:
            continue
        # credentials.py is code about credentials
        is_kv = kind in {Kind.ENV_FILE, Kind.SECRET_CANDIDATE} and not path.endswith(_CODE)
        for hit in find_secrets(path, text, env_file=is_kv)[:5]:
            if _harmless(path, text, hit) or (
                path.endswith((".yml", ".yaml")) and _is_local_only(text, hit.line)
            ):
                facts.finding(
                    "LOCAL_SECRET_COMMITTED",
                    Severity.WARNING,
                    f"{hit.path} (line {hit.line}) holds a {hit.kind} for local development.",
                    evidence=[facts.evidence(hit.path, f"secret:{hit.kind}"[:255], hit.line)],
                    action="Make sure no deployed environment uses the same value.",
                )
                continue
            facts.finding(
                "SECRET_COMMITTED",
                Severity.BLOCKER,
                f"Possible {hit.kind} committed in {hit.path} (line {hit.line}).",
                evidence=[facts.evidence(hit.path, f"secret:{hit.kind}"[:255], hit.line)],
                action="Rotate the credential, remove it from the repository (and its history), "
                "and supply it at runtime from a secret store.",
            )
    for path, kind in snap.kinds.items():
        if kind is Kind.ENV_FILE:
            facts.finding(
                "ENV_FILE_COMMITTED",
                Severity.WARNING,
                f"{path} is committed. Environment files usually hold secrets.",
                evidence=[facts.evidence(path, "env_file")],
                action="Add it to .gitignore and commit a .env.example with names only.",
            )
        elif (
            kind is Kind.SECRET_CANDIDATE
            and path.lower().endswith((".pem", ".key"))
            and path not in snap.files
        ):
            facts.finding(
                "KEY_FILE_COMMITTED",
                Severity.WARNING,
                f"{path} looks like a key or certificate file.",
                evidence=[facts.evidence(path, "key_file_name")],
            )


def redact(text: str) -> str:
    """Remove every recognizable secret before text leaves the platform (LLM prompts)."""
    return redact_hardened(text)
