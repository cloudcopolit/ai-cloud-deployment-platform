"""Committed-secret detection and redaction (08 §6, A2.7).

Findings carry the file path, line and secret KIND. The matched value never leaves this
module: it is not logged, stored, returned or put into a prompt. `redact` is the same
pattern set, used by the LLM gateway before any text reaches a provider.
"""

from __future__ import annotations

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


def detect_secrets(facts: Facts) -> None:
    snap = facts.snapshot
    for path, text in sorted(snap.files.items()):
        kind = snap.kinds.get(path)
        if kind in {Kind.LOCKFILE, Kind.ENV_EXAMPLE}:
            continue
        is_kv = kind in {Kind.ENV_FILE, Kind.SECRET_CANDIDATE}
        for hit in find_secrets(path, text, env_file=is_kv)[:5]:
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
