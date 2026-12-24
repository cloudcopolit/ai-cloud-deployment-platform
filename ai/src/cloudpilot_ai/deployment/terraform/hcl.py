"""Writing HCL without gluing strings together: values are Python objects, and only this file knows
how each is spelled. Texts of a customer can therefore never become code."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
_STEP = r'(?:\.[A-Za-z_][A-Za-z0-9_-]*|\["[A-Za-z0-9_./-]+"\]|\[[0-9*]+\])'
_REFERENCE = re.compile(rf"[A-Za-z_][A-Za-z0-9_]*{_STEP}*")
_SHORT = 100  # a list or an object of texts stays on one line up to here
_ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}


@dataclass(frozen=True)
class Ref:
    """What another part of the code gives back: ``module.database.password``."""

    path: str

    def __post_init__(self) -> None:
        if not _REFERENCE.fullmatch(self.path):
            raise ValueError(f"not a reference: {self.path!r}")


@dataclass(frozen=True)
class Text:
    """A text with references in it."""

    parts: tuple[str | Ref, ...]


@dataclass(frozen=True)
class Call:
    """A function of OpenTofu."""

    function: str
    arguments: tuple[Value, ...]


Value = (
    str | int | float | bool | None | Ref | Text | Call | Sequence["Value"] | Mapping[str, "Value"]
)


@dataclass
class Block:
    type: str
    labels: tuple[str, ...] = ()
    values: dict[str, Value] = field(default_factory=dict)
    blocks: list[Block] = field(default_factory=list)
    remark: str | None = None


def text(*parts: str | Ref) -> str | Ref | Text:
    """The simplest form: a reference alone needs no quotes around it."""
    kept = tuple(part for part in parts if part != "")
    if len(kept) == 1:
        return kept[0]
    return Text(kept) if any(isinstance(part, Ref) for part in kept) else "".join(map(str, kept))


def _escaped(raw: str) -> str:
    spelled = "".join(
        _ESCAPES.get(c, c) if c.isprintable() or c in _ESCAPES else f"\\U{ord(c):08x}" for c in raw
    )
    return spelled.replace("${", "$${").replace("%{", "%%{")


def _key(name: str) -> str:
    return name if _NAME.fullmatch(name) else f'"{_escaped(name)}"'


def spell(value: Value, indent: str = "") -> str:
    match value:
        case None:
            return "null"
        case bool():
            return "true" if value else "false"
        case int() | float():
            return repr(value)
        case str():
            return f'"{_escaped(value)}"'
        case Ref():
            return value.path
        case Text():
            inside = (f"${{{p.path}}}" if isinstance(p, Ref) else _escaped(p) for p in value.parts)
            return f'"{"".join(inside)}"'
        case Call():
            return f"{value.function}({', '.join(spell(a, indent) for a in value.arguments)})"
        case Mapping():
            return _object(value, indent)
        case _:
            return _list(value, indent)


def _list(items: Sequence[Value], indent: str) -> str:
    inner = [spell(item, indent + "  ") for item in items]
    line = f"[{', '.join(inner)}]"
    if len(line) <= _SHORT and "\n" not in line:
        return line
    return "[\n" + "".join(f"{indent}  {item},\n" for item in inner) + f"{indent}]"


def _object(items: Mapping[str, Value], indent: str) -> str:
    if not items:
        return "{}"
    if len(items) <= 3 and not any(isinstance(v, Mapping) for v in items.values()):
        line = ", ".join(f"{_key(k)} = {spell(v, indent)}" for k, v in items.items())
        if len(line) <= _SHORT - 20 and "\n" not in line:
            return f"{{ {line} }}"
    return "{\n" + _lines(items, indent + "  ") + f"{indent}}}"


def _lines(items: Mapping[str, Value], indent: str) -> str:
    """``name = value`` below each other. The signs of neighbours stand in one column, and a value
    of several lines ends the neighbourhood: the form ``tofu fmt`` asks for."""
    out: list[str] = []
    group: list[tuple[str, str]] = []

    def close() -> None:
        width = max((len(name) for name, _ in group), default=0)
        out.extend(f"{indent}{name:<{width}} = {value}\n" for name, value in group)
        group.clear()

    for name, value in items.items():
        spelled = spell(value, indent)
        if "\n" in spelled:
            close()
            out.append(f"{indent}{_key(name)} = {spelled}\n")
        else:
            group.append((_key(name), spelled))
    close()
    return "".join(out)


def write(*blocks: Block, indent: str = "") -> str:
    """One file, or the inside of a block."""
    out = []
    for block in blocks:
        head = " ".join([block.type, *(f'"{_escaped(label)}"' for label in block.labels)])
        remark = "".join(f"{indent}# {line}\n" for line in (block.remark or "").splitlines())
        inside = [_lines(block.values, indent + "  ")] if block.values else []
        inside += [write(inner, indent=indent + "  ") for inner in block.blocks]
        body = "\n".join(inside)
        out.append(
            f"{remark}{indent}{head} {{\n{body}{indent}}}\n"
            if body
            else f"{remark}{indent}{head} {{}}\n"
        )
    return "\n".join(out)


def write_values(values: Mapping[str, Value]) -> str:
    """A file with values for variables."""
    return _lines(values, "")
