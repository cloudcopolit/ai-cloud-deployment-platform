"""The Model Context Protocol on the wire, as far as a server with nothing but tools needs it
(ADR-078). It answers clients of the revision that has no handshake, and those before it that
begin with ``initialize``; neither gets a session, because nothing is remembered between requests.
Pure: a request comes in as bytes and headers, and an answer goes out."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26")
SUPPORTED = (MODERN, *LEGACY)
_META = "io.modelcontextprotocol/"
TOOLS_FRESH_MS = 3_600_000

PARSE, INVALID, NO_METHOD, BAD_PARAMS, INTERNAL = -32700, -32600, -32601, -32602, -32603
HEADERS, VERSION = -32020, -32022


@dataclass(frozen=True)
class About:
    name: str
    title: str
    version: str
    instructions: str

    def info(self) -> dict[str, str]:
        return {"name": self.name, "title": self.title, "version": self.version}


@dataclass(frozen=True)
class Answer:
    status: int
    body: dict[str, Any] | None = None
    headers: dict[str, str] = field(default_factory=dict)


class Problem(Exception):
    """The request itself is wrong. A tool that fails is an answer, not a problem."""

    def __init__(self, code: int, message: str, status: int = 400, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.data = code, message, status, data


Call = Callable[[str, dict[str, Any]], dict[str, Any]]


def answer(
    body: bytes,
    headers: Mapping[str, str],
    *,
    about: About,
    tools: list[dict[str, Any]],
    call: Call,
) -> Answer:
    """``call`` runs one tool and returns what MCP calls a result."""
    number: Any = None
    try:
        message = _message(body)
        number = message.get("id")
        if number is None:
            return Answer(202)  # something the client wanted to tell; nothing depends on it
        modern = _is_modern(message, headers)
        result = _run(message, about=about, tools=tools, call=call, modern=modern)
    except Problem as problem:
        error: dict[str, Any] = {"code": problem.code, "message": problem.message}
        if problem.data is not None:
            error["data"] = problem.data
        said: dict[str, Any] = {"jsonrpc": "2.0", "error": error}
        if number is not None:
            said["id"] = number
        return Answer(problem.status, said)
    return Answer(200, {"jsonrpc": "2.0", "id": number, "result": result})


def _message(body: bytes) -> dict[str, Any]:
    try:
        message = json.loads(body)
    except (ValueError, RecursionError):
        raise Problem(PARSE, "This is not JSON.") from None
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
        or not isinstance(message.get("params", {}), dict)
        or not isinstance(message.get("id"), str | int | None)
        or isinstance(message.get("id"), bool)
    ):
        raise Problem(INVALID, "Send one JSON-RPC 2.0 request.")
    return message


# ───────────────────────── which revision ─────────────────────────
def _is_modern(message: dict[str, Any], headers: Mapping[str, str]) -> bool:
    params = message.get("params", {})
    meta = params.get("_meta")
    said = meta.get(f"{_META}protocolVersion") if isinstance(meta, dict) else None
    header = headers.get("mcp-protocol-version")
    if said is None and (header is None or header in LEGACY):
        return False
    if said is None or header is None or said != header:
        raise Problem(HEADERS, "MCP-Protocol-Version and the version in _meta have to be the same.")
    if said != MODERN:
        data = {"supported": list(SUPPORTED), "requested": said}
        raise Problem(VERSION, "Unsupported protocol version", data=data)
    _same(headers, "mcp-method", message["method"])
    if message["method"] == "tools/call":
        _same(headers, "mcp-name", params.get("name"))
    return True


def _same(headers: Mapping[str, str], name: str, value: Any) -> None:
    """What stands between us and the client may have looked at the header only."""
    sent = headers.get(name)
    if sent is not None and sent.startswith("=?base64?") and sent.endswith("?="):
        try:
            sent = base64.b64decode(sent[9:-2], validate=True).decode()
        except (binascii.Error, ValueError):
            sent = None
    if sent is None or sent != value:
        raise Problem(HEADERS, f"Header mismatch: {name} does not match the request.")


# ───────────────────────── what it asks ─────────────────────────
def _run(
    message: dict[str, Any], *, about: About, tools: list[dict[str, Any]], call: Call, modern: bool
) -> dict[str, Any]:
    method, params = message["method"], message.get("params", {})
    if method == "tools/list":
        result: dict[str, Any] = {"tools": tools}
        kept = True
    elif method == "tools/call":
        result, kept = _call(params, tools, call), False
    elif method == "server/discover" and modern:
        result = {
            "supportedVersions": list(SUPPORTED),
            "capabilities": {"tools": {}},
            "instructions": about.instructions,
        }
        kept = True
    elif method == "initialize" and not modern:
        wanted = params.get("protocolVersion")
        return {
            "protocolVersion": wanted if wanted in LEGACY else LEGACY[0],
            "capabilities": {"tools": {}},
            "serverInfo": about.info(),
            "instructions": about.instructions,
        }
    elif method == "ping" and not modern:
        return {}
    else:
        # before the handshake went away, an unknown method was an ordinary answer
        raise Problem(NO_METHOD, "Method not found", status=404 if modern else 200)
    if modern:
        result = {"resultType": "complete", **result, "_meta": {f"{_META}serverInfo": about.info()}}
        if kept:
            result |= {"ttlMs": TOOLS_FRESH_MS, "cacheScope": "public"}
    return result


def _call(params: dict[str, Any], tools: list[dict[str, Any]], call: Call) -> dict[str, Any]:
    name, arguments = params.get("name"), params.get("arguments") or {}
    if not isinstance(name, str) or name not in {tool["name"] for tool in tools}:
        raise Problem(BAD_PARAMS, f"Unknown tool: {str(name)[:100]}", status=200)
    if not isinstance(arguments, dict):
        raise Problem(BAD_PARAMS, "The arguments have to be an object.", status=200)
    return call(name, arguments)
