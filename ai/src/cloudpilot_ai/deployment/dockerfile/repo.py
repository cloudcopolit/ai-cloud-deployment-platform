"""Read-only view of one service inside a repository snapshot. Paths are relative to the
service directory, which is also the Docker build context."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from cloudpilot_ai.contracts import Evidence, ServiceType


@dataclass(frozen=True)
class ServiceInput:
    """What the analysis already knows about the service."""

    name: str
    root: str = "."
    language: str | None = None
    framework: str | None = None
    service_type: ServiceType | None = None
    port: int | None = None
    health: str | None = None
    static_site: bool = False
    needs_build: bool = False


@dataclass(frozen=True)
class RepoView:
    """Files of the whole repository (path -> text) plus every listed path."""

    files: Mapping[str, str]
    paths: frozenset[str]
    hashes: Mapping[str, str]
    root: str = "."
    env_names: frozenset[str] = field(default_factory=frozenset)

    def _full(self, path: str) -> str:
        return path if self.root in {"", "."} else f"{self.root}/{path}"

    def read(self, path: str) -> str | None:
        return self.files.get(self._full(path))

    def exists(self, path: str) -> bool:
        return self._full(path) in self.paths

    def has_dir(self, directory: str) -> bool:
        prefix = self._full(directory).rstrip("/") + "/"
        return any(p.startswith(prefix) for p in self.paths)

    def parent_with(self, *names: str) -> str | None:
        """Nearest folder above the service that holds one of the files, if any."""
        folder = self.root
        while folder not in {"", "."}:
            folder = folder.rpartition("/")[0] or "."
            prefix = "" if folder == "." else f"{folder}/"
            if any(f"{prefix}{name}" in self.paths for name in names):
                return folder
        return None

    def listing(self) -> list[str]:
        """Every listed path under the service, relative and sorted."""
        if self.root in {"", "."}:
            return sorted(self.paths)
        prefix = f"{self.root}/"
        return sorted(p.removeprefix(prefix) for p in self.paths if p.startswith(prefix))

    def sources(self, *suffixes: str) -> list[tuple[str, str]]:
        """Readable files with one of the suffixes, shallow paths first."""
        found = [p for p in self.listing() if p.endswith(suffixes) and self.read(p) is not None]
        found.sort(key=lambda p: (p.count("/"), p))
        return [(p, self.read(p) or "") for p in found]

    def json(self, path: str) -> dict[str, Any]:
        try:
            data = json.loads(self.read(path) or "{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def toml(self, path: str) -> dict[str, Any]:
        try:
            return tomllib.loads(self.read(path) or "")
        except tomllib.TOMLDecodeError:
            return {}

    def evidence(self, path: str, detector: str, needle: str | None = None) -> Evidence:
        text = self.read(path) or ""
        index = text.find(needle) if needle else -1
        line = text.count("\n", 0, index) + 1 if index >= 0 else None
        return Evidence(
            file_path=self._full(path)[:1024],
            line_start=line,
            line_end=line,
            detector=detector,
            content_sha256=self.hashes.get(self._full(path), "0" * 64),
        )

    def procfile(self, process: str) -> str | None:
        match = re.search(rf"^{re.escape(process)}:\s*(\S.*)$", self.read("Procfile") or "", re.M)
        return match.group(1).strip() if match else None

    def tool_version(self, *names: str) -> str | None:
        """Version from ``.tool-versions`` (asdf, mise)."""
        for line in (self.read(".tool-versions") or "").splitlines():
            fields = line.split("#", 1)[0].split()
            if len(fields) >= 2 and fields[0] in names:
                return fields[1]
        return None
