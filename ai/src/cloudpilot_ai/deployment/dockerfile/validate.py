"""Policy checks on the generated text. They parse the Dockerfile again on purpose: a mistake in a
provider or in the renderer must not be able to vouch for itself."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from fnmatch import fnmatch

from cloudpilot_ai.deployment.dockerfile.catalog import Catalog
from cloudpilot_ai.deployment.dockerfile.context import SECRET_NAME
from cloudpilot_ai.deployment.dockerfile.model import PolicyIssue
from cloudpilot_ai.deployment.dockerfile.repo import RepoView

REMOTE_CODE = re.compile(r"\b(curl|wget)\b[^|&;]*\|\s*(ba|da|z)?sh\b")


@dataclass
class Instruction:
    keyword: str
    text: str


@dataclass
class ParsedStage:
    image: str
    name: str
    instructions: list[Instruction] = field(default_factory=list)

    def last(self, keyword: str) -> str | None:
        return next((i.text for i in reversed(self.instructions) if i.keyword == keyword), None)


def parse_dockerfile(text: str) -> list[ParsedStage]:
    """Instructions per stage, with line continuations joined and heredoc bodies skipped."""
    stages: list[ParsedStage] = []
    lines = iter(text.splitlines())
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [line]
        while parts[-1].endswith("\\"):
            parts[-1] = parts[-1][:-1]
            parts.append(next(lines, ""))
        joined = " ".join(p.strip() for p in parts)
        keyword, _, rest = joined.partition(" ")
        if "<<'EOF'" in rest:
            for body in lines:
                if body == "EOF":
                    break
        if keyword == "FROM":
            image, _, name = rest.partition(" AS ")
            stages.append(ParsedStage(image=image.strip(), name=name.strip()))
        elif stages:
            stages[-1].instructions.append(Instruction(keyword, rest))
    return stages


def check_policy(
    dockerfile: str, dockerignore: str, repo: RepoView, catalog: Catalog, port: int | None
) -> list[PolicyIssue]:
    issues: list[PolicyIssue] = []

    def issue(code: str, message: str) -> None:
        issues.append(PolicyIssue(code=code, message=message[:500]))

    stages = parse_dockerfile(dockerfile)
    if not stages:
        return [PolicyIssue(code="EMPTY", message="The Dockerfile has no build stage.")]
    names = {s.name for s in stages}
    for stage in stages:
        if not catalog.is_allowed(stage.image):
            issue("BASE_IMAGE", f"{stage.image} is not a pinned image from the catalog.")
        for step in stage.instructions:
            if step.keyword == "ADD":
                issue("ADD", "ADD can fetch remote content; COPY is required.")
            if step.keyword == "RUN" and REMOTE_CODE.search(step.text):
                issue("REMOTE_CODE", "A downloaded script is piped into a shell.")
            if step.keyword in {"ENV", "ARG"}:
                names_set = re.findall(r"(?:^|\s)([A-Za-z_]\w*)(?==|$)", step.text)
                for name in names_set:
                    if SECRET_NAME.search(name):
                        issue("SECRET", f"{name} would be stored in the image.")
            if step.keyword == "COPY":
                for message in _copy_issues(step.text, names, repo):
                    issue("COPY", message)

    final = stages[-1]
    user = (final.last("USER") or "root").split(":")[0]
    if user in {"root", "0"}:
        issue("ROOT", "The final image runs as root.")
    exposed = final.last("EXPOSE")
    if exposed != (str(port) if port else None):
        issue("PORT", f"EXPOSE {exposed} does not match the service port {port}.")
    try:
        command = json.loads(final.last("CMD") or "")
        if not (isinstance(command, list) and command and all(isinstance(c, str) for c in command)):
            raise ValueError
    except ValueError:
        issue("CMD", "The start command must use the exec form.")
    if "**/.env" not in dockerignore.splitlines():
        issue("DOTENV", "The build context must exclude .env files.")
    return issues


def _copy_issues(text: str, stages: set[str], repo: RepoView) -> list[str]:
    if text.startswith("<<"):
        return []
    flags = re.findall(r"--(\w+)=(\S+)", text)
    rest = re.sub(r"--\w+=\S+\s*", "", text).strip()
    origin = dict(flags).get("from")
    if origin is not None:
        return [] if origin in stages else [f"COPY reads from the unknown stage '{origin}'."]
    parts = json.loads(rest) if rest.startswith("[") else rest.split()
    missing = []
    for source in parts[:-1]:
        path = source.removeprefix("./").rstrip("/")
        if path in {"", "."} or repo.exists(path) or repo.has_dir(path):
            continue
        if "*" in path and any(fnmatch(p, path) for p in repo.listing()):
            continue
        missing.append(f"'{source}' is not in the repository.")
    return missing
