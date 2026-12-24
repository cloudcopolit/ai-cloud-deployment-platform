"""OpenTofu in a throwaway workspace (ADR-026/027).

The image's read-only library (modules and stacks) is copied into a temp dir and the stack runs
there; the backend is the customer's S3 bucket with native locking. The `tofu` process gets a
minimal environment built from scratch: the job's temporary credentials, the egress proxy, and
nothing else from the runner (never CloudPilot's own keys, never the LocalStack values).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.deploy.aws import JobAccess

LIBRARY_DIR = Path(os.environ.get("CLOUDPILOT_IAC_DIR", "/opt/cloudpilot/opentofu"))
# Fixed name, resolved on the runner image's PATH; never taken from the environment.
TOFU = "tofu"
PASSTHROUGH = (
    "PATH",
    "TF_CLI_CONFIG_FILE",
    "TF_PLUGIN_CACHE_DIR",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
)
OUTPUT_TAIL = 60  # lines of tofu output kept per step (sanitized)

# Anything that looks like a credential is masked before output is stored or shown.
_SECRETISH = re.compile(
    r"(AKIA|ASIA)[A-Z0-9]{16}|(?i:(secret|password|token)[\"'=:\s]+)[^\s\"',]{8,}"
)


def sanitize(text: str) -> str:
    return _SECRETISH.sub(lambda m: (m.group(1) or m.group(2) or "") + "****", text)


class TofuError(RuntimeError):
    def __init__(self, step: str, code: int, tail: list[str]) -> None:
        super().__init__(f"tofu {step} failed (exit {code})")
        self.step = step
        self.code = code
        self.tail = tail


Report = Callable[[str], None]


def _followed(
    command: list[str], cwd: Path, env: dict[str, str], *, timeout_s: int, report: Report
) -> subprocess.CompletedProcess[str]:
    """Like subprocess.run, and hands over every line as it is written. ``report`` must not raise:
    a program that changes an account is never left in the middle."""
    lines: list[str] = []
    with (
        tempfile.TemporaryFile("w+", encoding="utf-8") as errors,
        subprocess.Popen(  # noqa: S603 - fixed binary, arguments built by the caller
            command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=errors, text=True
        ) as proc,
    ):
        too_long = threading.Timer(timeout_s, proc.kill)
        too_long.start()
        try:
            for line in proc.stdout or ():
                lines.append(line)
                report(sanitize(line.rstrip()))
            proc.wait()
        finally:
            too_long.cancel()
        errors.seek(0)
        return subprocess.CompletedProcess(command, proc.returncode, "".join(lines), errors.read())


@dataclass
class RunResult:
    code: int
    tail: list[str] = field(default_factory=list)


@dataclass
class Workspace:
    stack: str
    environment_id: str
    region: str
    state_bucket: str
    variables: dict[str, Any]
    creds: JobAccess
    library: Path = field(init=False)
    workdir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.library = Path(tempfile.mkdtemp(prefix="tofu-", dir=os.environ.get("TMPDIR")))
        shutil.copytree(LIBRARY_DIR / "modules", self.library / "modules")
        self.workdir = self.library / "stacks" / self.stack
        shutil.copytree(LIBRARY_DIR / "stacks" / self.stack, self.workdir)
        (self.workdir / "cloudpilot.auto.tfvars.json").write_text(
            json.dumps(self.variables, indent=2), encoding="utf-8"
        )

    @property
    def state_key(self) -> str:
        return f"environments/{self.environment_id}/terraform.tfstate"

    def plan_key(self, plan_hash: str) -> str:
        return f"environments/{self.environment_id}/plans/{plan_hash}.tfplan"

    def _env(self) -> dict[str, str]:
        env = {k: os.environ[k] for k in PASSTHROUGH if k in os.environ}
        env.update(
            {
                "HOME": str(self.workdir),
                "TF_IN_AUTOMATION": "1",
                "TF_INPUT": "0",
                "CHECKPOINT_DISABLE": "1",
                "AWS_REGION": self.region,
                "AWS_DEFAULT_REGION": self.region,
                "AWS_EC2_METADATA_DISABLED": "true",
            }
        )
        # renewed while a long apply runs, so they stand in a file and not in the environment
        config = self.library / "aws-config"
        config.write_text(f"[default]\ncredential_process = cat {self._creds_file}\n")
        env["AWS_CONFIG_FILE"] = str(config)
        env["AWS_SHARED_CREDENTIALS_FILE"] = str(self.library / "none")
        return env

    @property
    def _creds_file(self) -> Path:
        return self.library / "aws-credentials.json"

    def _call(
        self, args: list[str], timeout_s: int, report: Report | None = None
    ) -> subprocess.CompletedProcess[str]:
        with self.creds.kept_in(self._creds_file):
            if report is not None:
                return _followed(
                    [TOFU, *args], self.workdir, self._env(), timeout_s=timeout_s, report=report
                )
            return subprocess.run(  # noqa: S603 - fixed binary, arguments built here
                [TOFU, *args],
                cwd=self.workdir,
                env=self._env(),
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )

    def run(
        self,
        step: str,
        args: list[str],
        *,
        timeout_s: int,
        check: bool = True,
        report: Report | None = None,
    ) -> RunResult:
        proc = self._call([*args, "-no-color"], timeout_s, report)
        lines = sanitize((proc.stdout or "") + (proc.stderr or "")).splitlines()
        result = RunResult(proc.returncode, lines[-OUTPUT_TAIL:])
        if check and proc.returncode != 0:
            # the errors stand apart from the plan, which can be many times longer
            said = sanitize(proc.stderr or "").strip().splitlines()
            raise TofuError(step, proc.returncode, said[:OUTPUT_TAIL] or result.tail)
        return result

    def init(self) -> RunResult:
        return self.run(
            "init",
            [
                "init",
                "-input=false",
                "-reconfigure",
                f"-backend-config=bucket={self.state_bucket}",
                f"-backend-config=key={self.state_key}",
                f"-backend-config=region={self.region}",
                "-backend-config=use_lockfile=true",
                "-backend-config=encrypt=true",
            ],
            timeout_s=300,
        )

    def plan(self) -> tuple[Path, RunResult]:
        path = self.workdir / "plan.tfplan"
        result = self.run(
            "plan", ["plan", "-input=false", "-lock-timeout=120s", f"-out={path}"], timeout_s=900
        )
        return path, result

    def show_json(self, plan: Path | None = None) -> dict[str, Any]:
        args = ["show", "-json"] + ([str(plan)] if plan else [])
        proc = self._call(args, 300)
        if proc.returncode != 0:
            raise TofuError(
                "show", proc.returncode, sanitize(proc.stderr).splitlines()[-OUTPUT_TAIL:]
            )
        return json.loads(proc.stdout or "{}")

    def apply(self, plan: Path, report: Report | None = None) -> RunResult:
        return self.run(
            "apply",
            ["apply", "-input=false", "-lock-timeout=120s", str(plan)],
            timeout_s=2700,
            report=report,
        )

    def destroy(self, report: Report | None = None) -> RunResult:
        return self.run(
            "destroy",
            ["destroy", "-input=false", "-auto-approve", "-lock-timeout=120s"],
            timeout_s=2700,
            report=report,
        )

    def outputs(self) -> dict[str, Any]:
        proc = self._call(["output", "-json"], 120)
        if proc.returncode != 0:
            return {}
        raw = json.loads(proc.stdout or "{}")
        return {k: v.get("value") for k, v in raw.items() if not v.get("sensitive")}

    def state_resources(self) -> list[dict[str, str]]:
        """Managed resources that exist now (from state), for truthful partial-failure reports."""
        try:
            state = self.show_json()
        except TofuError:
            return []
        found: list[dict[str, str]] = []

        def walk(module: dict[str, Any]) -> None:
            for r in module.get("resources", []):
                if r.get("mode") != "managed":
                    continue
                values = r.get("values") or {}
                found.append(
                    {
                        "address": r["address"],
                        "type": r["type"],
                        "id": str(values.get("id") or ""),
                        "arn": str(values.get("arn") or ""),
                    }
                )
            for child in module.get("child_modules", []):
                walk(child)

        walk(state.get("values", {}).get("root_module", {}))
        return found

    def cleanup(self) -> None:
        shutil.rmtree(self.library, ignore_errors=True)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
