"""Hardened secret detection and multi-format boundary redaction (Phase 9)."""

from __future__ import annotations

import re
from dataclasses import dataclass

REDACTED = "[REDACTED]"

PATTERNS: dict[str, re.Pattern[str]] = {
    "AWS access key id": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "AWS secret access key": re.compile(
        r"(?i)aws_?secret_?access_?key[\"'\s:=]+[\"']?([A-Za-z0-9/+=]{40})\b"
    ),
    "private key": re.compile(
        r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"
    ),
    "GitHub token": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{60,255})\b"
    ),
    "Groq API key": re.compile(r"\bgsk_[A-Za-z0-9]{20,255}\b"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    "Stripe live key": re.compile(r"\b[sr]k_live_[A-Za-z0-9]{20,}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "OpenAI API key": re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}\b"),
    "Anthropic API key": re.compile(r"\bsk-ant-[A-Za-z0-9_-]{32,}\b"),
    "SendGrid API key": re.compile(r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}\b"),
    "Twilio API key": re.compile(r"\bSK[0-9a-fA-F]{32}\b"),
}

SENSITIVE_KEY = re.compile(
    r"(?i)(secret|password|passwd|pwd|token|api_?key|private_?key|credential|auth_key)"
)

PLACEHOLDER = re.compile(
    r"(?i)^(|changeme|change_me|replace[-_ ]?me.*|your[-_ ].*|xxx+|\*+|example|"
    # a gap to be filled: ${X}, {value} in a format text, (.*) in a pattern
    r"<.*>|\$?\{.*\}?|\(.*\)|"
    r"test|testing|dev|development|secret|password|postgres|root|admin|guest|localhost|none|null|"
    r"false|true|todo|dummy|sample|placeholder|default|\[redacted\])$"
)

# Matches embedded credentials in URIs like postgresql://user:secret@host:5432/db
_URI_CRED_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+:)([^@\s\"']+)@")

# Matches optional leading whitespace + optional `export`/`ENV` + optional quotes around key,
# followed by `:` or `=`, and either a quoted value (with spaces) or an unquoted token.
_ASSIGNMENT_RE = re.compile(
    r"(?m)^([ \t]*(?:(?:export|ENV)\s+)?[\"']?([\w.-]+)[\"']?)(\s*[:=]\s*)"
    r"(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[^\s#]+)"
)


@dataclass(frozen=True)
class SecretHit:
    path: str
    line: int
    kind: str


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, max(0, index)) + 1


def find_secrets_hardened(path: str, text: str, *, key_value_file: bool) -> list[SecretHit]:
    """Detect token patterns in any file and sensitive assignments in env/secret/tfvars files."""
    hits: list[SecretHit] = []
    for kind, pattern in PATTERNS.items():
        m = pattern.search(text)
        if m:
            hits.append(SecretHit(path, _line_of(text, m.start()), kind))
    uri_m = _URI_CRED_RE.search(text)
    if uri_m and not PLACEHOLDER.match(uri_m.group(2)):
        hits.append(SecretHit(path, _line_of(text, uri_m.start()), "embedded URI password"))
    if key_value_file:
        for number, raw in enumerate(text.splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith(("#", "//")) or ("=" not in line and ":" not in line):
                continue
            m = _ASSIGNMENT_RE.match(raw)
            if not m:
                continue
            key, raw_val = m.group(2), m.group(4)
            value = raw_val.strip().strip("\"'").rstrip(",")
            if SENSITIVE_KEY.search(key) and not PLACEHOLDER.match(value) and len(value) >= 8:
                hits.append(SecretHit(path, number, f"value of {key.strip()[:60]}"))
    return hits


def redact_hardened(text: str) -> str:
    """Remove every recognizable secret before text leaves the platform or enters reports."""
    out = text
    for pattern in PATTERNS.values():
        out = pattern.sub(REDACTED, out)

    def _uri_sub(m: re.Match[str]) -> str:
        if PLACEHOLDER.match(m.group(2)):
            return m.group(0)
        return f"{m.group(1)}{REDACTED}@"

    out = _URI_CRED_RE.sub(_uri_sub, out)

    def _assignment(m: re.Match[str]) -> str:
        prefix, key, sep, raw_val = m.group(1), m.group(2), m.group(3), m.group(4)
        stripped = raw_val.strip().strip("\"'").rstrip(",")
        if SENSITIVE_KEY.search(key) and not PLACEHOLDER.match(stripped):
            suffix = "," if raw_val.endswith(",") else ""
            return f"{prefix}{sep}{REDACTED}{suffix}"
        return m.group(0)

    return _ASSIGNMENT_RE.sub(_assignment, out)
