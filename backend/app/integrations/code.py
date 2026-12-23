"""What CloudPilot needs from wherever a repository lives. GitHub (github_app.py) and GitLab
(gitlab.py) answer with the same things, so nothing outside of these files knows the difference.
Everything is read; nothing here runs what it reads."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

Host = Literal["GITHUB", "GITLAB"]
HOST_NAMES: dict[str, str] = {"GITHUB": "GitHub", "GITLAB": "GitLab"}
# with what a repository was read; CONNECTION: with the account somebody connected
AccessMode = Literal["GITHUB_APP", "CONNECTION", "TOKEN", "ANONYMOUS"]
May = Literal["READ", "WRITE"]  # what a person may do in a repository, as its host says


@dataclass(frozen=True)
class RepoInfo:
    host_id: str  # its number there; names change
    owner: str  # at GitLab a group, with the groups above it: "shop/backend"
    name: str
    html_url: str
    default_branch: str
    private: bool
    size_kb: int
    access_mode: AccessMode


@dataclass(frozen=True)
class BranchInfo:
    name: str
    head_sha: str


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    message: str
    author_name: str | None
    committed_at: datetime


@dataclass(frozen=True)
class TreeEntry:
    path: str
    size: int
    sha: str


@dataclass(frozen=True)
class Tree:
    entries: list[TreeEntry]
    truncated: bool
    submodules: dict[str, str] = field(default_factory=dict)  # path -> commit


@dataclass(frozen=True)
class PullRequestInfo:
    """A merge request, at GitLab."""

    number: int
    title: str
    author: str | None
    branch: str
    head: str  # its newest commit
    into: str
    labels: tuple[str, ...]
    same_repository: bool  # False: the branch is in somebody's fork


@dataclass(frozen=True)
class CheckInfo:
    """One of the repository's own checks of a commit: an action, a job, or a status of another
    tool."""

    name: str
    state: Literal["pending", "passed", "failed"]


class CodeClient(Protocol):
    """Raises domain errors only: RepositoryNotFound also for what may not be seen."""

    def get_repository(self, owner: str, name: str) -> RepoInfo: ...

    def list_branches(self, owner: str, name: str) -> tuple[list[BranchInfo], bool]:
        """Branches, and whether the list was cut off."""
        ...

    def list_commits(
        self, owner: str, name: str, branch: str, limit: int = 20
    ) -> list[CommitInfo]: ...

    def get_commit(self, owner: str, name: str, ref: str) -> CommitInfo: ...

    def on_branch(self, owner: str, name: str, branch: str, sha: str) -> bool:
        """Whether the branch holds this commit, and not only some fork."""
        ...

    def open_pull_requests(self, owner: str, name: str) -> list[PullRequestInfo]:
        """The hundred that changed last, the newest first."""
        ...

    def get_tree(self, owner: str, name: str, sha: str) -> Tree:
        """Every regular file at a commit, and the submodules."""
        ...

    def read_file(self, owner: str, name: str, sha: str, path: str, max_bytes: int) -> bytes: ...

    def download_archive(
        self,
        owner: str,
        name: str,
        sha: str,
        destination: Path,
        max_bytes: int,
        *,
        public_only: bool = False,
    ) -> int:
        """Save the repository at one commit as a .tar.gz with one folder in it. ``public_only``
        asks as a stranger: for a repository that another one names."""
        ...

    def checks(self, owner: str, name: str, sha: str) -> list[CheckInfo]: ...

    def open_deployment(
        self,
        owner: str,
        name: str,
        sha: str,
        *,
        branch: str,
        environment: str,
        production: bool,
        temporary: bool = False,
    ) -> str | None:
        """Show a deployment on the page of the repository. None: CloudPilot may not."""
        ...

    def set_deployment_state(
        self,
        owner: str,
        name: str,
        deployment_id: str,
        *,
        state: str,
        description: str,
        log_url: str,
        url: str | None,
    ) -> bool: ...
