"""Version-aware incremental parsing cache keyed by (file_path, sha256, parser_version)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0


class ArtifactCache:
    """In-memory content-addressed parse cache avoiding redundant re-parsing."""

    def __init__(self) -> None:
        self._store: dict[tuple[str, str, str], object] = {}
        self.stats = CacheStats()

    def get_or_parse(
        self,
        *,
        path: str,
        content_sha256: str,
        parser_version: str,
        parse_fn: Callable[[], T],
    ) -> T:
        key = (path, content_sha256, parser_version)
        if key in self._store:
            self.stats.hits += 1
            return self._store[key]  # type: ignore[return-value]
        self.stats.misses += 1
        value = parse_fn()
        self._store[key] = value
        return value

    def clear(self) -> None:
        self._store.clear()
        self.stats = CacheStats()
