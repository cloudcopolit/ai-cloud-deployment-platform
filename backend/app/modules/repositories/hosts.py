"""With which key CloudPilot opens which repository (ADR-082, ADR-083). Everything that reads code
or writes back goes through here. The GitHub App's key opens every repository on which anybody
installed it, so it is used only where a person showed that the repository is open to them. At
GitLab the key is that person's own account."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest, RepositoryNotFound
from app.integrations.code import CodeClient, Host, May, RepoInfo
from app.integrations.github_app import GitHubClient, parse_repository_url
from app.integrations.gitlab import not_found as not_at_gitlab
from app.models import Repository, User
from app.modules.code import service as code

_PATH = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_.][A-Za-z0-9_.-]*)+")


@dataclass(frozen=True)
class Opened:
    """A repository as one person may see it."""

    host: Host
    client: CodeClient
    info: RepoInfo
    may: May | None  # what they may do there; None: no more than everybody
    connection_id: uuid.UUID | None = None


def client_for(db: Session, github: GitHubClient, repository: Repository) -> CodeClient:
    if repository.host == "GITLAB":
        return code.client_by_id(db, repository.connection_id)
    may: May | None = repository.proven  # type: ignore[assignment]
    return github.with_app(may)


def address_of(url: str) -> tuple[Host, str, str]:
    """Where it is, its owner or groups, and its name."""
    site = urlsplit(settings.gitlab_url)
    given = url.strip().rstrip("/")
    for start in (f"https://{site.netloc}/", f"http://{site.netloc}/", f"git@{site.hostname}:"):
        if given.lower().startswith(start.lower()):
            # what follows "/-/" is a page of the project
            path = given[len(start) :].split("/-/", 1)[0].removesuffix("/-").removesuffix(".git")
            if len(path) > 500 or not _PATH.fullmatch(path) or ".." in path.split("/"):
                raise BadRequest(
                    f"Not the address of a project. Use {settings.gitlab_url}/<group>/<project>.",
                    details={"field": "url"},
                )
            owner, _, name = path.rpartition("/")
            return "GITLAB", owner, name
    owner, name = parse_repository_url(url)
    return "GITHUB", owner, name


def not_found(host: str, owner: str, name: str) -> RepositoryNotFound:
    if host == "GITLAB":
        return not_at_gitlab(f"{owner}/{name}")
    return RepositoryNotFound(
        f"Repository {owner}/{name} was not found, or you may not read it. For a private one, "
        "install the CloudPilot GitHub App on it and sign in with a GitHub account that can read "
        "it."
    )


def open_for(
    db: Session,
    github: GitHubClient,
    user: User,
    team_id: uuid.UUID,
    host: Host,
    owner: str,
    name: str,
) -> Opened:
    """One that is private and not theirs to read is as unknown as one that does not exist."""
    if host == "GITLAB":
        connection = code.mine(db, team_id, user)
        gitlab = code.client_of(connection)
        may = gitlab.permission_of(owner, name) if connection else None
        opened = Opened(
            host,
            gitlab,
            gitlab.get_repository(owner, name),
            may,
            connection.id if connection else None,
        )
    else:
        login, number = user.github_login, user.github_user_id
        may = github.permission_of(owner, name, login=login, github_id=number)
        client = github.with_app(may)
        opened = Opened(host, client, client.get_repository(owner, name), may)
    if opened.info.private and may is None:
        # the token of this installation may read it, and that proves nothing about the person
        raise not_found(host, owner, name)
    return opened
