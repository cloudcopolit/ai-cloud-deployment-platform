"""GitHub webhook handling. The payload is untrusted: it is only used after the HMAC signature
matched, every field is validated, and only commit metadata is stored. A push starts a delivery
only for environments whose admin turned that on (ADR-050)."""

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.github_app import CommitInfo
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


def handle_push(db: Session, payload: dict[str, Any]) -> int:
    """Record pushed commits on every connected repository whose deployment branch was pushed,
    or a branch that an environment follows, and start the deliveries of those environments.
    Idempotent: a redelivered event inserts nothing new. Returns the number of commits seen."""
    repository = payload.get("repository")
    ref = payload.get("ref")
    if not isinstance(repository, dict) or not isinstance(ref, str):
        return 0
    if not ref.startswith("refs/heads/"):
        return 0  # tags are ignored
    branch_name = ref.removeprefix("refs/heads/")
    github_id = str(repository.get("id", ""))
    raw_commits = payload.get("commits")
    if not isinstance(raw_commits, list):
        return 0
    # the newest are last; going back to an older commit pushes none, but names the head
    newest = [*raw_commits[-MAX_COMMITS_PER_PUSH:], payload.get("head_commit")]
    parsed = {c.sha: c for c in map(_commit_from_payload, newest) if c}
    commits = list(parsed.values())
    if not github_id or not commits:
        return 0

    head = str(payload.get("after") or "")
    seen = 0
    # The same GitHub repository may be connected to several projects (Q-3).
    # Of a private one only those hear that somebody who may read it connected (ADR-082).
    known = select(Repository).where(Repository.github_repository_id == github_id)
    if repository.get("private") is not False:
        known = known.where(Repository.proven.is_not(None))
    for repo in db.scalars(known):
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
        pushed = next((row for row in rows if row.sha == head), None)
        if followed and pushed is not None:
            follow_push(db, repo, branch_name, pushed)
    db.commit()
    return seen


def handle_pull_request(db: Session, payload: dict[str, Any]) -> int:
    """Something changed about a pull request: look at all of them soon. Nothing of the message is
    used but which repository it is about."""
    repository = payload.get("repository")
    github_id = str(repository.get("id", "")) if isinstance(repository, dict) else ""
    projects = select(Repository.project_id).where(Repository.github_repository_id == github_id)
    rows = db.scalars(
        select(Environment).where(
            Environment.project_id.in_(projects),
            Environment.archived_at.is_(None),
            Environment.previews["on"].as_boolean(),
        )
    ).all()
    for row in rows:
        row.previews_checked_at = None
    db.commit()
    return len(rows)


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
