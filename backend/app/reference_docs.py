"""Reference pages written from the code: `python -m app.reference_docs <folder> [--check]`.

With --check nothing is written and stale pages fail. Hand-written pages explain; these list."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from sqlalchemy import CheckConstraint, Table
from sqlalchemy.dialects import postgresql

from app.db.base import Base
from app.main import app

NOTE = "<!-- Written by `python -m app.reference_docs`. Do not edit; change the code instead. -->\n"


def _cell(text: object) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def _body(operation: dict[str, Any]) -> str:
    content: dict[str, Any] = operation.get("requestBody", {}).get("content", {})
    references = [str(c.get("schema", {}).get("$ref", "")) for c in content.values()]
    return references[0].rsplit("/", 1)[-1] if references else ""


def endpoints() -> str:
    groups: dict[str, list[str]] = {}
    for path, methods in sorted(app.openapi()["paths"].items()):
        for method, operation in methods.items():
            about = (operation.get("description") or operation.get("summary") or "").split("\n\n")[
                0
            ]
            row = f"| {method.upper()} | `{path}` | {_body(operation)} | {_cell(about)} |"
            groups.setdefault((operation.get("tags") or ["other"])[0], []).append(row)
    lines = [NOTE, "# API endpoints", ""]
    for tag, rows in sorted(groups.items()):
        lines += [f"## {tag}", "", "| Method | Path | Body | What it does |", "|---|---|---|---|"]
        lines += [*rows, ""]
    return "\n".join(lines)


def _table(table: Table) -> list[str]:
    owner = next((m.class_ for m in Base.registry.mappers if m.local_table is table), None)
    lines = [f"## {table.name}", ""]
    about = (owner.__doc__ or "").strip() if owner else ""
    if about and not about.startswith(f"{owner.__name__ if owner else ''}("):
        lines += [_cell(about), ""]
    lines += ["| Column | Type | Null | References |", "|---|---|:-:|---|"]
    for column in table.columns:
        target = ", ".join(sorted(key.target_fullname for key in column.foreign_keys))
        name = f"**{column.name}**" if column.primary_key else column.name
        null = "yes" if column.nullable else "no"
        kind = column.type.compile(dialect=postgresql.dialect())
        lines.append(f"| {name} | {kind} | {null} | {target} |")
    rules = [
        f"- `{c.name}`: {_cell(c.sqltext)}"
        for c in sorted(table.constraints, key=lambda c: str(c.name))
        if isinstance(c, CheckConstraint)
    ]
    rules += [
        f"- `{index.name}`: unique on {', '.join(c.name for c in index.columns)}"
        for index in sorted(table.indexes, key=lambda i: str(i.name))
        if index.unique
    ]
    return [*lines, "", *rules, *([""] if rules else [])]


def schema() -> str:
    tables = sorted(Base.metadata.tables.values(), key=lambda t: t.name)
    lines = [NOTE, "# Database schema", "", f"{len(tables)} tables.", ""]
    for table in tables:
        lines += _table(table)
    return "\n".join(lines)


def main(arguments: list[str]) -> int:
    check = "--check" in arguments
    folder = Path(next(a for a in arguments if a != "--check"))
    stale = []
    for name, text in {"api-endpoints.md": endpoints(), "database-schema.md": schema()}.items():
        target = folder / name
        if check:
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                stale.append(name)
        else:
            target.write_text(text, encoding="utf-8")
    if stale:
        print(f"Stale: {', '.join(stale)}. Run scripts/dev/api-types.sh and commit the result.")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
