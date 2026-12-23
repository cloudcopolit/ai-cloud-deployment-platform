"""Small factories for tests (10 §7). Each returns flushed ORM rows."""

from __future__ import annotations

import itertools
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from cloudpilot_ai.contracts import ArchitecturePlan
from sqlalchemy.orm import Session, object_session

from app.core.one_time_secrets import SESSION, new_secret
from app.models import Plan, Project, Subscription, Team, TeamMember, User, UserSession

if TYPE_CHECKING:
    from app.models import AWSAccount, Environment
    from tests.fakes import FakeGitHub

FRONTEND = "http://localhost:3000"
_ids = itertools.count(50_000)


def make_user(db: Session, name: str = "User") -> User:
    n = next(_ids)
    user = User(github_user_id=str(n), name=f"{name} {n}", email=f"user{n}@example.com")
    db.add(user)
    db.flush()
    return user


def make_team(
    db: Session, members: dict[User, str], *, max_projects: int = 10, name: str = "Team"
) -> Team:
    team = Team(name=f"{name} {next(_ids)}")
    db.add(team)
    db.flush()
    for user, role in members.items():
        db.add(TeamMember(team_id=team.id, user_id=user.id, role=role))
    plan = Plan(
        code=f"TEST_{next(_ids)}",
        name="Test plan",
        monthly_price=Decimal("0.00"),
        limits={"max_projects": max_projects, "max_team_members": 10},
    )
    db.add(plan)
    db.flush()
    now = datetime.now(UTC)
    db.add(
        Subscription(
            team_id=team.id,
            plan_id=plan.id,
            status="ACTIVE",
            price_at_subscription=Decimal("0.00"),
            started_at=now,
            current_period_start=now,
        )
    )
    db.flush()
    return team


def make_project(db: Session, team: Team, name: str = "Project") -> Project:
    project = Project(team_id=team.id, name=f"{name} {next(_ids)}", status="ACTIVE")
    db.add(project)
    db.flush()
    return project


def session_key(user: User) -> str:
    """The key of a new session, as the cookie of somebody who just signed in."""
    db = object_session(user)
    assert db is not None
    key, key_hash = new_secret(SESSION)
    expires = datetime.now(UTC) + timedelta(hours=12)
    db.add(UserSession(user_id=user.id, key_hash=key_hash, expires_at=expires))
    db.flush()
    return key


def headers_for(user: User) -> dict[str, str]:
    """A session as a bearer + the allowed Origin, as the browser frontend would send."""
    return {"Authorization": f"Bearer {session_key(user)}", "Origin": FRONTEND}


# ───────────────────────── analysis jobs ─────────────────────────

FASTAPI_FILES = {
    "requirements.txt": "fastapi==0.115.0\nuvicorn==0.32.0\npsycopg==3.2.3\n",
    "main.py": 'from fastapi import FastAPI\napp = FastAPI()\n@app.get("/health")\ndef h():\n'
    "    return {}\n",
    "Dockerfile": 'FROM python:3.12-slim\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
}


def connected_repository(
    db: Session, fake: FakeGitHub, owner_user: User, files: dict[str, str] | None = None
):
    """A team, project and repository connected from the fake GitHub, with one commit."""
    from app.models import Branch, Commit, Repository

    team = make_team(db, {owner_user: "OWNER"})
    project = make_project(db, team)
    remote = fake.add_repo("acme", f"svc-{next(_ids)}")
    sha = remote.add_commit("main", "init", files or FASTAPI_FILES)
    repo = Repository(
        project_id=project.id,
        github_repository_id=str(remote.github_id),
        owner=remote.owner,
        name=remote.name,
        url=f"https://github.com/{remote.owner}/{remote.name}",
        default_branch="main",
    )
    db.add(repo)
    db.flush()
    branch = Branch(repository_id=repo.id, name="main", is_default=True, is_deployment_branch=True)
    db.add(branch)
    db.flush()
    db.add(
        Commit(
            repository_id=repo.id,
            branch_id=branch.id,
            sha=sha,
            message="init",
            committed_at=datetime.now(UTC),
        )
    )
    db.commit()
    return team, project, repo


def make_environment(
    db: Session, project: Project, account: AWSAccount | None = None, **values: Any
) -> Environment:
    """An environment that is ready to deploy to: private, with one address on its list."""
    from app.models import Environment

    fields = {
        "name": "dev",
        "size": "development",
        "settings": {"allowed_cidrs": ["203.0.113.7/32"]},
        "aws_account_id": account.id if account else None,
    } | values
    environment = Environment(project_id=project.id, **fields)
    db.add(environment)
    db.commit()
    return environment


def make_account(db: Session, team: Team, status: str = "ACTIVE") -> AWSAccount:
    """A connected AWS account with the names CloudPilot gives it."""
    from app.deploy.onboarding import OnboardingNames
    from app.models import AWSAccount

    account = AWSAccount(
        id=uuid.uuid4(),
        team_id=team.id,
        aws_account_id="333888905249",
        external_id=f"cp-{uuid.uuid4().hex}{uuid.uuid4().hex}"[:43],
        default_region="eu-west-1",
        status=status,
    )
    names = OnboardingNames(account.aws_account_id, account.id.hex[:8])
    account.role_arn, account.boundary_arn = names.role_arn, names.boundary_arn
    account.state_bucket = names.state_bucket
    db.add(account)
    db.commit()
    return account


def run_queued_job_inline(db: Session, fake: FakeGitHub, analysis_id) -> str | None:
    """Claim and run a queued analysis in-process, inside the test transaction."""
    from contextlib import nullcontext

    from app.core.config import settings
    from app.jobs import queue
    from app.jobs.runner import execute

    old = settings.worker_heartbeat_interval_s
    settings.worker_heartbeat_interval_s = 3600  # no concurrent heartbeat on the shared session
    try:
        assert queue.claim_next(db, "inline") == analysis_id
        return execute(
            analysis_id,
            "inline",
            session_factory=lambda: nullcontext(db),  # type: ignore[arg-type,return-value]
            github=fake.client(),
        )
    finally:
        settings.worker_heartbeat_interval_s = old


def plan_with(
    *components: tuple[str, str, dict[str, Any]], serves: str | None = None
) -> ArchitecturePlan:
    """A deployable design made of (id, type, config). Each part serves the service of its name."""
    return ArchitecturePlan.model_validate(
        {
            "source_analysis_id": uuid.UUID(int=1),
            "archetype": "web-app",
            "automated": True,
            "region": "eu-west-1",
            "components": [
                {
                    "id": id_,
                    "type": type_,
                    "serves_service": serves or id_,
                    "config": config,
                    "rationale": "A test needs it.",
                }
                for id_, type_, config in components
            ],
            "security": {
                "network_isolation": "x",
                "encryption_at_rest": True,
                "encryption_in_transit": True,
                "secrets_strategy": "x",
                "least_privilege_notes": "x",
                "public_endpoints": [],
            },
            "cost": {
                "monthly_total": 0,
                "lines": [],
                "pricing_as_of": "2026-01-01",
                "confidence": 1,
            },
        },
        strict=False,
    )
