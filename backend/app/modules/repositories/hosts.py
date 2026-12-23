"""With which key CloudPilot opens which repository (ADR-082). Everything that reads code or writes
back goes through here: the App's key opens every repository on which anybody installed it, so it
is used only where a person showed that the repository is open to them."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.errors import RepositoryNotFound
from app.integrations.github_app import GitHubClient, May, RepoInfo
from app.models import Repository, User


def client_for(db: Session, github: GitHubClient, repository: Repository) -> GitHubClient:
    may: May | None = repository.proven  # type: ignore[assignment]
    return github.with_app(may)


def not_found(owner: str, name: str) -> RepositoryNotFound:
    return RepositoryNotFound(
        f"Repository {owner}/{name} was not found, or you may not read it. For a private one, "
        "install the CloudPilot GitHub App on it and sign in with a GitHub account that can read "
        "it."
    )


def open_for(
    github: GitHubClient, user: User, owner: str, name: str
) -> tuple[RepoInfo, May | None]:
    """A repository as this person may see it. One that is private and not theirs to read is as
    unknown as one that does not exist."""
    may = github.permission_of(owner, name, login=user.github_login, github_id=user.github_user_id)
    info = github.with_app(may).get_repository(owner, name)
    if info.private and may is None:
        # the token of this installation can read it, and that proves nothing about the person
        raise not_found(owner, name)
    return info, may
