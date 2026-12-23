"""One protocol for every command (project_context/20, section 3).

A request names a tool and gives its arguments; the answer always has the same shape. Who may call
what is decided here, in code, before a tool runs: a language model can ask for anything and still
only gets what its tier allows. Nothing a tool returns leaves without the secret filter."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from cloudpilot_ai.analysis.secrets import redact
from cloudpilot_ai.contracts import Strict
from cloudpilot_ai.ports import RepositoryGateway

MAX_RESULT = 60_000  # characters of JSON; a larger answer has to be asked for in parts


class Tier(StrEnum):
    READ = "read"  # no side effects
    COMPUTE = "compute"  # work in CloudPilot's own sandbox
    PROPOSE = "propose"  # prepares something a person has to approve
    EXECUTE = "execute"  # changes a customer's infrastructure


# Agents and people propose; only the deploy runner executes, with an approval.
_ALLOWED: dict[str, frozenset[Tier]] = {
    "agent": frozenset({Tier.READ, Tier.COMPUTE, Tier.PROPOSE}),
    "user": frozenset({Tier.READ, Tier.COMPUTE, Tier.PROPOSE}),
    "executor": frozenset(Tier),
}


class ToolRequest(Strict):
    tool: Annotated[str, StringConstraints(pattern=r"^[a-z]+\.[a-z_]+$", max_length=64)]
    version: str = "1"
    args: dict[str, Any] = Field(default_factory=dict)
    actor: Annotated[str, StringConstraints(pattern=r"^(agent|user|executor):[\w.-]{1,64}$")]
    job_id: str | None = None
    # the approved plan, required for everything that executes
    plan_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None


class ToolError(Strict):
    code: str
    message: str
    retryable: bool = False


class ToolResponse(Strict):
    status: Literal["ok", "error", "needs_approval"]
    data: Any = None
    error: ToolError | None = None
    duration_ms: int = 0


class ToolFailure(Exception):
    """A tool's own, expected failure. The message is shown to whoever called it."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.error = ToolError(code=code, message=message[:500], retryable=retryable)


@dataclass(frozen=True)
class Context:
    """What a tool may work with. It never holds credentials."""

    repository: RepositoryGateway | None = None
    actor: str = "user:cli"
    job_id: str | None = None

    def repo(self) -> RepositoryGateway:
        if self.repository is None:
            raise ToolFailure("NO_REPOSITORY", "This command needs a repository.")
        return self.repository


@dataclass(frozen=True)
class Tool:
    name: str
    tier: Tier
    summary: str
    args: type[BaseModel]
    run: Callable[[Context, Any], Any]
    version: str = "1"

    def describe(self) -> dict[str, Any]:
        """What a model or a person needs to call the tool."""
        return {
            "name": self.name,
            "version": self.version,
            "tier": self.tier.value,
            "summary": self.summary,
            "args": self.args.model_json_schema(),
        }


@dataclass(frozen=True)
class CallRecord:
    """One line of the audit trail. Arguments are kept as a hash: they can hold customer code."""

    tool: str
    actor: str
    job_id: str | None
    args_sha256: str
    status: str
    code: str | None
    duration_ms: int


class Registry:
    def __init__(
        self, tools: list[Tool], *, audit: Callable[[CallRecord], None] | None = None
    ) -> None:
        self._tools = {tool.name: tool for tool in tools}
        if len(self._tools) != len(tools):
            raise ValueError("two tools have the same name")
        self._audit = audit or (lambda _: None)

    def catalog(self, actor: str = "agent:any") -> list[dict[str, Any]]:
        """Tools this actor may call. An agent never even sees the ones that execute."""
        allowed = _ALLOWED.get(actor.split(":")[0], frozenset())
        return [t.describe() for _, t in sorted(self._tools.items()) if t.tier in allowed]

    def call(self, request: ToolRequest, context: Context) -> ToolResponse:
        started = time.monotonic()
        try:
            tool, args = self._authorize(request)
            data = _filtered(tool.run(context, args))
            status: Literal["ok", "needs_approval"] = (
                "needs_approval" if tool.tier is Tier.PROPOSE else "ok"
            )
            response = ToolResponse(status=status, data=data)
        except ToolFailure as failure:
            response = ToolResponse(status="error", error=failure.error)
        except Exception as exc:  # the caller gets a stable answer, never a stack trace
            message = f"{request.tool} stopped unexpectedly ({type(exc).__name__})."
            response = ToolResponse(
                status="error", error=ToolError(code="CRASHED", message=message)
            )
        response.duration_ms = round((time.monotonic() - started) * 1000)
        self._audit(
            CallRecord(
                tool=request.tool,
                actor=request.actor,
                job_id=request.job_id,
                args_sha256=_digest(request.args),
                status=response.status,
                code=response.error.code if response.error else None,
                duration_ms=response.duration_ms,
            )
        )
        return response

    def _authorize(self, request: ToolRequest) -> tuple[Tool, BaseModel]:
        tool = self._tools.get(request.tool)
        allowed = _ALLOWED[request.actor.split(":")[0]]
        # the same answer for "does not exist" and "not for you"
        if tool is None or tool.version != request.version or tool.tier not in allowed:
            raise ToolFailure("UNKNOWN_TOOL", f"There is no command {request.tool} for you.")
        if tool.tier is Tier.EXECUTE and request.plan_hash is None:
            raise ToolFailure("NOT_APPROVED", "This command needs the hash of an approved plan.")
        try:
            return tool, tool.args.model_validate(request.args)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in exc.errors()
            )
            raise ToolFailure("INVALID_ARGUMENTS", problems) from None


def _digest(args: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()


def _filtered(data: Any) -> Any:
    """JSON without recognizable secrets, or a clear refusal when it is too large."""

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return redact(value)
        if isinstance(value, dict):
            return {str(key): clean(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [clean(item) for item in value]
        return value

    result = clean(data)
    if len(json.dumps(result, default=str)) > MAX_RESULT:
        raise ToolFailure("TOO_LARGE", "The answer is too large; ask for a smaller part.")
    return result
