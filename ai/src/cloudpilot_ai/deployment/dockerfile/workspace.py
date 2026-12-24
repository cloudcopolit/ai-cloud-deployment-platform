"""JavaScript monorepos: one lockfile above many packages (npm, Yarn, pnpm and Bun workspaces).

A member cannot be built from its own folder. Its dependencies are locked further up, and packages
beside it may have to be built first. So the build takes the folder of the lockfile, installs there,
and builds what the member needs in the order it needs it."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from fnmatch import fnmatch
from typing import Any

import yaml

from cloudpilot_ai.deployment.dockerfile.repo import RepoView

MOST_PACKAGES = 500


@dataclass(frozen=True)
class Workspace:
    top: RepoView  # the folder with the lockfile: what is sent to the build
    member: str  # folder of the service inside of it
    first: tuple[str, ...]  # folders of packages that have to be built before it


def _patterns(top: RepoView) -> list[str]:
    declared: Any = top.json("package.json").get("workspaces")
    if isinstance(declared, dict):  # Yarn's longer way to write it
        declared = declared.get("packages")
    if not declared:
        try:
            declared = (yaml.safe_load(top.read("pnpm-workspace.yaml") or "") or {}).get("packages")
        except (yaml.YAMLError, AttributeError):
            declared = None
    return [str(p).removeprefix("./").rstrip("/") for p in declared or [] if isinstance(p, str)]


def _matches(folder: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return folder.startswith(pattern.removesuffix("**"))
    return fnmatch(folder, pattern) and folder.count("/") == pattern.count("/")


def _belongs(folder: str, patterns: Iterable[str]) -> bool:
    inside = False
    for pattern in patterns:  # the last word counts, as for the package managers
        if _matches(folder, pattern.removeprefix("!")):
            inside = not pattern.startswith("!")
    return inside


def _dependencies(manifest: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        names = manifest.get(section)
        found += names if isinstance(names, dict) else []
    return found


def workspace_of(repo: RepoView, lockfiles: Iterable[str]) -> Workspace | None:
    """The monorepo this service is a member of, or None when it stands on its own."""
    names = tuple(lockfiles)
    folder = None if any(map(repo.exists, names)) else repo.parent_with(*names)
    if folder is None:
        return None
    top = replace(repo, root=folder)
    member = repo.root if folder == "." else repo.root.removeprefix(f"{folder}/")
    patterns = _patterns(top)
    if not _belongs(member, patterns):
        return None
    folders = [
        path.removesuffix("/package.json")
        for path in top.listing()
        if path.endswith("/package.json") and "node_modules/" not in path
    ]
    members = [f for f in folders if _belongs(f, patterns)][:MOST_PACKAGES]
    manifests = {f: top.json(f"{f}/package.json") for f in {*members, member}}
    by_name = {str(m["name"]): f for f, m in manifests.items() if m.get("name")}
    order: list[str] = []
    seen: set[str] = set()

    def visit(at: str) -> None:
        if at in seen:
            return
        seen.add(at)
        for name in _dependencies(manifests[at]):
            if name in by_name:
                visit(by_name[name])
        order.append(at)

    visit(member)
    scripts = {f: manifests[f].get("scripts") for f in order}
    first = tuple(
        f for f in order if f != member and isinstance(s := scripts[f], dict) and s.get("build")
    )
    return Workspace(top=top, member=member, first=first)


def safe_folder(path: str) -> bool:
    """A folder that can stand in a shell command as it is."""
    return re.fullmatch(r"[A-Za-z0-9_@.+-]+(/[A-Za-z0-9_@.+-]+)*", path) is not None
