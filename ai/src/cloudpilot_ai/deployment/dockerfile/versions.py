"""Version ranges as repositories write them (npm, PEP 440, Poetry, Bundler), matched against
concrete versions. Only the comparison subset those files use in practice is supported; anything
else is reported as unreadable instead of being guessed."""

from __future__ import annotations

import re

Version = tuple[int, ...]

_COMPARATOR = re.compile(
    r"(\^|~=|~>|~|>=|<=|==|!=|>|<|=)?\s*v?(\d+(?:\.(?:\d+|[xX*]))*)(?:[-+][\w.+-]+)?"
)
_WILDCARD = {"*", "x", "X", "", "latest", "lts/*", "node"}


class UnreadableRange(ValueError):
    """The text is not a version range this module understands."""


def parse(text: str) -> Version:
    numbers = re.findall(r"\d+", text.split("+")[0])
    if not numbers:
        raise UnreadableRange(text)
    return tuple(int(n) for n in numbers[:3])


def _pad(version: Version, size: int = 3) -> Version:
    return version + (0,) * (size - len(version))


def _prefix_match(candidate: Version, wanted: Version) -> bool:
    return candidate[: len(wanted)] == wanted


def _bump(version: Version, index: int) -> Version:
    return (*version[:index], version[index] + 1)


def _holds(candidate: Version, operator: str, wanted: Version) -> bool:
    full, low = _pad(candidate), _pad(wanted)
    if operator in {"", "=", "=="}:
        return _prefix_match(candidate, wanted)
    if operator == "!=":
        return not _prefix_match(candidate, wanted)
    if operator == ">=":
        return full >= low
    if operator == "<=":
        return full <= low or (len(wanted) < 3 and _prefix_match(candidate, wanted))
    if operator == ">":
        return full > low and not _prefix_match(candidate, wanted)
    if operator == "<":
        return full < low
    if operator == "^":
        index = next((i for i, part in enumerate(wanted) if part), len(wanted) - 1)
    elif operator in {"~=", "~>"}:
        index = max(0, len(wanted) - 2)
    else:  # "~"
        index = min(1, len(wanted) - 1)
    return low <= full < _pad(_bump(wanted, index))


def satisfies(version: str, constraint: str) -> bool:
    """True when a concrete version is inside a range such as ``>=3.10,<4`` or ``20.x || 22.x``."""
    candidate = parse(version)
    text = constraint.strip().strip("'\"")
    if text in _WILDCARD:
        return True
    for alternative in text.split("||"):
        alternative = re.sub(r"(\S+)\s+-\s+(\S+)", r">=\1 <=\2", alternative.strip())
        rest = _COMPARATOR.sub("", alternative)
        if re.sub(r"[\s,*]", "", rest):
            raise UnreadableRange(constraint)
        clauses = _COMPARATOR.findall(alternative)
        if not clauses and alternative.strip() not in _WILDCARD:
            raise UnreadableRange(constraint)
        if all(_holds(candidate, operator, parse(raw)) for operator, raw in clauses):
            return True
    return False
