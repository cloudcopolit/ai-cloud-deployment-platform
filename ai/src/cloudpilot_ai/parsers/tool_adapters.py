"""Controlled, allowlisted external static-analysis tool adapters (Phase 5)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ToolExecutionRecord:
    tool_name: str
    version: str | None
    input_files: list[str]
    exit_status: int | None
    findings: list[dict[str, Any]] = field(default_factory=list)
    execution_ms: int = 0
    validation_status: str = "unavailable"  # "validated" | "failed" | "unavailable"


_ALLOWED_TOOLS = frozenset({"tofu", "terraform", "cfn-lint", "checkov", "trivy"})


def _tool_version(binary: str) -> str | None:
    try:
        proc = subprocess.run(  # noqa: S603
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        first = (proc.stdout or proc.stderr or "").splitlines()
        return first[0][:120] if first else None
    except (OSError, subprocess.SubprocessError):
        return None


def run_controlled_tool(
    tool_name: str,
    files: dict[str, str],
    *,
    timeout_s: float = 20.0,
) -> ToolExecutionRecord:
    """Run an allowlisted static validator on materialized files in an isolated temp dir.

    Never executes repository scripts, never sets shell=True, and records full provenance.
    """
    if tool_name not in _ALLOWED_TOOLS:
        raise ValueError(f"Tool {tool_name!r} is not in allowlist {sorted(_ALLOWED_TOOLS)}")
    binary = shutil.which(tool_name)
    if binary is None:
        return ToolExecutionRecord(
            tool_name=tool_name,
            version=None,
            input_files=sorted(files),
            exit_status=None,
            validation_status="unavailable",
        )

    version = _tool_version(binary)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cloudpilot_tool_") as tmp:
        root = Path(tmp)
        written: list[str] = []
        for rel, content in sorted(files.items()):
            safe_rel = Path(rel)
            if safe_rel.is_absolute() or ".." in safe_rel.parts:
                continue
            target = root / safe_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            written.append(rel)

        cmd: list[str]
        if tool_name == "cfn-lint":
            cmd = [binary, "--format", "json", *written]
        elif tool_name == "checkov":
            cmd = [binary, "-d", ".", "-o", "json", "--quiet"]
        elif tool_name == "trivy":
            cmd = [binary, "config", "--format", "json", "--quiet", "."]
        else:  # tofu / terraform fmt check (offline-safe without provider init)
            cmd = [binary, "fmt", "-check", "-recursive", "."]

        try:
            proc = subprocess.run(  # noqa: S603
                cmd,
                cwd=root,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ToolExecutionRecord(
                tool_name=tool_name,
                version=version,
                input_files=written,
                exit_status=None,
                execution_ms=int((time.monotonic() - started) * 1000),
                validation_status="failed",
            )

    findings: list[dict[str, Any]] = []
    if proc.stdout.strip():
        try:
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, list):
                findings = [x for x in parsed if isinstance(x, dict)]
            elif isinstance(parsed, dict):
                findings = [parsed]
        except ValueError:
            findings = []

    return ToolExecutionRecord(
        tool_name=tool_name,
        version=version,
        input_files=written,
        exit_status=proc.returncode,
        findings=findings,
        execution_ms=int((time.monotonic() - started) * 1000),
        validation_status="validated" if proc.returncode in (0, 1, 2, 3) else "failed",
    )
