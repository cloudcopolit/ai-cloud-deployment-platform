"""Bounded, read-only view of one repository commit (06 §4.2 steps B-D).

Files are fetched as bytes and decoded as text. Nothing is executed, imported or evaluated.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import posixpath
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from cloudpilot_ai.analysis.files import (
    LANGUAGE_BY_EXT,
    Kind,
    classify,
    is_skipped,
    read_priority,
)
from cloudpilot_ai.contracts import ErrorCode, Stage
from cloudpilot_ai.errors import AgentError, Budget
from cloudpilot_ai.ports import RepositoryGateway

MAX_FILE_BYTES = 256_000
MAX_LOCKFILE_BYTES = 1_500_000  # they are long, and some say which release of a language fits
MAX_SOURCE_FILES = 200  # source files sampled for env-var, port and route references
# file names that usually carry ports, env reads, routes or the start-up code
SIGNAL_NAME = re.compile(
    r"(?i)^(main|server|app|index|config|settings|application|bootstrap|routes?|urls|"
    r"[\w.-]*(config|health|status|probe)[\w.-]*)\.(py|[cm]?[jt]sx?|go|java|kt|rb|php|rs)$"
)
READ_WORKERS = 8
MAX_NAMED_FILES = 80  # read because another file names them


@dataclass
class Snapshot:
    files: dict[str, str]  # path -> decoded text of every file that was read
    kinds: dict[str, Kind]  # path -> kind, for every listed (non-skipped) file
    hashes: dict[str, str]  # path -> sha256 of the bytes that were read
    language_bytes: Counter[str] = field(default_factory=Counter)
    listed: int = 0
    skipped: int = 0  # listed but not read (generated, binary, over budget)
    skip_reasons: dict[str, int] = field(default_factory=dict)
    skipped_samples: dict[str, list[str]] = field(default_factory=dict)
    truncated: bool = False  # listing incomplete or a limit was hit
    unreadable: list[str] = field(default_factory=list)
    # one more file, when another one names it; a listing has thousands that say nothing
    reader: Callable[[str], str | None] | None = None
    fetched: int = 0

    def text(self, path: str) -> str | None:
        """Text of a file, read now if it was not: what Compose mounts or takes variables from."""
        if path in self.files:
            return self.files[path]
        if self.reader is None or path not in self.kinds or self.fetched >= MAX_NAMED_FILES:
            return None
        self.fetched += 1
        text = self.reader(path)
        if text is not None:
            self.files[path] = text
            self.hashes[path] = hashlib.sha256(text.encode()).hexdigest()
        return text

    def of_kind(self, *kinds: Kind) -> list[str]:
        return sorted(p for p, k in self.kinds.items() if k in kinds and p in self.files)

    def exists(self, path: str) -> bool:
        return path in self.kinds

    def sha(self, path: str) -> str:
        return self.hashes.get(path) or hashlib.sha256(path.encode()).hexdigest()


def _most_bytes(kind: Kind) -> int:
    return MAX_LOCKFILE_BYTES if kind is Kind.LOCKFILE else MAX_FILE_BYTES


def _decode(data: bytes) -> str | None:
    if b"\x00" in data[:4096]:
        return None  # binary content behind a text-looking name
    return data.decode("utf-8", errors="replace")


def take_snapshot(
    repository: RepositoryGateway,
    *,
    budget: Budget,
    max_files: int,
    max_total_bytes: int,
) -> Snapshot:
    listing = repository.list_files()
    kinds: dict[str, Kind] = {}
    language_bytes: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    reason_samples: dict[str, list[str]] = {
        "binary_or_generated": [],
        "low_signal": [],
        "budget_or_unreadable": [],
    }

    def _record_skip(reason: str, file_path: str) -> None:
        reason_counts[reason] += 1
        if len(reason_samples[reason]) < 10:
            reason_samples[reason].append(file_path)

    for entry in listing.entries:
        path = entry.path
        if path.startswith("/") or ".." in path.split("/"):
            _record_skip("binary_or_generated", path)
            continue
        if is_skipped(path):
            _record_skip("binary_or_generated", path)
            continue
        kind = classify(path)
        kinds[path] = kind
        language = LANGUAGE_BY_EXT.get(posixpath.splitext(path)[1].lower())
        if language:
            language_bytes[language] += entry.size

    sizes = {e.path: e.size for e in listing.entries}
    priority: dict[str, int] = {}
    for p, k in kinds.items():
        order = read_priority(p, k)
        if sizes.get(p, 0) > _most_bytes(k):
            _record_skip("budget_or_unreadable", p)
        elif order is None:
            _record_skip("low_signal", p)
        else:
            priority[p] = order
    # Source files: likely config / entry / health files first, then shallow and small.
    all_sources = sorted(
        (p for p in priority if kinds[p] is Kind.SOURCE),
        key=lambda p: (not SIGNAL_NAME.search(p.rsplit("/", 1)[-1]), p.count("/"), sizes.get(p, 0)),
    )
    sources = all_sources[:MAX_SOURCE_FILES]
    for extra_src in all_sources[MAX_SOURCE_FILES:]:
        _record_skip("low_signal", extra_src)
    chosen = [p for p in priority if kinds[p] is not Kind.SOURCE] + sources
    chosen.sort(key=lambda p: (priority[p], p.count("/"), p))

    truncated = listing.truncated
    selected: list[str] = []
    total = 0
    for idx, path in enumerate(chosen):
        if len(selected) >= max_files or total + sizes.get(path, 0) > max_total_bytes:
            truncated = True
            for dropped in chosen[idx:]:
                _record_skip("budget_or_unreadable", dropped)
            break
        selected.append(path)
        total += sizes.get(path, 0)

    files: dict[str, str] = {}
    hashes: dict[str, str] = {}
    unreadable: list[str] = []

    def read(path: str) -> tuple[str, bytes | None]:
        budget.check(Stage.FETCH_REPOSITORY)
        try:
            return path, repository.read_file(path, _most_bytes(kinds[path]))
        except AgentError as exc:
            if exc.info.code in {ErrorCode.HOST_RATE_LIMITED, ErrorCode.HOST_UNAUTHORIZED}:
                raise
            return path, None
        except Exception:  # one unreadable file must not sink the analysis
            return path, None

    with concurrent.futures.ThreadPoolExecutor(max_workers=READ_WORKERS) as pool:
        for path, data in pool.map(read, selected):
            text = _decode(data) if data is not None else None
            if text is None:
                unreadable.append(path)
                _record_skip("budget_or_unreadable", path)
                continue
            files[path] = text
            hashes[path] = hashlib.sha256(data or b"").hexdigest()

    skip_reasons = {k: v for k, v in reason_counts.items() if v > 0}
    skipped_samples = {k: v for k, v in reason_samples.items() if v}
    return Snapshot(
        files=files,
        kinds=kinds,
        hashes=hashes,
        language_bytes=language_bytes,
        listed=len(listing.entries),
        skipped=sum(skip_reasons.values()),
        skip_reasons=skip_reasons,
        skipped_samples=skipped_samples,
        truncated=truncated,
        unreadable=unreadable,
        reader=lambda path: _decode(read(path)[1] or b""),
    )
