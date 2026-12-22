"""Source of one commit, repacked for the build: the repository without its wrapper folder, plus
the files CloudPilot generated. Archives are data: nothing is extracted to disk or executed."""

from __future__ import annotations

import gzip
import hashlib
import io
import tarfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO

MAX_FILES = 100_000


class UnsafeArchive(ValueError):
    """The archive has an entry that would leave the folder it is extracted to."""


@dataclass(frozen=True)
class Packed:
    sha256: str
    size: int
    files: int


def _inside(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return bool(parts) and not path.startswith("/") and ".." not in parts


def _entries(source: IO[bytes]) -> Iterator[tuple[tarfile.TarInfo, IO[bytes] | None]]:
    """Members below the archive's single top folder, with harmless metadata."""
    with tarfile.open(fileobj=source, mode="r|gz") as archive:
        for member in archive:
            _, _, path = member.name.partition("/")
            if not path or not (member.isfile() or member.isdir() or member.issym()):
                continue  # the top folder itself, devices, hard links
            if not _inside(path):
                raise UnsafeArchive(f"unsafe path in the archive: {path[:200]}")
            if member.issym():
                target = PurePosixPath(path).parent / member.linkname
                if member.linkname.startswith("/") or not _stays_inside(target):
                    continue  # points outside the repository: useless in a build
            clean = tarfile.TarInfo(path)
            clean.type, clean.size, clean.linkname = member.type, member.size, member.linkname
            clean.mode = 0o755 if member.mode & 0o100 or member.isdir() else 0o644
            yield clean, archive.extractfile(member) if member.isfile() else None


def _stays_inside(path: PurePosixPath) -> bool:
    depth = 0
    for part in path.parts:
        depth += -1 if part == ".." else (0 if part == "." else 1)
        if depth < 0:
            return False
    return True


def pack(source: Path, destination: Path, files: Mapping[str, str]) -> Packed:
    """Repack ``source`` (a .tar.gz from GitHub) with ``files`` added or replaced. Timestamps are
    dropped, so the same commit and files always give the same bytes."""
    count = 0
    with (
        source.open("rb") as raw,
        destination.open("wb") as out,
        gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as archive,
    ):
        for member, content in _entries(raw):
            if member.name in files:
                continue
            count += 1
            if count > MAX_FILES:
                raise UnsafeArchive(f"the repository has more than {MAX_FILES} files")
            archive.addfile(member, content)
        for path, text in sorted(files.items()):
            if not _inside(path):
                raise UnsafeArchive(f"unsafe path for a generated file: {path[:200]}")
            data = text.encode()
            member = tarfile.TarInfo(path)
            member.size, member.mode = len(data), 0o644
            archive.addfile(member, io.BytesIO(data))
            count += 1
    digest = hashlib.sha256()
    with destination.open("rb") as packed:
        while chunk := packed.read(1 << 20):
            digest.update(chunk)
    return Packed(digest.hexdigest(), destination.stat().st_size, count)
