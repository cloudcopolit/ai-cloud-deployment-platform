"""The source of one commit, ready to build: fetched from its host with its submodules and repacked
with CloudPilot's files. The same commit and recipes always give the same bytes, so a server can
compare what it receives with the plan somebody approved."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.deploy import source
from app.integrations.github_app import GitHubClient
from app.jobs import submodules
from app.models import Repository
from app.modules.repositories.hosts import client_for


@dataclass(frozen=True)
class Archive:
    path: Path
    packed: source.Packed
    submodules: list[str]
    missing_submodules: dict[str, str]  # path -> why


def build(
    db: Session,
    github: GitHubClient,
    repository: Repository,
    commit_sha: str,
    recipes: Sequence[dict[str, Any]],
    folder: Path,
) -> Archive:
    """Raises CloudPilotError when the host does not give the source, UnsafeArchive when the
    archive must not be used."""
    files = {path: text for recipe in recipes for path, text in recipe["files"].items()}
    fetched, packed = folder / "fetched.tar.gz", folder / "source.tar.gz"
    address, most = (repository.owner, repository.name), settings.source_archive_max_mb * 10**6
    client = client_for(db, github, repository)
    size = client.download_archive(*address, commit_sha, fetched, most)
    extra = submodules.fetch(client, github, repository, commit_sha, folder, most - size)
    result = source.pack(fetched, packed, files, extra.archives)
    return Archive(packed, result, sorted(extra.archives), extra.missing)
