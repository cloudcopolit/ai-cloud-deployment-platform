"""Which Python releases the pinned packages support. A package without a ready-made build for the
chosen Python is compiled from source, which is the most common reason a Python image fails.
Data only: refreshed by ``ai/tools/refresh_python_wheels.py``."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from cloudpilot_ai.deployment.dockerfile.repo import RepoView

_PINNED = re.compile(r"^\s*([A-Za-z0-9][\w.-]*)\s*(?:\[[^\]]*\])?\s*==\s*([\w.]+)", re.M)
_LOCKED = re.compile(r'^name = "([^"]+)"\nversion = "([^"]+)"', re.M)


# Large native projects: compiling them needs toolchains and time an image build does not have.
NOT_COMPILABLE = frozenset(
    {
        *("grpcio", "grpcio-tools", "h5py", "llvmlite", "matplotlib", "numba", "numpy"),
        *("onnxruntime", "opencv-python", "opencv-python-headless", "orjson", "pandas", "pyarrow"),
        *("pydantic", "pydantic-core", "scikit-learn", "scipy", "spacy", "statsmodels"),
        *("tensorflow", "thinc", "torch", "torchvision"),
    }
)


@dataclass(frozen=True)
class DependencyLimit:
    newest: str  # newest release cycle of the language, for example "3.12"
    package: str  # the package that sets the limit
    version: str

    def __str__(self) -> str:
        return f"{self.package} {self.version}"


@lru_cache(maxsize=1)
def _table() -> dict[str, list[list[str | None]]]:
    text = resources.files(__package__).joinpath("data/python_wheels.json")
    table: dict[str, list[list[str | None]]] = json.loads(text.read_text(encoding="utf-8"))
    return table


def _key(version: str) -> tuple[int, ...]:
    release = re.match(r"\d+(?:\.\d+)*", version)
    return tuple(int(part) for part in release.group().split(".")) if release else ()


def pinned_packages(repo: RepoView) -> dict[str, str]:
    """Exact versions from the lockfile, or from ``name==version`` lines without one."""
    found = _LOCKED.findall(repo.read("uv.lock") or repo.read("poetry.lock") or "")
    default = repo.json("Pipfile.lock").get("default")
    for name, entry in (default if isinstance(default, dict) else {}).items():
        if isinstance(entry, dict):
            found.append((name, str(entry.get("version", "")).lstrip("=")))
    found = found or _PINNED.findall(repo.read("requirements.txt") or "")
    return {re.sub(r"[-_.]+", "-", name).lower(): version for name, version in found}


def python_limits(repo: RepoView) -> list[DependencyLimit]:
    """Limits of the pinned packages, strictest first."""
    limits = []
    for name, version in sorted(pinned_packages(repo).items()):
        newest = None
        for start, value in _table().get(name, []):
            if _key(str(start)) <= _key(version):
                newest = value
        if newest:
            limits.append(DependencyLimit(newest, name, version))
    return sorted(limits, key=lambda limit: _key(limit.newest))


def compiled_from_source(limits: list[DependencyLimit], python: str) -> list[DependencyLimit]:
    """Packages without a ready-made build for this Python release."""
    return [limit for limit in limits if _key(limit.newest) < _key(python)]
