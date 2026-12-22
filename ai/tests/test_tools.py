"""The command protocol: who may call what, one shape for every answer, and no secret in it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from cloudpilot_ai import cli
from cloudpilot_ai.tools import Context, Registry, Tier, Tool, ToolRequest, default_registry
from cloudpilot_ai.tools.registry import CallRecord
from pydantic import BaseModel, ValidationError

FILES = {
    "app/main.py": 'import os\nKEY = os.environ["PAYMENTS_KEY"]\n',
    "app/util.py": "# TODO: cache this\n",
    ".env": "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\n",
    "README.md": "one\ntwo\nthree\n",
}


@pytest.fixture
def context(tmp_path: Path) -> Context:
    for path, text in FILES.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\0\0")
    return Context(repository=cli.LocalFolder(tmp_path))


def call(tool: str, context: Context | None = None, actor: str = "agent:x", **args: Any) -> Any:
    request = ToolRequest(tool=tool, args=args, actor=actor)
    return default_registry().call(request, context or Context())


class NoArgs(BaseModel):
    pass


def executing(ran: list[str]) -> Registry:
    def run(*_: object) -> None:
        ran.append("ran")

    return Registry([Tool("deploy.apply", Tier.EXECUTE, "Apply.", NoArgs, run)])


# ───────────────────────── who may do what ─────────────────────────
def test_an_agent_can_neither_see_nor_call_what_executes() -> None:
    ran: list[str] = []
    registry = executing(ran)
    assert registry.catalog("agent:architect") == []
    for actor in ("agent:architect", "user:alice"):
        request = ToolRequest(tool="deploy.apply", actor=actor, plan_hash="a" * 64)
        answer = registry.call(request, Context())
        assert answer.error is not None
        assert answer.error.code == "UNKNOWN_TOOL"
    assert ran == []


def test_the_executor_needs_an_approved_plan() -> None:
    ran: list[str] = []
    registry = executing(ran)
    without = registry.call(ToolRequest(tool="deploy.apply", actor="executor:runner"), Context())
    assert without.error is not None
    assert without.error.code == "NOT_APPROVED"
    request = ToolRequest(tool="deploy.apply", actor="executor:runner", plan_hash="a" * 64)
    assert registry.call(request, Context()).status == "ok"
    assert ran == ["ran"]


def test_a_made_up_actor_is_not_a_request() -> None:
    with pytest.raises(ValidationError):
        ToolRequest(tool="repo.search", actor="root")


def test_a_proposal_waits_for_a_person() -> None:
    tool = Tool("plan.submit", Tier.PROPOSE, "Propose.", NoArgs, lambda *_: {"plan": 1})
    answer = Registry([tool]).call(ToolRequest(tool="plan.submit", actor="agent:x"), Context())
    assert (answer.status, answer.data) == ("needs_approval", {"plan": 1})


def test_every_builtin_command_only_reads() -> None:
    catalog = default_registry().catalog()
    assert {t["tier"] for t in catalog} == {"read"}
    assert [t["name"] for t in catalog] == sorted(t["name"] for t in catalog)
    for tool in catalog:
        assert tool["args"]["additionalProperties"] is False
        assert tool["summary"].endswith(".")


# ───────────────────────── one shape ─────────────────────────
def test_wrong_arguments_are_explained() -> None:
    answer = call("repo.read_file", path="x", lines=0, extra=1)
    assert answer.error.code == "INVALID_ARGUMENTS"
    assert "lines" in answer.error.message
    assert "extra" in answer.error.message


def test_a_crash_is_an_answer_without_a_stack_trace() -> None:
    def explode(*_: object) -> None:
        raise RuntimeError("password=hunter2")

    registry = Registry([Tool("x.y", Tier.READ, "Explode.", NoArgs, explode)])
    answer = registry.call(ToolRequest(tool="x.y", actor="agent:x"), Context())
    assert answer.error is not None
    assert answer.error.code == "CRASHED"
    assert "hunter2" not in answer.error.message


def test_calls_are_recorded_without_their_arguments(context: Context) -> None:
    records: list[CallRecord] = []
    registry = default_registry(audit=records.append)
    request = ToolRequest(tool="repo.search", args={"text": "TODO"}, actor="agent:x", job_id="j")
    registry.call(request, context)
    (record,) = records
    assert (record.tool, record.status, record.job_id) == ("repo.search", "ok", "j")
    assert "TODO" not in str(record)


def test_names_are_unique_and_answers_have_a_limit() -> None:
    tool = Tool("x.y", Tier.READ, "Large.", NoArgs, lambda *_: "x" * 100_000)
    with pytest.raises(ValueError, match="same name"):
        Registry([tool, tool])
    answer = Registry([tool]).call(ToolRequest(tool="x.y", actor="agent:x"), Context())
    assert answer.error is not None
    assert answer.error.code == "TOO_LARGE"


# ───────────────────────── repository ─────────────────────────
def test_reading_a_repository(context: Context) -> None:
    listed = call("repo.list_files", context, folder="app")
    assert [f["path"] for f in listed.data["files"]] == ["app/main.py", "app/util.py"]
    part = call("repo.read_file", context, path="README.md", first_line=2, lines=1)
    assert (part.data["text"], part.data["total_lines"]) == ("two", 3)
    found = call("repo.search", context, text="todo", suffix=".py")
    assert found.data["matches"] == [
        {"path": "app/util.py", "line": 1, "text": "# TODO: cache this"}
    ]


def test_secrets_in_a_file_do_not_reach_the_caller(context: Context) -> None:
    answer = call("repo.read_file", context, path=".env")
    assert answer.status == "ok"
    assert "wJalrXUtnFEMI" not in answer.model_dump_json()
    found = call("repo.search", context, text="AWS_SECRET")
    assert "wJalrXUtnFEMI" not in found.model_dump_json()


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("../outside", "INVALID_PATH"),
        ("/etc/passwd", "INVALID_PATH"),
        ("app/../../x", "INVALID_PATH"),
        ("missing.py", "NOT_FOUND"),
        ("logo.png", "NOT_TEXT"),
    ],
)
def test_paths_stay_inside(context: Context, path: str, code: str) -> None:
    assert call("repo.read_file", context, path=path).error.code == code


def test_a_repository_command_needs_a_repository() -> None:
    assert call("repo.list_files").error.code == "NO_REPOSITORY"


# ───────────────────────── runtimes, Dockerfiles, prices ─────────────────────────
def test_a_runtime_comes_with_pinned_images() -> None:
    chosen = call("runtime.resolve", runtime="python", constraint=">=3.11,<3.13").data
    assert chosen["version"] == "3.12"
    assert "@sha256:" in chosen["runtime_image"]
    assert call("runtime.resolve", runtime="node", constraint="<10").error.code == "NOT_SUPPORTED"


def test_a_dockerfile_gets_advice() -> None:
    bad = call("docker.lint", dockerfile="FROM node\nCOPY . .\n").data
    assert [a["code"] for a in bad["advice"]] == ["MOVING_IMAGE", "ROOT", "NO_COMMAND"]
    good = (
        f'FROM node:24@sha256:{"0" * 64} AS build\nRUN true\nFROM build\nUSER 10001\nCMD ["node"]\n'
    )
    assert call("docker.lint", dockerfile=good).data == {"stages": 2, "advice": []}
    assert call("docker.lint", dockerfile="hello").error.code == "INVALID_DOCKERFILE"


def test_prices_come_from_the_price_list() -> None:
    small = call("cost.estimate", size="development", region="eu-west-1").data
    large = call("cost.estimate", size="production", region="eu-west-1", database="mysql").data
    assert 0 < small["monthly_usd"] < large["monthly_usd"]
    assert call("cost.estimate", size="staging", region="mars-1").error.code == "NO_PRICES"


# ───────────────────────── command line ─────────────────────────
def test_the_command_line_speaks_the_same_protocol(
    context: Context, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["tools"]) == 0
    assert "repo.search" in {t["name"] for t in json.loads(capsys.readouterr().out)}
    arguments = ["tool", "repo.search", "--folder", str(tmp_path), "--args", '{"text": "two"}']
    assert cli.main(arguments) == 0
    assert json.loads(capsys.readouterr().out)["data"]["matches"][0]["path"] == "README.md"
    assert cli.main(["tool", "deploy.apply"]) == 1
