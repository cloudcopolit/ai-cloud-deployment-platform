"""Files that Compose lays into a container when it starts. On AWS there is no folder beside the
container, so they go into its image: the author's Dockerfile, with one more line for each. Text is
put together here; nothing of the repository runs."""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.errors import BadRequest
from app.deploy.recipe import OURS
from app.deploy.source import look_into

FOLDER = ".cloudpilot-files"
LIST = f"{OURS}/builds.json"


@dataclass
class Additions:
    files: dict[str, str] = field(default_factory=dict)  # path in the archive: text
    copies: dict[str, str] = field(default_factory=dict)  # to: from
    builds: list[dict[str, Any]] = field(default_factory=list)


def _joined(*parts: str) -> str:
    return posixpath.normpath(posixpath.join(*parts))


def _ignore_names(recipe: dict[str, Any]) -> list[str]:
    """Where a build looks for what it leaves out: beside the Dockerfile first."""
    return [f"{recipe['dockerfile']}.dockerignore", _joined(recipe["context"], ".dockerignore")]


def _checked(target: str) -> str:
    if not re.fullmatch(r"/[\w./@+-]*", target):
        raise BadRequest(f"A file cannot go to {target[:100]} in an image.")
    return target


def prepare(fetched: Path, recipes: Sequence[dict[str, Any]]) -> Additions:
    """What the archive needs so that every image can be built from it alone."""
    made = Additions(files={p: t for r in recipes for p, t in r["files"].items()})
    laid = [r for r in recipes if r.get("lay")]
    wanted = {source for r in laid for source in r["lay"]}
    wanted |= {path for r in laid for path in (r["dockerfile"], *_ignore_names(r))}
    texts, known = look_into(fetched, wanted) if laid else ({}, set())
    for recipe in recipes:
        made.builds.append(_build(recipe, made, texts, known))
    made.files[LIST] = json.dumps(made.builds, indent=1, sort_keys=True) + "\n"
    return made


def _build(
    recipe: dict[str, Any], made: Additions, texts: dict[str, str], known: set[str]
) -> dict[str, Any]:
    build = {
        key: recipe.get(key)
        for key in ("service", "tag", "context", "dockerfile", "target", "build_args", "output")
    }
    if not recipe.get("lay"):
        return build
    original = made.files.get(recipe["dockerfile"]) or texts.get(recipe["dockerfile"])
    if original is None:
        raise BadRequest(f"{recipe['dockerfile']} is not in the repository.")
    lines = [original.rstrip("\n")]
    if recipe.get("target"):
        lines.append(f"FROM {recipe['target']}")
    place = f"{FOLDER}/{recipe['service']}"
    for number, (source, target) in enumerate(recipe["lay"].items()):
        here = f"{place}/{number}"
        if source in known:  # a file; a folder has no entry of its own that could be read
            here = f"{here}/{posixpath.basename(source)}"
            lines.append(f"COPY {json.dumps([here, _checked(target)])}")
        else:
            lines.append(f"COPY {json.dumps([here + '/', _checked(target).rstrip('/') + '/'])}")
        made.copies[_joined(recipe["context"], here)] = source
    dockerfile = f"{OURS}/{recipe['service']}.with-files.Dockerfile"
    made.files[dockerfile] = "\n".join(lines) + "\n"
    ignored = next((texts[n] for n in _ignore_names(recipe) if n in texts), "")
    # an image of somebody else needs nothing of the repository but these files
    ignored = "*" if recipe["dockerfile"] in made.files else ignored
    made.files[f"{dockerfile}.dockerignore"] = f"{ignored.rstrip()}\n!{FOLDER}\n!{place}\n"
    return {**build, "dockerfile": dockerfile, "target": None}
