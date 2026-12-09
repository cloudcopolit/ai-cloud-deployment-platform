"""Pure-Python HCL2 parser for Terraform AWS/IaC files (zero external binary required)."""

from __future__ import annotations

import json
import re
from typing import Any

from cloudpilot_ai.models.cir import IaCResource

_REF_RE = re.compile(
    r"\b((?:aws_[a-z0-9_]+|random_[a-z0-9_]+|null_[a-z0-9_]+|local|var|module|data)"
    r"\.[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)\b"
)


def _strip_comments(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    escape = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "#" or text[i : i + 2] == "//":
            while i < n and text[i] != "\n":
                i += 1
        elif text[i : i + 2] == "/*":
            end = text.find("*/", i + 2)
            if end < 0:
                break
            out.append("\n" * text[i : end + 2].count("\n"))
            i = end + 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _find_matching_brace(text: str, open_idx: int) -> int:
    depth = 0
    in_str = False
    escape = False
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return n - 1


def _find_matching_bracket(text: str, open_idx: int) -> int:
    depth = 0
    in_str = False
    escape = False
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return n - 1


def _parse_value(raw: str) -> Any:
    s = raw.strip()
    if s == "true":
        return True
    if s == "false":
        return False
    if s == "null":
        return None
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        return s[1:-1]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        items: list[Any] = []
        buf: list[str] = []
        depth = 0
        in_str = False
        escape = False
        for ch in inner:
            if in_str:
                buf.append(ch)
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
                buf.append(ch)
            elif ch in "{[(":
                depth += 1
                buf.append(ch)
            elif ch in "}])":
                depth -= 1
                buf.append(ch)
            elif ch == "," and depth == 0:
                item_s = "".join(buf).strip()
                if item_s:
                    items.append(_parse_value(item_s))
                buf = []
            else:
                buf.append(ch)
        tail = "".join(buf).strip()
        if tail:
            items.append(_parse_value(tail))
        return items
    if s.startswith("{") and s.endswith("}"):
        return _parse_block(s[1:-1])
    if s.startswith("jsonencode(") and s.endswith(")"):
        inner = s[len("jsonencode(") : -1].strip()
        return _parse_value(inner)
    return s


def _parse_block(body: str) -> dict[str, Any]:
    attrs: dict[str, Any] = {}
    i = 0
    n = len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break
        # Read key or block header
        m = re.match(r'([A-Za-z0-9_.\-"]+)', body[i:])
        if not m:
            i += 1
            continue
        key = m.group(1).strip('"')
        i += len(m.group(1))
        while i < n and body[i] in " \t":
            i += 1
        if i < n and body[i] == "=":
            i += 1
            while i < n and body[i] in " \t":
                i += 1
            # Read value expression (heredoc, jsonencode(...), {}, [], quoted, or single-line)
            if body[i : i + 2] == "<<":
                nl = body.find("\n", i)
                marker = body[i + 2 : nl].strip().lstrip("-")
                end_m = re.search(rf"(?m)^\s*{re.escape(marker)}\s*$", body[nl + 1 :])
                if end_m:
                    heredoc = body[nl + 1 : nl + 1 + end_m.start()]
                    i = nl + 1 + end_m.end()
                    try:
                        attrs[key] = json.loads(heredoc)
                    except ValueError:
                        attrs[key] = heredoc.strip()
                    continue
            if i < n and body[i] == "{":
                end = _find_matching_brace(body, i)
                attrs[key] = _parse_block(body[i + 1 : end])
                i = end + 1
            elif i < n and body[i] == "[":
                end = _find_matching_bracket(body, i)
                attrs[key] = _parse_value(body[i : end + 1])
                i = end + 1
            elif body[i : i + 11] == "jsonencode(":
                depth = 0
                j = i + 10
                in_s = False
                esc = False
                while j < n:
                    c = body[j]
                    if in_s:
                        if esc:
                            esc = False
                        elif c == "\\":
                            esc = True
                        elif c == '"':
                            in_s = False
                    else:
                        if c == '"':
                            in_s = True
                        elif c == "(":
                            depth += 1
                        elif c == ")":
                            depth -= 1
                            if depth == 0:
                                break
                    j += 1
                attrs[key] = _parse_value(body[i : j + 1])
                i = j + 1
            else:
                j = i
                in_s = False
                esc = False
                pdepth = 0
                while j < n:
                    c = body[j]
                    if in_s:
                        if esc:
                            esc = False
                        elif c == "\\":
                            esc = True
                        elif c == '"':
                            in_s = False
                    else:
                        if c == '"':
                            in_s = True
                        elif c in "([":
                            pdepth += 1
                        elif c in ")]" and pdepth > 0:
                            pdepth -= 1
                        elif c in "\n," and pdepth == 0:
                            break
                    j += 1
                attrs[key] = _parse_value(body[i:j])
                i = j + 1
        else:
            # Nested block like `ingress { ... }` or `statement { ... }`
            labels: list[str] = []
            while i < n and body[i] != "{" and body[i] != "\n":
                lm = re.match(r'\s*"([^"]+)"|\s*([A-Za-z0-9_-]+)', body[i:])
                if lm:
                    labels.append(lm.group(1) or lm.group(2))
                    i += len(lm.group(0))
                else:
                    break
            while i < n and body[i] in " \t\r\n":
                i += 1
            if i < n and body[i] == "{":
                end = _find_matching_brace(body, i)
                nested = _parse_block(body[i + 1 : end])
                if labels:
                    nested["_labels"] = labels
                existing = attrs.get(key)
                if existing is None:
                    attrs[key] = [nested]
                elif isinstance(existing, list):
                    existing.append(nested)
                i = end + 1
            else:
                i += 1
    return attrs


def parse_terraform_file(path: str, text: str) -> list[IaCResource]:
    """Parse Terraform .tf files into normalized IaCResource items."""
    cleaned = _strip_comments(text)
    resources: list[IaCResource] = []
    block_re = re.compile(
        r'(?m)^\s*(resource|data|module|variable|locals|output)\b(?:\s+"([^"]+)")?(?:\s+"([^"]+)")?\s*\{'
    )
    pos = 0
    while True:
        m = block_re.search(cleaned, pos)
        if not m:
            break
        kind, arg1, arg2 = m.group(1), m.group(2), m.group(3)
        open_brace = m.end() - 1
        close_brace = _find_matching_brace(cleaned, open_brace)
        body = cleaned[open_brace + 1 : close_brace]
        line_start = cleaned.count("\n", 0, m.start()) + 1
        line_end = cleaned.count("\n", 0, close_brace) + 1
        attrs = _parse_block(body)
        refs = sorted(set(_REF_RE.findall(body)))
        depends_on = [str(d) for d in (attrs.get("depends_on") or []) if isinstance(d, str)]

        if kind == "resource" and arg1 and arg2:
            res_type, logical = arg1, arg2
            res_id = f"tf:{res_type}.{logical}"
            provider = "aws" if res_type.startswith("aws_") else "other"
            # Expand static literal for_each keys or count when present
            fe = attrs.get("for_each")
            if isinstance(fe, str) and "toset(" in fe:
                attrs["_for_each_keys"] = re.findall(r'"([^"]+)"', fe)
            elif isinstance(fe, dict):
                attrs["_for_each_keys"] = list(fe.keys())
            elif isinstance(attrs.get("count"), int) and attrs["count"] > 0:
                attrs["_count"] = attrs["count"]
        elif kind == "data" and arg1 and arg2:
            res_type, logical = f"data.{arg1}", arg2
            res_id = f"tf:data.{arg1}.{logical}"
            provider = "aws" if arg1.startswith("aws_") else "other"
        elif kind == "module" and arg1:
            res_type, logical = "module", arg1
            res_id = f"tf:module.{arg1}"
            provider = "other"
        elif kind == "variable" and arg1:
            res_type, logical = "variable", arg1
            res_id = f"tf:var.{arg1}"
            provider = "other"
        else:
            res_type, logical = kind, arg1 or "locals"
            res_id = f"tf:{kind}.{logical}"
            provider = "other"

        resources.append(
            IaCResource(
                id=res_id,
                provider=provider,  # type: ignore[arg-type]
                iac_source="terraform",
                resource_type=res_type,
                logical_name=logical,
                file_path=path,
                line_start=line_start,
                line_end=line_end,
                attributes=attrs,
                references=refs,
                depends_on=depends_on,
            )
        )
        pos = close_brace + 1
    return resources
