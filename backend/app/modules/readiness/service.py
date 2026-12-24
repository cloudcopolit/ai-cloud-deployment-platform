"""What has to change in a customer's repository so that it runs in the cloud, as files a person
reads, and as a pull request when they want one. Fixed rules write the changes; the code is read
again from the exact commit and kept nowhere. Merging is up to them."""

from __future__ import annotations

import difflib
import posixpath
import uuid
from typing import Any

from cloudpilot_ai.analysis.repair import Change, as_text, repair
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest, CloudPilotError, Conflict, NotFound
from app.core.permissions import get_project_for_user
from app.core.ratelimit import limit_team
from app.integrations.code import CodeClient
from app.integrations.github_app import GitHubClient
from app.models import Branch, Commit, Project, Repository, RepositoryAnalysis, User
from app.modules.readiness.schemas import (
    LineChange,
    Proposal,
    ProposedFile,
    PullRequestCreate,
    PullRequestCreated,
)
from app.modules.repositories.hosts import client_for
from app.modules.terraform.service import code_of_design

MOST_FILES, MOST_BYTES = 20, 300_000
FOLDER = "infrastructure"

_Made = dict[str, tuple[ProposedFile, str]]  # path -> what people see, and the whole file


def _found(
    db: Session, analysis_id: uuid.UUID, user: User, permission: str = "view"
) -> tuple[RepositoryAnalysis, Repository, Project]:
    analysis = db.get(RepositoryAnalysis, analysis_id)
    repository = db.get(Repository, analysis.repository_id) if analysis else None
    if analysis is None or repository is None or not analysis.analysis_data:
        raise NotFound("Analysis not found.")
    project = get_project_for_user(db, user, repository.project_id, permission)  # type: ignore[arg-type]
    return analysis, repository, project


def _patch(path: str, before: str, after: str) -> str:
    old = f"a/{path}" if before else "/dev/null"
    lines = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True), old, f"b/{path}"
    )
    return "".join(lines)


def _fixes(report: dict[str, Any], client: CodeClient, repo: Repository, sha: str) -> _Made:
    """Several findings may be about one file: each works on what the one before left."""
    texts: dict[str, tuple[str, str]] = {}  # as it is, as it would be
    changes: dict[str, list[Change]] = {}
    why: dict[str, list[str]] = {}
    for finding in report.get("warnings", []):
        evidence = finding.get("evidence") or []
        if not finding.get("about") or not evidence or len(texts) >= MOST_FILES:
            continue
        path = evidence[0]["file_path"]
        if path not in texts:
            try:
                raw = client.read_file(repo.owner, repo.name, sha, path, MOST_BYTES)
                text = raw.decode("utf-8")
            except (CloudPilotError, UnicodeDecodeError):  # too large, or no text
                continue
            texts[path] = (text, text)
        if (made := repair(path, texts[path][1], finding["about"])) is None:
            continue
        texts[path] = (texts[path][0], made[0])
        changes.setdefault(path, []).extend(made[1])
        why.setdefault(path, []).append(str(finding["message"]))
    return {
        path: (
            ProposedFile(
                path=path,
                kind="fix",
                why=" ".join(why[path]),
                lines=[LineChange(**vars(c) | {"path": None}) for c in changes[path]],
                patch=_patch(path, *texts[path]),
            ),
            texts[path][1],
        )
        for path in changes
    }


def _dockerfiles(report: dict[str, Any]) -> _Made:
    """The files CloudPilot builds with today, for whoever wants to keep and change them."""
    found: _Made = {}
    for made in report.get("dockerfiles", []):
        folder = "" if made["path"] == "." else made["path"]
        path = posixpath.join(folder, "Dockerfile")
        why = f"CloudPilot builds {made['service']} with this file, because it has none of its own."
        shown = ProposedFile(
            path=path, kind="dockerfile", why=why, patch=_patch(path, "", made["dockerfile"])
        )
        found[path] = (shown, made["dockerfile"])
        # with a context above the service the list of what stays out belongs up there
        if made.get("context") in (None, made["path"]) and made["dockerignore"]:
            beside = f"{path}.dockerignore"
            shown = ProposedFile(
                path=beside,
                kind="dockerfile",
                why="What stays out of the build.",
                patch=_patch(beside, "", made["dockerignore"]),
            )
            found[beside] = (shown, made["dockerignore"])
    return found


def _made(
    db: Session, github: GitHubClient, analysis: RepositoryAnalysis, repository: Repository
) -> tuple[_Made, CodeClient, str]:
    commit = db.get(Commit, analysis.commit_id)
    if commit is None:
        raise NotFound("Analysis not found.")
    report, client = analysis.analysis_data or {}, client_for(db, github, repository)
    made = _fixes(report, client, repository, commit.sha) | _dockerfiles(report)
    return made, client, commit.sha


def _branch(db: Session, repository: Repository) -> str:
    chosen = select(Branch.name).where(
        Branch.repository_id == repository.id, Branch.is_deployment_branch
    )
    return db.scalar(chosen.limit(1)) or repository.default_branch


def _why_not(repository: Repository, client: CodeClient) -> str | None:
    if not isinstance(client, GitHubClient):
        return "CloudPilot opens pull requests at GitHub only, for now. Take the patch instead."
    if repository.proven != "WRITE":
        return (
            "Nobody who may write to this repository connected it, so CloudPilot does not either. "
            "Take the patch instead, or connect it again with GitHub."
        )
    if not client.may_propose():
        return (
            "The GitHub App may only read. Whoever looks after it can allow “Contents” and “Pull "
            "requests” to be written; until then take the patch."
        )
    return None


def read(db: Session, github: GitHubClient, analysis_id: uuid.UUID, user: User) -> Proposal:
    analysis, repository, _ = _found(db, analysis_id, user)
    made, client, _ = _made(db, github, analysis, repository)
    fixed = {path for path, (file, _) in made.items() if file.kind == "fix"}
    left = [
        str(w["message"])
        for w in (analysis.analysis_data or {}).get("warnings", [])
        if w.get("about") and w["evidence"][0]["file_path"] not in fixed
    ]
    why_not = _why_not(repository, client)
    return Proposal(
        files=[file for file, _ in made.values()],
        left=left,
        into=_branch(db, repository),
        can_open=why_not is None,
        why_not=why_not,
    )


def open_pull_request(
    db: Session,
    github: GitHubClient,
    analysis_id: uuid.UUID,
    user: User,
    data: PullRequestCreate,
    request: Request | None = None,
) -> PullRequestCreated:
    analysis, repository, project = _found(db, analysis_id, user, "develop")
    made, client, sha = _made(db, github, analysis, repository)
    if unknown := set(data.paths) - made.keys():
        raise BadRequest(f"CloudPilot proposes no change of {', '.join(sorted(unknown))}.")
    files = {path: made[path][1] for path in data.paths}
    if data.infrastructure is not None:
        design = data.infrastructure
        code = code_of_design(db, design.architecture_id, design.version_number, user)
        files |= {f"{FOLDER}/{file.path}": file.content for file in code.files}
    if not files:
        raise BadRequest("Choose at least one file.")
    if reason := _why_not(repository, client):
        raise Conflict(reason)
    limit_team(db, project.team_id, "pull_requests")
    assert isinstance(client, GitHubClient)  # noqa: S101 - or there is a reason above
    url = client.propose(
        repository.owner,
        repository.name,
        sha=sha,
        into=_branch(db, repository),
        branch=f"cloudpilot/ready-{sha[:7]}-{uuid.uuid4().hex[:4]}",
        files=files,
        title="Make it ready for the cloud" if data.paths else "Add the infrastructure as code",
        body=_words(made, data),
    )
    if url is None:
        raise Conflict("GitHub did not take the pull request. Take the patch instead.")
    audit.record(
        db,
        action="PULL_REQUEST_OPENED",
        team_id=project.team_id,
        actor_user_id=user.id,
        target_type="repository",
        target_id=str(repository.id),
        request=audit.request_info(request),
        details={"url": url, "files": sorted(files)[:60]},
    )
    db.commit()
    return PullRequestCreated(url=url)


def _words(made: _Made, data: PullRequestCreate) -> str:
    chosen = [made[path][0] for path in data.paths]
    parts = []
    if fixes := [f for f in chosen if f.kind == "fix"]:
        lines = [Change(f.path, c.line, c.before, c.after, c.reads) for f in fixes for c in f.lines]
        parts.append("**Addresses that exist only on a developer's machine**\n\n" + as_text(lines))
    if any(f.kind == "dockerfile" for f in chosen):
        parts.append(
            "**Dockerfiles**: the ones CloudPilot builds with today. From now on they are yours, "
            "and it uses them as they are here."
        )
    if data.infrastructure is not None:
        parts.append(f"**`{FOLDER}/`**: the infrastructure as OpenTofu code. Its README says how.")
    parts.append(
        "Fixed rules wrote these changes, no language model. Nothing is deployed by merging them "
        "unless you turned on delivery for this branch."
    )
    return "\n\n".join(parts)
