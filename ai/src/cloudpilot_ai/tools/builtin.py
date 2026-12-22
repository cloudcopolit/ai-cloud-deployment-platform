"""Commands that work today. Every one wraps code the product already uses, so an agent gets the
same answer as the platform. Repository content is text to read, never something to run."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from cloudpilot_ai.architecture.presets import PRESETS, Shape, estimate, total
from cloudpilot_ai.architecture.pricing import PriceTableMissing, load_price_table
from cloudpilot_ai.deployment.dockerfile.catalog import load_catalog
from cloudpilot_ai.deployment.dockerfile.validate import parse_dockerfile
from cloudpilot_ai.tools.registry import Context, Registry, Tier, Tool, ToolFailure

MAX_FILE = 200_000
MAX_SEARCHED = 2_000
RepoPath = Annotated[str, StringConstraints(min_length=1, max_length=1024)]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ───────────────────────── repository ─────────────────────────
class ListFiles(Args):
    folder: str = Field(default="", max_length=1024, description="Only files below this folder.")
    limit: int = Field(default=500, ge=1, le=2000)


def _safe(path: str) -> str:
    parts = path.replace("\\", "/").strip("/").split("/")
    if path.startswith("/") or ".." in parts:
        raise ToolFailure("INVALID_PATH", "Use a path inside the repository.")
    return "/".join(p for p in parts if p not in {"", "."})


def list_files(context: Context, args: ListFiles) -> dict[str, Any]:
    folder = _safe(args.folder) if args.folder else ""
    prefix = f"{folder}/" if folder else ""
    listing = context.repo().list_files()
    found = [e for e in listing.entries if e.path.startswith(prefix)]
    return {
        "files": [{"path": e.path, "size": e.size} for e in found[: args.limit]],
        "more": len(found) > args.limit or listing.truncated,
    }


class ReadFile(Args):
    path: RepoPath
    first_line: int = Field(default=1, ge=1)
    lines: int = Field(default=400, ge=1, le=2000)


def _text(context: Context, path: str) -> str:
    repo = context.repo()
    if path not in {e.path for e in repo.list_files().entries}:
        raise ToolFailure("NOT_FOUND", f"The repository has no file {path}.")
    raw = repo.read_file(path, MAX_FILE)
    if b"\0" in raw[:8000]:
        raise ToolFailure("NOT_TEXT", f"{path} is not a text file.")
    return raw.decode("utf-8", "replace")


def read_file(context: Context, args: ReadFile) -> dict[str, Any]:
    path = _safe(args.path)
    lines = _text(context, path).splitlines()
    start = args.first_line - 1
    return {
        "path": path,
        "first_line": args.first_line,
        "text": "\n".join(lines[start : start + args.lines]),
        "total_lines": len(lines),
    }


class Search(Args):
    text: Annotated[str, StringConstraints(min_length=2, max_length=200)]
    suffix: str = Field(default="", max_length=20, description="For example .py")
    limit: int = Field(default=50, ge=1, le=200)


def search(context: Context, args: Search) -> dict[str, Any]:
    """Plain text, not a pattern: a pattern from a model could take for ever to match."""
    repo, needle = context.repo(), args.text.lower()
    matches: list[dict[str, Any]] = []
    files = [e for e in repo.list_files().entries if e.path.endswith(args.suffix)]
    for entry in files[:MAX_SEARCHED]:
        if entry.size > MAX_FILE:
            continue
        raw = repo.read_file(entry.path, MAX_FILE)
        if b"\0" in raw[:8000]:
            continue
        for number, line in enumerate(raw.decode("utf-8", "replace").splitlines(), start=1):
            if needle in line.lower():
                matches.append({"path": entry.path, "line": number, "text": line.strip()[:300]})
                if len(matches) == args.limit:
                    return {"matches": matches, "more": True}
    return {"matches": matches, "more": len(files) > MAX_SEARCHED}


# ───────────────────────── runtimes, images, Dockerfiles ─────────────────────────
RuntimeName = Literal["node", "python", "go", "java", "ruby"]


class ResolveRuntime(Args):
    runtime: RuntimeName
    constraint: str | None = Field(default=None, max_length=100, description="For example >=20")


def resolve_runtime(_: Context, args: ResolveRuntime) -> dict[str, Any]:
    catalog = load_catalog()
    choice = catalog.choose(args.runtime, args.constraint)
    if choice is None:
        raise ToolFailure(
            "NOT_SUPPORTED",
            f"No supported {args.runtime} release fits {args.constraint}. Supported: "
            f"{', '.join(catalog.cycles(args.runtime))}.",
        )
    return {
        "version": choice.cycle,
        "why": choice.reason,
        "latest_patch": catalog.latest(args.runtime, choice.cycle),
        "build_image": catalog.image(args.runtime, choice.cycle, "build"),
        "runtime_image": catalog.image(args.runtime, choice.cycle, "runtime"),
        "catalog_from": catalog.generated_on,
    }


class LintDockerfile(Args):
    dockerfile: Annotated[str, StringConstraints(min_length=1, max_length=50_000)]


_TAG = re.compile(r":(?!\d+/)([^@/]+)$")


def lint_dockerfile(_: Context, args: LintDockerfile) -> dict[str, Any]:
    """The checks that make sense for somebody else's Dockerfile, as advice."""
    stages = parse_dockerfile(args.dockerfile)
    if not stages:
        raise ToolFailure("INVALID_DOCKERFILE", "The text has no FROM instruction.")
    names, advice = {s.name for s in stages}, []
    for stage in stages:
        if stage.image in names or stage.image == "scratch":
            continue
        tag = _TAG.search(stage.image.split("@")[0])
        if "@sha256:" not in stage.image:
            moving = tag is None or tag.group(1) == "latest"
            advice.append(
                {
                    "code": "MOVING_IMAGE" if moving else "UNPINNED_IMAGE",
                    "message": f"{stage.image} can change without notice; pin it by digest.",
                }
            )
    final = stages[-1]
    if (final.last("USER") or "root").split(":")[0] in {"root", "0"}:
        advice.append({"code": "ROOT", "message": "The final image runs as root; add a USER."})
    if final.last("CMD") is None and final.last("ENTRYPOINT") is None:
        advice.append({"code": "NO_COMMAND", "message": "The final image has no start command."})
    return {"stages": len(stages), "advice": advice}


# ───────────────────────── price ─────────────────────────
class EstimateCost(Args):
    size: Literal["development", "staging", "production"]
    region: str = Field(default="us-east-1", max_length=32)
    database: Literal["postgres", "mysql"] | None = None
    cache: bool = False
    services: int = Field(default=1, ge=0, le=10)
    site: bool = False


def estimate_cost(_: Context, args: EstimateCost) -> dict[str, Any]:
    try:
        prices = load_price_table(args.region)
    except PriceTableMissing:
        raise ToolFailure("NO_PRICES", f"There are no prices for {args.region} yet.") from None
    lines = estimate(
        PRESETS[args.size],
        Shape(
            containers=tuple(f"service {n + 1}" for n in range(args.services)),
            listening=args.services > 0,
            engine=args.database,
            cache=args.cache,
            site=args.site,
        ),
        prices,
    )
    return {
        "monthly_usd": total(lines),
        "lines": [{"part": x.part, "monthly_usd": x.monthly_usd, "basis": x.basis} for x in lines],
        "prices_from": prices.pricing_as_of,
    }


TOOLS = [
    Tool("repo.list_files", Tier.READ, "List files of the repository.", ListFiles, list_files),
    Tool("repo.read_file", Tier.READ, "Read a text file, or part of it.", ReadFile, read_file),
    Tool("repo.search", Tier.READ, "Find a text in the repository's files.", Search, search),
    Tool(
        "runtime.resolve",
        Tier.READ,
        "Choose a supported runtime release and its pinned images.",
        ResolveRuntime,
        resolve_runtime,
    ),
    Tool(
        "docker.lint", Tier.READ, "Review a Dockerfile's safety.", LintDockerfile, lint_dockerfile
    ),
    Tool(
        "cost.estimate",
        Tier.READ,
        "Monthly AWS price of an environment size.",
        EstimateCost,
        estimate_cost,
    ),
]


def default_registry(**options: Any) -> Registry:
    return Registry(TOOLS, **options)
