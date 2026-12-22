import hashlib
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.integrations.github import GitHubProfile
from app.models import Plan, Subscription, Team, TeamMember, User


def upsert_external_user(
    db: Session,
    *,
    external_id: str,
    name: str | None,
    email: str | None,
    avatar_url: str | None = None,
    github_login: str | None = None,
) -> User:
    """Create the user on first login (GitHub, Google, or Email), refresh profile on return."""
    user = db.scalar(select(User).where(User.github_user_id == external_id))
    if user is None and email and external_id.startswith("email:"):
        user = db.scalar(select(User).where(User.email == email))
    is_new = user is None
    if user is None:
        candidate = User(github_user_id=external_id[:50])
        try:
            with db.begin_nested():
                db.add(candidate)
                db.flush()
            user = candidate
        except IntegrityError:
            user = db.scalar(select(User).where(User.github_user_id == external_id[:50]))
            if user is None:  # pragma: no cover
                raise
            is_new = False

    if name:
        user.name = name
    if not external_id.startswith("email:") or avatar_url:
        user.avatar_url = avatar_url

    if github_login:
        user.github_login = github_login[:39]

    if email:
        taken = (
            db.scalar(select(User.id).where(User.email == email, User.id != user.id))
            if user.id
            else db.scalar(select(User.id).where(User.email == email))
        )
        if taken is None:
            user.email = email

    if is_new:
        has_team = db.scalar(select(TeamMember.team_id).where(TeamMember.user_id == user.id))
        if not has_team:
            team_name = f"{name or email or external_id}'s Team"
            team = Team(name=team_name[:255])
            db.add(team)
            db.flush()

            membership = TeamMember(team_id=team.id, user_id=user.id, role="OWNER")
            db.add(membership)

            free_plan = db.scalar(select(Plan).where(Plan.code == "FREE"))
            if free_plan:
                now = datetime.now(UTC)
                sub = Subscription(
                    team_id=team.id,
                    plan_id=free_plan.id,
                    status="ACTIVE",
                    price_at_subscription=free_plan.monthly_price,
                    started_at=now,
                    current_period_start=now,
                )
                db.add(sub)

    db.commit()
    db.refresh(user)
    return user


def upsert_email_user(db: Session, *, email: str, name: str | None = None) -> User:
    normalized = email.strip().lower()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]
    display = (name or normalized.split("@", 1)[0]).strip()
    return upsert_external_user(
        db,
        external_id=f"email:{digest}",
        name=display,
        email=normalized,
    )


def upsert_github_user(db: Session, profile: GitHubProfile) -> User:
    """Create the user on first login, refresh their profile on later logins."""
    return upsert_external_user(
        db,
        external_id=profile.github_id,
        name=profile.name,
        email=profile.email,
        avatar_url=profile.avatar_url,
        github_login=profile.login,
    )


def get_user_by_github_id(db: Session, github_user_id: str) -> User | None:
    return db.scalar(select(User).where(User.github_user_id == github_user_id))
