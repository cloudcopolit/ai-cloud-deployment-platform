"""Changes to a customer's code that make it ready for the cloud: small, one line at a time, and the
same every time. A person reads each before it goes anywhere. What no rule here can change safely
stays a hint in the report."""

from __future__ import annotations

import ast
import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass

LOOPBACK = "loopback"  # Finding.about of a server that listens to its own machine only
_PREFIX = {"postgresql": "DB", "mysql": "DB", "mariadb": "DB", "mongodb": "MONGO"}
_STRING = re.compile(r"""(?P<q>["'`])(?P<body>(?:\\.|(?!(?P=q)).)*)(?P=q)""")
_LOCAL = r"(?:127\.0\.0\.1|localhost)"
# who listens, by language: the place of the address in the call
_LISTENS = {
    "js": re.compile(
        rf"""\.listen\([^)]*?(?P<q>["'`]){_LOCAL}(?P=q)|\bhost:\s*(["'`]){_LOCAL}\2"""
    ),
    "py": re.compile(rf"""(?:\brun|run_app|serve)\(.*?\bhost\s*=\s*(?P<q>["']){_LOCAL}(?P=q)"""),
    "go": re.compile(rf"""(?:ListenAndServe|Listen|Run|Start)\(.*?"{_LOCAL}:\d+\""""),
}


@dataclass(frozen=True)
class Change:
    path: str
    line: int
    before: str
    after: str
    reads: str | None  # the variable it reads from now on


Reads = Callable[[str, str], str]
# word in the settings of a connection -> what follows it, beside a host
_WORDS = {
    "host": "host|hostname|server",
    "user": "user|username|uid",
    "password": "password|passwd|pass|pwd",
    "name": "database|dbname|db",
}
_WITH_A_HOST = dict.fromkeys(("user", "password", "name"), r"[^\"'$]*?")


def language_of(path: str) -> str | None:
    """How a variable is read there; None: we change nothing in such a file."""
    name, end = posixpath.basename(path), posixpath.splitext(path)[1]
    if name.startswith("application") and end in {".yml", ".yaml", ".properties"}:
        return "spring"
    known = {
        "js": {".js", ".cjs", ".mjs", ".ts", ".cts", ".mts", ".jsx", ".tsx"},
        "py": {".py"},
        "php": {".php"},
        "rb": {".rb"},
        "java": {".java"},
        "kt": {".kt"},
        "cs": {".cs"},
        "go": {".go"},
    }
    return next((language for language, ends in known.items() if end in ends), None)


def _spring(name: str, literal: str) -> str:
    return f"${{{name}:{literal}}}"


def _reads(language: str) -> Reads | None:
    """An expression: the variable, or the text that stood there."""
    return {
        "js": lambda name, literal: f"process.env.{name} || {literal}",
        "py": lambda name, literal: f'os.environ.get("{name}", {literal})',
        "php": lambda name, literal: f"(getenv('{name}') ?: {literal})",
        "rb": lambda name, literal: f'ENV.fetch("{name}", {literal})',
        "java": lambda name, literal: f'System.getenv().getOrDefault("{name}", {literal})',
        "kt": lambda name, literal: f'(System.getenv("{name}") ?: {literal})',
        "cs": lambda name, literal: f'(Environment.GetEnvironmentVariable("{name}") ?? {literal})',
    }.get(language)


def repair(path: str, text: str, about: str) -> tuple[str, list[Change]] | None:
    """The file with the change, or None when no rule fits. ``about`` is what the finding is
    about: ``loopback``, or a name of Compose and what answers there, as in ``db=postgresql``."""
    language = language_of(path)
    if language is None:
        return None
    if about == LOOPBACK:
        changed = _listen_to_all(path, text, language)
    else:
        host, _, engine = about.partition("=")
        changed = _read_the_host(path, text, language, host, _PREFIX.get(engine, engine.upper()))
    if changed is None or not _still_code(language, changed[0]):
        return None
    return changed


def listens_to_itself(path: str, text: str) -> int | None:
    """The line where a server listens on 127.0.0.1 and nothing else can be said from outside."""
    pattern = _LISTENS.get(language_of(path) or "")
    if pattern is None or not re.search(_LOCAL, text):
        return None
    for number, line in enumerate(text.splitlines(), start=1):
        if len(line) < 1000 and pattern.search(line) and not re.search("env", line, re.I):
            return number
    return None


def _listen_to_all(path: str, text: str, language: str) -> tuple[str, list[Change]] | None:
    pattern = _LISTENS.get(language)
    if pattern is None:
        return None
    lines, changes = text.splitlines(keepends=True), []
    for i, line in enumerate(lines):
        found = pattern.search(line)
        if not found:
            continue
        end = found.end()
        start = found.start()
        inside = re.sub(_LOCAL, "" if language == "go" else "0.0.0.0", line[start:end])  # noqa: S104
        lines[i] = line[:start] + inside + line[end:]
        changes.append(Change(path, i + 1, line.strip(), lines[i].strip(), None))
    return ("".join(lines), changes) if changes else None


def _read_the_host(
    path: str, text: str, language: str, host: str, prefix: str
) -> tuple[str, list[Change]] | None:
    reads = _spring if language == "spring" else _reads(language)
    if reads is None:
        return None
    lines, changes = text.splitlines(keepends=True), []
    address = re.compile(rf"://(?:[^/@]*@)?{re.escape(host)}(?=[:/]|$)", re.I)
    beside: set[int] = set()
    for i, line in enumerate(lines):
        if _leave_it(line, language):
            continue
        made, names = _whole_address(line, address, prefix, language, reads)
        if not names:
            made, names = _by_key(line, {"host": rf"{re.escape(host)}"}, prefix, language, reads)
            if names and prefix == "DB":
                beside |= _neighbours(lines, i)
        if not names:
            continue
        if language == "spring" and prefix == "DB":
            beside |= _neighbours(lines, i)
        lines[i] = made
        changes.append(Change(path, i + 1, line.strip(), made.strip(), ", ".join(names)))
    # a user or a password that stands beside the host opens nothing at the new address
    for i in sorted(beside):
        before = changes_at.before if (changes_at := _at(changes, i + 1)) else lines[i].strip()
        if not changes_at and _leave_it(lines[i], language):
            continue
        made, names = _by_key(lines[i], _WITH_A_HOST, prefix, language, reads)
        if not names:
            continue
        lines[i] = made
        named = [*([changes_at.reads] if changes_at and changes_at.reads else []), *names]
        changes = [c for c in changes if c is not changes_at]
        changes.append(Change(path, i + 1, before, made.strip(), ", ".join(named)))
    if not changes:
        return None
    changed = "".join(lines)
    if language == "py" and not re.search(r"^import os\b", text, re.M):
        changed = _with_import(changed)
    return changed, sorted(changes, key=lambda change: change.line)


def _at(changes: list[Change], line: int) -> Change | None:
    return next((change for change in changes if change.line == line), None)


def _leave_it(line: str, language: str) -> bool:
    """Too long for a person's code, a remark, or it reads a variable already."""
    return (
        len(line) > 1000 or bool(re.search(r"env|\$\{", line, re.I)) or _is_remark(line, language)
    )


def _neighbours(lines: list[str], i: int) -> set[int]:
    """The lines around one that belong to the same settings: up to an empty line, six at most."""
    found = {i}
    for step in (-1, 1):
        for distance in range(1, 7):
            at = i + step * distance
            if not 0 <= at < len(lines) or not lines[at].strip():
                break
            found.add(at)
    return found


def _whole_address(
    line: str, address: re.Pattern[str], prefix: str, language: str, reads: Reads
) -> tuple[str, list[str]]:
    """``postgres://app:app@db:5432/shop``: one variable for all of it. Spring keeps the kind of
    database in the address, so there the host and the name are read apart."""
    if language == "spring":
        found = address.search(line)
        if not found:
            return line, []
        names = [f"{prefix}_HOST"]
        start, end = found.start() + 3, found.end()
        user, at, host = line[start:end].rpartition("@")
        made = line[:start] + user + at + reads(names[0], host)
        rest = line[end:]
        name = re.match(r"((?::\d+)?/)([\w-]+)", rest)
        if name and prefix == "DB":
            names.append("DB_NAME")
            rest = name[1] + reads("DB_NAME", name[2]) + rest[name.end() :]
        return made + rest, names
    for literal in _STRING.finditer(line):
        if address.search(literal["body"]):
            variable = "DATABASE_URL" if prefix == "DB" else f"{prefix}_URL"
            made = line[: literal.start()] + reads(variable, literal[0]) + line[literal.end() :]
            return made, [variable]
    return line, []


def _by_key(
    line: str, keys: dict[str, str], prefix: str, language: str, reads: Reads
) -> tuple[str, list[str]]:
    """``host: "db"``, ``password="secret"``, ``'user' => 'app'``: the text behind a known word."""
    names: list[str] = []
    for key, wanted in keys.items():
        words = _WORDS[key]
        if language == "spring":
            pattern = rf"""(\b(?:{words})\s*[=:]\s*)()({wanted})(?=\s*$)"""
        else:
            pattern = rf"""(\b(?:{words})["']?\s*(?:=>|[=:])\s*)(["'])({wanted})\2"""
        found = re.search(pattern, line, re.I)
        if not found:
            continue
        variable = f"{prefix}_{key.upper()}"
        literal = f"{found[2]}{found[3]}{found[2]}"
        line = line[: found.end(1)] + reads(variable, literal) + line[found.end() :]
        names.append(variable)
    return line, names


def _is_remark(line: str, language: str) -> bool:
    return line.lstrip().startswith(
        "#" if language in {"py", "rb", "spring"} else ("//", "*", "/*")
    )


def _with_import(text: str) -> str:
    """``import os`` behind the docstring and the imports from the future, where Python wants it."""
    try:
        body = ast.parse(text).body
    except SyntaxError:
        return text
    after = 0
    for node in body:
        docstring = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        future = isinstance(node, ast.ImportFrom) and node.module == "__future__"
        if not docstring and not future:
            break
        after = node.end_lineno or after
    lines = text.splitlines(keepends=True)
    space = ["\n"] if after else []
    return "".join([*lines[:after], *space, "import os\n", *lines[after:]])


def _still_code(language: str, text: str) -> bool:
    if language != "py":
        return True
    try:
        ast.parse(text)
    except SyntaxError:
        return False
    return True


def as_text(changes: list[Change]) -> str:
    """For the description of a pull request."""
    return "\n".join(
        f"- `{c.path}`, line {c.line}: "
        + (
            f"reads `{c.reads}`, and keeps what stood there as the default"
            if c.reads
            else "listens on every address of the container, so the load balancer reaches it"
        )
        for c in changes
    )


__all__ = ["LOOPBACK", "Change", "as_text", "language_of", "listens_to_itself", "repair"]
