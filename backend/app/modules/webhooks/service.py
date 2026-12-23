"""What GitHub and GitLab tell us. The payload is untrusted: it is only used after its signature
or secret matched, every field is validated, and only commit metadata is stored. A push starts a
delivery only for environments whose admin turned that on (ADR-050)."""

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.one_time_secrets import digest
from app.integrations.code import CommitInfo
from app.models import Branch, Environment, Repository
from app.modules.delivery.service import follow_push
from app.modules.repositories.service import upsert_commits

MAX_COMMITS_PER_PUSH = 100


def _str(value: object, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) and value else None


def _commit_from_payload(raw: object) -> CommitInfo | None:
    if not isinstance(raw, dict):
        return None
    sha = raw.get("id")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha):
        return None
    author = raw.get("author")
    author = author if isinstance(author, dict) else {}
    timestamp = raw.get("timestamp")
    try:
        committed_at = (
            datetime.fromisoformat(timestamp).astimezone(UTC)
            if isinstance(timestamp, str)
            else datetime.now(UTC)
        )
    except ValueError:
        committed_at = datetime.now(UTC)
    return CommitInfo(
        sha=sha.lower(),
        message=_str(raw.get("message"), 4000) or "",
        author_name=_str(author.get("name"), 255),
        committed_at=committed_at,
    )


def _pushed(payload: dict[str, Any]) -> tuple[str, str, list[CommitInfo]] | None:
    """Branch, its new head, and the commits. GitHub and GitLab write these alike."""
    ref, raw = payload.get("ref"), payload.get("commits")
    if not isinstance(ref, str) or not isinstance(raw, list):
        return None
    if not ref.startswith("refs/heads/"):
        return None  # tags are ignored
    # the newest are last; going back to an older commit pushes none, but GitHub names the head
    newest = [*raw[-MAX_COMMITS_PER_PUSH:], payload.get("head_commit")]
    parsed = {c.sha: c for c in map(_commit_from_payload, newest) if c}
    return ref.removeprefix("refs/heads/"), str(payload.get("after") or ""), list(parsed.values())


def _take_push(db: Session, repositories: Iterable[Repository], payload: dict[str, Any]) -> int:
    """Record pushed commits on every one of these repositories whose deployment branch was pushed,
    or a branch that an environment follows, and start the deliveries of those environments.
    Idempotent: a redelivered event inserts nothing new. Returns the number of commits seen."""
    pushed = _pushed(payload)
    if pushed is None:
        return 0
    branch_name, head, commits = pushed
    seen = 0
    for repo in repositories if commits else ():
        branch = db.scalar(
            select(Branch).where(Branch.repository_id == repo.id, Branch.name == branch_name)
        )
        followed = _is_followed(db, repo, branch_name)
        if branch is None and followed:  # a branch that is new since the last sync
            branch = Branch(repository_id=repo.id, name=branch_name)
            db.add(branch)
            db.flush()
        if branch is None or not (branch.is_deployment_branch or followed):
            continue
        rows = upsert_commits(db, repo, branch, commits)
        seen += len(rows)
        newest = next((row for row in rows if row.sha == head), None)
        if followed and newest is not None:
            follow_push(db, repo, branch_name, newest)
    db.commit()
    return seen


def _look_at_pull_requests(db: Session, repositories: Iterable[Repository]) -> int:
    """Something changed about a pull request: look at all of them soon. Nothing of the message is
    used but which repository it is about."""
    rows = db.scalars(
        select(Environment).where(
            Environment.project_id.in_([repo.project_id for repo in repositories]),
            Environment.archived_at.is_(None),
            Environment.previews["on"].as_boolean(),
        )
    ).all()
    for row in rows:
        row.previews_checked_at = None
    db.commit()
    return len(rows)


# ───────────────────────── GitHub: one secret for the App ─────────────────────────
def _at_github(db: Session, payload: dict[str, Any]) -> list[Repository]:
    """The same repository may be connected to several projects (Q-3). Of a private one only those
    hear that somebody who may read it connected (ADR-082)."""
    said = payload.get("repository")
    if not isinstance(said, dict) or not said.get("id"):
        return []
    known = select(Repository).where(
        Repository.host == "GITHUB", Repository.host_repository_id == str(said["id"])
    )
    if said.get("private") is not False:
        known = known.where(Repository.proven.is_not(None))
    return list(db.scalars(known))


def handle_push(db: Session, payload: dict[str, Any]) -> int:
    return _take_push(db, _at_github(db, payload), payload)


def handle_pull_request(db: Session, payload: dict[str, Any]) -> int:
    return _look_at_pull_requests(db, _at_github(db, payload))


# ───────────────────────── GitLab: one secret for each repository ─────────────────────────
def handle_gitlab(db: Session, payload: dict[str, Any], secret: str) -> bool:
    """False: nobody here gave GitLab this secret for this project."""
    said = payload.get("project")
    number = said.get("id") if isinstance(said, dict) else None
    repositories = list(
        db.scalars(
            select(Repository).where(
                Repository.host == "GITLAB",
                Repository.host_repository_id == str(number),
                Repository.hook_secret_hash == digest(secret),
            )
        )
    )
    if not repositories:
        return False
    kind = payload.get("object_kind")
    if kind == "push":
        _take_push(db, repositories, payload)
    elif kind == "merge_request":
        _look_at_pull_requests(db, repositories)
    return True


def _is_followed(db: Session, repo: Repository, branch: str) -> bool:
    """An environment of the project deploys the pushes of this branch."""
    return (
        db.scalar(
            select(Environment.id)
            .where(
                Environment.project_id == repo.project_id,
                Environment.archived_at.is_(None),
                Environment.delivery["on_push"].as_boolean(),
                Environment.delivery["branch"].as_string() == branch,
            )
            .limit(1)
        )
        is not None
    )
