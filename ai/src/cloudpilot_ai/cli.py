"""Developer commands; nothing in a repository is ever executed.

python -m cloudpilot_ai.cli dockerfile <folder>          what CloudPilot would build
python -m cloudpilot_ai.cli tools                        commands an agent can use
python -m cloudpilot_ai.cli tool repo.search --folder . --args '{"text": "TODO"}'
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

from cloudpilot_ai.analysis import analyze_repository
from cloudpilot_ai.contracts import (
    AnalysisReport,
    AnalysisRequest,
    ArchitecturePlan,
    RepositoryRef,
)
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.ports import AgentKind, FileEntry, FileListing
from cloudpilot_ai.tools import Context, ToolRequest, default_registry
from cloudpilot_ai.trace import Tracer


class LocalFolder:
    """RepositoryGateway over a folder. Symbolic links are ignored: they can leave the folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder.resolve(strict=True)

    def list_files(self) -> FileListing:
        entries = []
        for directory, folders, names in os.walk(self.folder):
            folders[:] = sorted(f for f in folders if f != ".git")
            for name in sorted(names):
                path = Path(directory, name)
                if path.is_file() and not path.is_symlink():
                    relative = path.relative_to(self.folder).as_posix()
                    entries.append(FileEntry(relative, path.stat().st_size))
        return FileListing(entries=entries, truncated=False)

    def read_file(self, path: str, max_bytes: int) -> bytes:
        target = (self.folder / path).resolve(strict=True)
        if not target.is_relative_to(self.folder):
            raise ValueError("path is outside the repository")
        with target.open("rb") as stream:
            return stream.read(max_bytes)


class _NoEvents:
    """EventSink that keeps nothing: the command prints the report instead."""

    def run_started(self, agent: AgentKind, *, input_summary: dict[str, Any]) -> str:
        return agent

    def task_started(
        self, run_id: str, task_type: str, *, input_summary: dict[str, Any] | None = None
    ) -> str:
        return task_type

    def task_finished(self, task_id: str, **_: Any) -> None: ...

    def run_finished(self, run_id: str, **_: Any) -> None: ...

    def job_started(self) -> None: ...

    def report_ready(self, report: AnalysisReport) -> None: ...

    def plan_ready(self, plan: ArchitecturePlan) -> None: ...


def analyze_folder(folder: Path, answers: dict[str, str] | None = None) -> AnalysisReport:
    """The same deterministic analysis the platform runs, on a local folder and without a model."""
    request = AnalysisRequest(
        job_id=uuid4(),
        correlation_id="cli",
        github_installation_ref="local",
        repository=RepositoryRef(
            owner="local", name=folder.resolve().name, branch="local", commit_sha="0" * 40
        ),
        user_answers=answers or {},
    )
    with Tracer(_NoEvents()).run("ANALYSIS", {}) as run:
        return analyze_repository(
            request, repository=LocalFolder(folder), llm=None, run=run, budget=Budget(seconds=120)
        )


def _answer(text: str) -> tuple[str, str]:
    key, separator, value = text.rpartition("=")
    if not separator:
        raise argparse.ArgumentTypeError("use question-key=answer")
    return key, value


def _describe(report: AnalysisReport) -> str:
    lines = []
    for item in report.dockerfiles:
        lines += [f"### {item.service} ({item.path})", "", item.dockerfile]
        lines += [f"  {f.status:<9} {f.name}: {f.value}" for f in item.facts]
        lines += [f"  assumed   {text}" for text in item.assumptions]
        if item.release_command:
            lines.append(f"  release   {item.release_command}")
        lines.append("")
    lines += [f"question  {m.key}: {m.question}" for m in report.missing_info]
    lines += [
        f"{w.code}: {w.suggested_action}" for w in report.warnings if w.code == "NO_DOCKERFILE"
    ]
    return "\n".join(lines)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cloudpilot_ai.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    dockerfile = commands.add_parser("dockerfile", help="write Dockerfiles for a local folder")
    dockerfile.add_argument("folder", type=Path)
    dockerfile.add_argument("--answer", type=_answer, action="append", default=[])
    dockerfile.add_argument("--json", action="store_true", help="print the generated files as JSON")
    commands.add_parser("tools", help="list the commands an agent can use, as JSON")
    tool = commands.add_parser("tool", help="run one of them")
    tool.add_argument("name")
    tool.add_argument("--args", type=json.loads, default={}, help="its arguments as JSON")
    tool.add_argument("--folder", type=Path, help="the repository to work on")
    options = parser.parse_args(arguments)
    if options.command == "tools":
        sys.stdout.write(json.dumps(default_registry().catalog("user:cli"), indent=2) + "\n")
        return 0
    if options.command == "tool":
        repository = LocalFolder(options.folder) if options.folder else None
        request = ToolRequest(tool=options.name, args=options.args, actor="user:cli")
        answer = default_registry().call(request, Context(repository=repository))
        sys.stdout.write(answer.model_dump_json(indent=2) + "\n")
        return 0 if answer.status != "error" else 1

    report = analyze_folder(options.folder, dict(options.answer))
    if options.json:
        generated = [d.model_dump(mode="json") for d in report.dockerfiles]
        sys.stdout.write(json.dumps(generated, indent=2) + "\n")
    else:
        sys.stdout.write(_describe(report) + "\n")
    return 0 if report.dockerfiles else 1


if __name__ == "__main__":
    raise SystemExit(main())
