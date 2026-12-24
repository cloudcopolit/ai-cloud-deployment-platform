"""Proves generated Dockerfiles on real repositories: analyze, build, run hardened, request.

``list`` prints the corpus for the CI matrix, ``run`` measures one repository and ``report`` turns
the results into a table. ``run`` executes third-party code inside containers, so it belongs on a
disposable CI runner and never on a CloudPilot host. ``plan`` only reads the files: which of the
repositories below a folder CloudPilot would deploy by itself, and what stops the others."""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

import yaml
from cloudpilot_ai.architecture.web_app import eligibility
from cloudpilot_ai.cli import analyze_folder
from cloudpilot_ai.contracts import AnalysisReport, GeneratedDockerfile

CORPUS = Path(__file__).with_name("real_repos.yaml")
NETWORK = "bench"
BUILD_SECONDS, START_SECONDS = 1200, 120
DATABASES: dict[str, list[str]] = {
    "postgres": [
        *("-e", "POSTGRES_USER=app", "-e", "POSTGRES_PASSWORD=app", "-e", "POSTGRES_DB=app"),
        "postgres:17-alpine",
    ],
    "mysql": [
        *("-e", "MYSQL_USER=app", "-e", "MYSQL_PASSWORD=app", "-e", "MYSQL_DATABASE=app"),
        *("-e", "MYSQL_RANDOM_ROOT_PASSWORD=yes", "mysql:8.4"),
    ],
    "mongo": ["mongo:8"],
    "redis": ["redis:8-alpine"],
}
READY = {
    "postgres": ["pg_isready", "-U", "app", "-h", "127.0.0.1"],
    "mysql": ["mysqladmin", "ping", "-h", "127.0.0.1", "-uapp", "-papp"],
    "mongo": ["mongosh", "--quiet", "--eval", "db.runCommand('ping')"],
    "redis": ["redis-cli", "ping"],
}


class Failed(Exception):
    def __init__(self, stage: str, detail: str) -> None:
        super().__init__(stage)
        self.stage, self.detail = stage, detail[-3000:]


def corpus() -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(CORPUS.read_text(encoding="utf-8"))
    return {entry["name"]: entry for entry in data["repositories"]}


def docker(*arguments: str, stage: str, timeout: int = 120) -> str:
    try:
        done = subprocess.run(
            ["docker", *arguments],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise Failed(stage, f"timed out after {timeout} s") from exc
    if done.returncode:
        raise Failed(stage, done.stdout + done.stderr)
    return done.stdout.strip()


def start_databases(names: list[str]) -> None:
    docker("network", "create", NETWORK, stage="setup")
    for name in names:
        docker("run", "-d", "--name", name, "--network", NETWORK, *DATABASES[name], stage="setup",
               timeout=300)  # fmt: skip
    for name in names:
        for _ in range(60):
            try:
                docker("exec", name, *READY[name], stage="setup")
                break
            except Failed:
                time.sleep(1)


def require_running(container: str) -> None:
    if docker("inspect", "-f", "{{.State.Running}}", container, stage="run") != "true":
        raise Failed("run", "the container stopped\n" + logs(container))


def probe(port: str, path: str, container: str) -> int:
    """First HTTP status below 500. Connection errors are retried until the time is over."""
    last = "no answer"
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        require_running(container)
        try:
            with urllib.request.urlopen(f"http://localhost:{port}{path}", timeout=10) as reply:
                return int(reply.status)
        except urllib.error.HTTPError as error:
            if error.code < 500:
                return error.code
            last = f"HTTP {error.code}"
        except OSError as error:
            last = str(error)
        time.sleep(1)
    raise Failed("respond", f"{last}\n{logs(container)}")


def logs(container: str) -> str:
    done = subprocess.run(
        ["docker", "logs", "--tail", "40", container],
        capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip
    return done.stdout + done.stderr


def measure(item: GeneratedDockerfile, checkout: Path, entry: dict[str, Any]) -> dict[str, Any]:
    context = checkout / (item.context or item.path)
    recipe = checkout / item.path / "Dockerfile"
    ignore = "Dockerfile.dockerignore" if item.context else ".dockerignore"
    recipe.write_text(item.dockerfile, encoding="utf-8")
    recipe.with_name(ignore).write_text(item.dockerignore, encoding="utf-8")
    image, container = f"bench-{item.provider}", f"app-{item.service.lower()}"[:60]
    result: dict[str, Any] = {"service": item.service, "provider": item.provider}
    hosts = {name: name for name in DATABASES}
    hosts["random"] = base64.b64encode(os.urandom(32)).decode()
    environment = {k: str(v).format(**hosts) for k, v in (entry.get("env") or {}).items()}
    flags = [f for k, v in environment.items() for f in ("-e", f"{k}={v}")]
    # The same limits the platform sets: no extra rights and no way to gain them.
    hardened = ["--network", NETWORK, "--cap-drop", "ALL", "--security-opt", "no-new-privileges"]
    try:
        started = time.monotonic()
        docker("build", "--progress", "plain", "-t", image, "-f", str(recipe), str(context),
               stage="build", timeout=BUILD_SECONDS)  # fmt: skip
        result["build_seconds"] = round(time.monotonic() - started)
        size = int(docker("image", "inspect", "-f", "{{.Size}}", image, stage="build"))
        result["image_mb"] = round(size / 1_000_000)
        if item.release_command and entry.get("needs"):
            docker("run", "--rm", *hardened, *flags, "--entrypoint", "sh", image, "-c",
                   item.release_command, stage="release")  # fmt: skip
        if item.port is None:
            docker("run", "-d", "--name", container, *hardened, *flags, image, stage="run")
            time.sleep(10)
            require_running(container)
        else:
            started = time.monotonic()
            docker("run", "-d", "--name", container, "-p", f"0:{item.port}", *hardened, *flags,
                   image, stage="run")  # fmt: skip
            time.sleep(1)
            require_running(container)
            address = docker("port", container, str(item.port), stage="run").splitlines()[0]
            port = address.rsplit(":", 1)[-1]
            result["status"] = probe(port, entry.get("path", "/"), container)
            result["start_seconds"] = round(time.monotonic() - started, 1)
        result["ok"] = True
    except Failed as failure:
        result |= {"ok": False, "stage": failure.stage, "detail": failure.detail}
    return result


def obstacles(report: AnalysisReport) -> list[str]:
    """What stops CloudPilot from deploying this repository by itself; empty when nothing does."""
    if any(m.required for m in report.missing_info):
        return ["a question is unanswered"]
    hosts = {w.evidence[0].file_path for w in report.warnings if w.code == "HARDCODED_HOST"}
    return [*eligibility(report).reasons, *(f"fixed address in {path}" for path in sorted(hosts))]


def run(name: str, checkout: Path) -> dict[str, Any]:
    entry = corpus()[name]
    if entry.get("own"):
        for path in checkout.rglob("Dockerfile*"):
            path.unlink()
    report = analyze_folder(checkout, entry.get("answers"))
    wanted = entry.get("services")
    items = [d for d in report.dockerfiles if not wanted or d.service in wanted]
    result: dict[str, Any] = {"name": name, "repo": entry["repo"], "services": []}
    result["obstacles"] = obstacles(report)
    if not items:
        reasons = [m.question for m in report.missing_info]
        reasons += [w.suggested_action or w.message for w in report.warnings]
        detail = "\n".join(reasons) or report.summary
        expected = str(entry.get("refuse") or "")
        refused = bool(expected) and expected in detail
        result["services"] = [
            {"service": name, "ok": refused, "stage": "generate", "detail": detail}
        ]
        return result
    start_databases(entry.get("needs") or [])
    result["services"] = [measure(item, checkout, entry) for item in items]
    return result


def plan(folder: Path) -> str:
    """One line per repository checked out below ``folder``, named as in the corpus. Questions that
    offer choices are answered with the first one, the way a person clicks the suggestion."""
    lines = []
    alone = answered = 0
    names = [name for name in corpus() if (folder / name).is_dir()]
    for name in names:
        report = analyze_folder(folder / name)
        reasons, verdict = obstacles(report), "yes"
        alone += not reasons
        if reasons:
            clicks = {m.key: m.options[0].value for m in report.missing_info if m.options}
            reasons = obstacles(analyze_folder(folder / name, clicks)) if clicks else reasons
            verdict = "no" if reasons else "asks"
        answered += not reasons
        lines.append(f"{verdict:<5}{name:<24}{'; '.join(reasons)}".rstrip())
    lines.append(f"{alone} of {len(names)} without a question, {answered} after its answer")
    return "\n".join(lines) + "\n"


MOST_UNMEASURED = 0.25


def _registry_limit(service: dict[str, Any]) -> bool:
    """The base image could not be pulled because of a quota of the runner's address: that says
    nothing about the Dockerfile. Builds in a customer's account sign in and have no such limit."""
    return not service["ok"] and "toomanyrequests" in service.get("detail", "").lower()


def summarize(folder: Path) -> tuple[str, float]:
    results = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.rglob("*.json"))]
    rows, details = [], []
    failures: Counter[str] = Counter()
    passed = unmeasured = 0
    for result in results:
        limited = any(_registry_limit(s) for s in result["services"])
        unmeasured += limited
        passed += not limited and all(s["ok"] for s in result["services"])
        for s in result["services"]:
            outcome = (
                f"HTTP {s['status']}" if s.get("status") else ("as expected" if s["ok"] else "")
            )
            if _registry_limit(s):
                outcome = "no result: the registry's pull limit for this runner"
            elif not s["ok"]:
                failures[s["stage"]] += 1
                outcome = f"failed: {s['stage']}"
                details.append(f"### {result['name']} / {s['service']}: {s['stage']}\n\n"
                               f"```text\n{s['detail'][-2500:]}\n```\n")  # fmt: skip
            rows.append(
                f"| {'✅' if s['ok'] else '⏸' if _registry_limit(s) else '❌'} "
                f"| {result['name']} | {s['service']} "
                f"| {s.get('provider', '')} | {outcome} | {s.get('build_seconds', '')} "
                f"| {s.get('image_mb', '')} | {s.get('start_seconds', '')} |"
            )
    measured = len(results) - unmeasured
    # with too few results the number means nothing, so the gate must not pass
    rate = passed / measured if measured and unmeasured <= len(results) * MOST_UNMEASURED else 0.0
    text = [
        f"## Generated Dockerfiles: {passed} of {measured} repositories work ({rate:.0%})",
        "",
        *([f"{unmeasured} had no result.", ""] if unmeasured else []),
        "| | Repository | Service | Provider | Result | Build s | Image MB | Start s |",
        "|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        *([f"Failures by stage: {dict(failures)}", ""] if failures else []),
        f"CloudPilot deploys {sum(not r.get('obstacles', ['?']) for r in results)} of "
        f"{len(results)} by itself, without a question.",
        "",
        *details,
    ]
    return "\n".join(text) + "\n", rate


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    one = commands.add_parser("run")
    one.add_argument("name")
    one.add_argument("checkout", type=Path)
    one.add_argument("--out", type=Path, required=True)
    preview = commands.add_parser("plan")
    preview.add_argument("folder", type=Path)
    table = commands.add_parser("report")
    table.add_argument("folder", type=Path)
    table.add_argument("--minimum", type=float, default=0.0)
    options = parser.parse_args()
    if options.command == "list":
        entries = [{k: e[k] for k in ("name", "repo", "sha")} for e in corpus().values()]
        sys.stdout.write(json.dumps(entries) + "\n")
        return 0
    if options.command == "run":
        result = run(options.name, options.checkout)
        options.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
        return 0
    if options.command == "plan":
        sys.stdout.write(plan(options.folder))
        return 0
    text, rate = summarize(options.folder)
    sys.stdout.write(text)
    return 0 if rate >= options.minimum else 1


if __name__ == "__main__":
    raise SystemExit(main())
