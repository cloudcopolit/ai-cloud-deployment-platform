"""Submodules of a commit, added to the source a build gets. The hosts' archives leave them out.

A repository names its submodules itself, so its word is not enough to read a private one: they
are fetched without any credential, which reaches public repositories only."""

from __future__ import annotations

import configparser
import posixpath
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.core.errors import CloudPilotError, RepositoryNotFound
from app.integrations.code import CodeClient, Host
from app.integrations.github_app import GitHubClient
from app.models import Repository
from app.modules.code import service as code
from app.modules.repositories.hosts import address_of

MAX_SUBMODULES = 10
MAX_LIST_BYTES = 64_000


@dataclass(frozen=True)
class Submodules:
    archives: dict[str, Path] = field(default_factory=dict)  # path in the repository -> archive
    missing: dict[str, str] = field(default_factory=dict)  # path -> why


def _addresses(text: str) -> dict[str, str]:
    """Path and address of each submodule in a ``.gitmodules`` file."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        # git indents the options, which this parser would read as continued lines
        parser.read_string("\n".join(line.strip() for line in text.splitlines()))
    except configparser.Error:
        return {}
    sections = [parser[name] for name in parser.sections()]
    return {s["path"].strip("/"): s["url"] for s in sections if s.get("path") and s.get("url")}


def _repository(address: str, repository: Repository) -> tuple[Host, str, str]:
    if address.startswith(("./", "../")):  # relative to this repository's own address
        path = posixpath.normpath(posixpath.join(repository.owner, repository.name, address))
        site = settings.gitlab_url if repository.host == "GITLAB" else "https://github.com"
        address = f"{site}/{path}"
    return address_of(address)


def fetch(
    client: CodeClient,
    github: GitHubClient,
    repository: Repository,
    sha: str,
    folder: Path,
    max_bytes: int,
) -> Submodules:
    """Archives of the submodules at the commits this commit points to, together no larger than
    ``max_bytes``. One that cannot be read is named and left out: the build may not need it."""
    owner, name = repository.owner, repository.name
    try:
        text = client.read_file(owner, name, sha, ".gitmodules", MAX_LIST_BYTES)
    except RepositoryNotFound:
        return Submodules()
    addresses = _addresses(text.decode("utf-8", "replace"))
    commits = client.get_tree(owner, name, sha).submodules
    found = Submodules()
    left = max_bytes
    for number, (path, address) in enumerate(sorted(addresses.items())):
        commit = commits.get(path)
        if commit is None:
            continue  # listed, but not part of this commit
        if number >= MAX_SUBMODULES:
            found.missing[path] = f"only the first {MAX_SUBMODULES} are fetched"
            continue
        target = folder / f"submodule-{number}.tar.gz"
        try:
            host, *theirs = _repository(address, repository)
            stranger: CodeClient = code.client_with(None) if host == "GITLAB" else github
            left -= stranger.download_archive(
                theirs[0], theirs[1], commit, target, left, public_only=True
            )
        except RepositoryNotFound:
            found.missing[path] = "it is not a public repository"
        except CloudPilotError as exc:
            found.missing[path] = exc.message
        else:
            found.archives[path] = target
    return found
