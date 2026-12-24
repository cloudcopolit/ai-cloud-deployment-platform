"""Source of one commit, repacked for the build: the repository without its wrapper folder, plus
the files CloudPilot generated. Archives are data: nothing is extracted to disk or executed."""

from __future__ import annotations

import copy
import gzip
import hashlib
import io
import tarfile
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO

MAX_FILES = 100_000
MAX_TEXT = 256_000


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


def _entries(
    source: IO[bytes], folder: str = ""
) -> Iterator[tuple[tarfile.TarInfo, IO[bytes] | None]]:
    """Members below the archive's single top folder, with harmless metadata, moved to
    ``folder``."""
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
            clean = tarfile.TarInfo(f"{folder}/{path}" if folder else path)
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


def _second_places(path: str, copies: Mapping[str, str]) -> list[str]:
    places = []
    for to, source in copies.items():
        if path == source:
            places.append(to)
        elif path.startswith(f"{source}/"):
            places.append(f"{to}/{path.removeprefix(source + '/')}")
    return places


def look_into(source: Path, wanted: Collection[str]) -> tuple[dict[str, str], set[str]]:
    """Texts of some files of an archive, and which of ``wanted`` are files at all."""
    texts, files = {}, set()
    with source.open("rb") as raw:
        for member, content in _entries(raw):
            if member.name in wanted and content is not None:
                files.add(member.name)
                if member.size <= MAX_TEXT:
                    texts[member.name] = content.read().decode("utf-8", errors="replace")
    return texts, files


def pack(
    source: Path,
    destination: Path,
    files: Mapping[str, str],
    submodules: Mapping[str, Path] | None = None,
    copies: Mapping[str, str] | None = None,
) -> Packed:
    """Repack ``source`` (a .tar.gz from GitHub) with ``files`` added or replaced and the archives
    of ``submodules`` at their paths. ``copies`` puts a file or a folder of the repository at a
    second place (to: from), where a build can see it. Timestamps are dropped, so the same commit
    and files always give the same bytes."""
    count = 0
    parts = [("", source), *sorted((submodules or {}).items())]
    for folder, _ in parts[1:]:
        if not _inside(folder):
            raise UnsafeArchive(f"unsafe path of a submodule: {folder[:200]}")
    with (
        destination.open("wb") as out,
        gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as archive,
    ):
        for folder, path_of_part in parts:
            with path_of_part.open("rb") as raw:
                for member, content in _entries(raw, folder):
                    places = _second_places(member.name, copies or {})
                    if member.name in files and not places:
                        continue
                    count += 1 + len(places)
                    if count > MAX_FILES:
                        raise UnsafeArchive(f"the repository has more than {MAX_FILES} files")
                    data = content.read() if places and content is not None else None
                    for place in places:
                        twin = copy.copy(member)
                        twin.name = place
                        archive.addfile(twin, io.BytesIO(data) if data is not None else None)
                    if member.name not in files:
                        archive.addfile(member, io.BytesIO(data) if data is not None else content)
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
