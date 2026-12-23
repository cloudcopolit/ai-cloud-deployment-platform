"""The words for what can be wrong."""

from __future__ import annotations

from typing import Literal, get_args

Kind = Literal[
    "SITE_DOWN",  # opened from outside, it does not answer
    "NOT_RUNNING",  # fewer copies than there should be, on a server
    "CPU_HIGH",
    "MEMORY_HIGH",
    "ERRORS_HIGH",  # answers with 5xx
    "STORAGE_LOW",  # the database's storage, or a server's disk
    "SERVER_SILENT",
]
KINDS: tuple[Kind, ...] = get_args(Kind)

Topic = Literal["alerts", "approvals", "failures", "releases", "billing"]
TOPICS: tuple[Topic, ...] = get_args(Topic)

_WHAT = {"site": "The application", "server": "The server"}


def _of(subject: str) -> str:
    if subject.startswith("server "):  # one of several
        return f"The {subject}"
    return _WHAT.get(subject, subject.capitalize() if subject in {"database", "cache"} else subject)


def sentence(kind: Kind, subject: str, detail: str = "") -> str:
    """One sentence that stands alone in an inbox."""
    who = _of(subject)
    text = {
        "SITE_DOWN": "The application does not answer from outside.",
        "NOT_RUNNING": f"{who} does not run, or stops again and again.",
        "CPU_HIGH": f"{who} uses nearly all of its processor.",
        "MEMORY_HIGH": f"{who} uses nearly all of its memory.",
        "ERRORS_HIGH": "The application answers many visitors with an error.",
        "STORAGE_LOW": "The disk of the server is nearly full."
        if subject == "server"
        else f"{who} has nearly no storage left.",
        "SERVER_SILENT": "The server has not been heard of. It may be off, or without internet.",
    }[kind]
    return f"{text} {detail}".strip()


def over(kind: Kind, subject: str) -> str:
    who = _of(subject)
    return {
        "SITE_DOWN": "The application answers again.",
        "NOT_RUNNING": f"{who} runs again.",
        "CPU_HIGH": f"The processor of {who} is back to normal.",
        "MEMORY_HIGH": f"The memory of {who} is back to normal.",
        "ERRORS_HIGH": "The application answers without unusual errors again.",
        "STORAGE_LOW": f"{who} has room again.",
        "SERVER_SILENT": "The server is back.",
    }[kind]
