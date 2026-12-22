"""Fills an empty database with the history of many teams, so that the load test measures queries
on tables of a realistic size. Refuses any database whose name does not end in ``_load``.

    DATABASE_URL=postgresql+psycopg://…/cloudpilot_load python ../e2e/load/data.py   (from backend/)
"""

from __future__ import annotations

import sys
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import insert, text

from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models import (
    Architecture,
    ArchitectureVersion,
    AWSAccount,
    Branch,
    Commit,
    Deployment,
    DeploymentStep,
    Environment,
    Project,
    Repository,
    RepositoryAnalysis,
    Team,
    TeamMember,
    User,
)

TEAMS, PROJECTS, DEPLOYMENTS, BATCH = 500, 4, 15, 2000
STEPS = ("SOURCE", "BUILD", "PLAN", "POLICY_CHECK", "APPROVAL", "APPLY", "ROLLOUT", "HEALTH_CHECK")
START = datetime.now(UTC) - timedelta(days=120)

Rows = dict[type[Base], list[dict[str, Any]]]


def _team(number: int) -> Rows:
    user, team, account = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    rows: Rows = {
        User: [{"id": user, "github_user_id": f"load-{number}", "name": f"User {number}"}],
        Team: [{"id": team, "name": f"Team {number}"}],
        TeamMember: [{"team_id": team, "user_id": user, "role": "OWNER"}],
        AWSAccount: [
            {
                "id": account,
                "team_id": team,
                "aws_account_id": f"{number:012d}",
                "external_id": f"cp-load-{uuid.uuid4().hex}",
                "default_region": "eu-west-1",
                "status": "ACTIVE",
            }
        ],
    }
    for index in range(PROJECTS):
        for model, more in _project(team, account, number * PROJECTS + index).items():
            rows.setdefault(model, []).extend(more)
    return rows


def _project(team: uuid.UUID, account: uuid.UUID, number: int) -> Rows:
    project, repository = uuid.uuid4(), uuid.uuid4()
    branch, commit = uuid.uuid4(), uuid.uuid4()
    analysis, architecture, version = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    environments = {name: uuid.uuid4() for name in ("development", "production")}
    sha = f"{number:040x}"
    rows: Rows = {
        Project: [
            {"id": project, "team_id": team, "name": f"Project {number}", "status": "ACTIVE"}
        ],
        Repository: [
            {
                "id": repository,
                "project_id": project,
                "github_repository_id": str(number + 1),
                "owner": "load",
                "url": f"https://github.com/load/repo-{number}",
                "name": f"repo-{number}",
                "default_branch": "main",
            }
        ],
        Branch: [
            {
                "id": branch,
                "repository_id": repository,
                "name": "main",
                "is_deployment_branch": True,
            }
        ],
        Commit: [
            {
                "id": commit,
                "repository_id": repository,
                "branch_id": branch,
                "sha": sha,
                "message": "Load",
                "author_name": "Load",
                "committed_at": START,
            }
        ],
        RepositoryAnalysis: [
            {
                "id": analysis,
                "repository_id": repository,
                "commit_id": commit,
                "status": "SUCCESS",
                "analysis_data": {"summary": "x" * 4000},
            }
        ],
        Architecture: [
            {"id": architecture, "project_id": project, "name": "App", "status": "ACTIVE"}
        ],
        ArchitectureVersion: [
            {
                "id": version,
                "architecture_id": architecture,
                "version_number": 1,
                "status": "DRAFT",
                "source_analysis_id": analysis,
                "architecture_data": {"note": "x" * 6000},
            }
        ],
        Environment: [
            {
                "id": key,
                "project_id": project,
                "aws_account_id": account,
                "name": name,
                "size": name,
                "settings": {},
            }
            for name, key in environments.items()
        ],
        Deployment: [],
        DeploymentStep: [],
    }
    for index in range(DEPLOYMENTS):
        deployment, when = uuid.uuid4(), START + timedelta(hours=index * 40)
        rows[Deployment].append(
            {
                "id": deployment,
                "project_id": project,
                "repository_id": repository,
                "commit_id": commit,
                "architecture_version_id": version,
                "aws_account_id": account,
                "environment_id": list(environments.values())[index % 2],
                "status": "SUCCESS" if index % 5 else "FAILED",
                "config": {"environment": {"cpu": 256}, "note": "x" * 1500},
                "created_at": when,
            }
        )
        rows[DeploymentStep] += [
            {
                "deployment_id": deployment,
                "step_type": step,
                "step_order": order,
                "status": "SUCCESS",
                "output_data": {"log": "x" * 300},
                "created_at": when,
            }
            for order, step in enumerate(STEPS, start=1)
        ]
    return rows


def _batches() -> Iterator[Rows]:
    pending: Rows = {}
    for number in range(TEAMS):
        for model, rows in _team(number).items():
            pending.setdefault(model, []).extend(rows)
        if number % 50 == 49:
            yield pending
            pending = {}
    yield pending


def main() -> None:
    name = engine.url.database or ""
    if not name.endswith("_load"):
        sys.exit(f"Refusing to write to {name!r}: the name must end in _load.")
    with SessionLocal() as db:
        for batch in _batches():
            for model in Base.metadata.sorted_tables:
                for owner, rows in batch.items():
                    if owner.__table__ is model:
                        for i in range(0, len(rows), BATCH):
                            db.execute(insert(owner), rows[i : i + BATCH])
            db.commit()
        db.execute(text("ANALYZE"))
        db.commit()
        users = db.scalars(text("SELECT id FROM users WHERE github_user_id LIKE 'load-%' LIMIT 50"))
        sys.stdout.write("\n".join(create_access_token(user) for user in users) + "\n")


if __name__ == "__main__":
    main()
