"""The allowlist of runtimes and base images. Data only: refreshed by
``ai/tools/refresh_base_images.py``, never read from the network here."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any, Literal

from cloudpilot_ai.deployment.dockerfile.versions import UnreadableRange, parse, satisfies

Runtime = Literal["node", "python", "go", "java", "ruby"]


@dataclass(frozen=True)
class CycleChoice:
    cycle: str
    reason: Literal["default", "requested", "nearest"]


@dataclass(frozen=True)
class Catalog:
    data: dict[str, Any]

    @property
    def generated_on(self) -> str:
        return str(self.data["generated_on"])

    def cycles(self, runtime: Runtime) -> list[str]:
        """Supported cycles, newest first."""
        return sorted(self.data["runtimes"][runtime]["cycles"], key=parse, reverse=True)

    def default(self, runtime: Runtime) -> str:
        return str(self.data["runtimes"][runtime]["default"])

    def choose(self, runtime: Runtime, constraint: str | None) -> CycleChoice | None:
        """Cycle for a repository's constraint. The default wins when it fits, then the newest
        cycle that fits. ``None`` means no supported cycle fits (end of life, or not released)."""
        if constraint is None:
            return CycleChoice(self.default(runtime), "default")
        fitting = [c for c in self.cycles(runtime) if self._fits(runtime, c, constraint)]
        if not fitting:
            return None
        default = self.default(runtime)
        return CycleChoice(default if default in fitting else fitting[0], "requested")

    def nearest(self, runtime: Runtime, constraint: str) -> str:
        """Supported cycle to suggest when the requested one is not available."""
        ascending = list(reversed(self.cycles(runtime)))
        try:
            wanted = parse(constraint)
        except UnreadableRange:
            return self.default(runtime)
        return next((c for c in ascending if parse(c) >= wanted[: len(parse(c))]), ascending[-1])

    def _fits(self, runtime: Runtime, cycle: str, constraint: str) -> bool:
        latest = self.data["runtimes"][runtime]["cycles"][cycle]["latest"] or cycle
        if satisfies(latest, constraint):
            return True
        # An exact patch pin (3.12.4) is served by the newest patch of the same cycle.
        exact = constraint.strip().lstrip("v=")
        size = len(parse(cycle))
        return exact.replace(".", "").isdigit() and parse(exact)[:size] == parse(cycle)

    def image(self, runtime: Runtime, cycle: str, role: str) -> str | None:
        reference = self.data["runtimes"][runtime]["cycles"][cycle]["images"].get(role)
        return self._pinned(reference) if reference else None

    def shared(self, name: str) -> str:
        return self._pinned(self.data["shared"][name])

    def is_allowed(self, pinned: str) -> bool:
        reference, _, digest = pinned.partition("@")
        return (
            bool(digest) and self.data["images"].get(_long(reference), {}).get("digest") == digest
        )

    def _pinned(self, reference: str) -> str:
        return f"{_short(reference)}@{self.data['images'][reference]['digest']}"


def _short(reference: str) -> str:
    return reference.removeprefix("docker.io/library/").removeprefix("docker.io/")


def _long(reference: str) -> str:
    first = reference.split("/", 1)[0]
    if "/" not in reference:
        return f"docker.io/library/{reference}"
    return reference if "." in first else f"docker.io/{reference}"


@lru_cache(maxsize=1)
def load_catalog() -> Catalog:
    text = resources.files(__package__).joinpath("data/catalog.json").read_text(encoding="utf-8")
    return Catalog(json.loads(text))
