import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.client import of_a_client
from app.models.team_member import FOR_ONE_CLIENT, ROLES_SQL
from app.models.type import UUIDPrimaryKeyMixin


class RoleOverride(UUIDPrimaryKeyMixin, Base):
    """Another role for one member in one project, or in one of its environments."""

    __tablename__ = "role_overrides"
    __table_args__ = (
        CheckConstraint(
            f"role IN ({ROLES_SQL}) AND role <> 'OWNER'", name="ck_role_overrides_role"
        ),
        Index(
            "uq_role_overrides_place",
            "user_id",
            "project_id",
            "environment_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TeamInvitation(UUIDPrimaryKeyMixin, Base):
    """A link that lets one named person join a team. The link itself is never stored."""

    __tablename__ = "team_invitations"
    __table_args__ = (
        CheckConstraint(f"role IN ({ROLES_SQL})", name="ck_team_invitations_role"),
        CheckConstraint(
            "(email IS NULL) <> (github_login IS NULL)", name="ck_team_invitations_one_person"
        ),
        CheckConstraint(FOR_ONE_CLIENT, name="one_client"),
        of_a_client("team_invitations"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    email: Mapped[str | None] = mapped_column(String(320))
    github_login: Mapped[str | None] = mapped_column(String(39))
    role: Mapped[str] = mapped_column(String(20))
    # they will see only this client's projects
    client_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiToken(UUIDPrimaryKeyMixin, Base):
    """A key for the command line or a pipeline: one person, one team, fewer rights than the
    person has. Only its hash is stored."""

    __tablename__ = "api_tokens"

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # a key a pipeline got for one environment; None: every place its owner may go
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    # a key an app got from the person who connected it; it opens /mcp and nothing else
    app_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("connected_apps.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(60))
    prefix: Mapped[str] = mapped_column(String(12))  # to recognize it in a list
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConnectedApp(UUIDPrimaryKeyMixin, Base):
    """A program of somebody else, an assistant for example, that a person let in for one team
    (ADR-078). It acts for that person, with fewer rights than they have."""

    __tablename__ = "connected_apps"

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # the address of a page about itself, or what it told us when it registered
    client_id: Mapped[str] = mapped_column(String(2000))
    name: Mapped[str] = mapped_column(String(60))  # as it calls itself
    host: Mapped[str | None] = mapped_column(String(255))  # who vouches for the name; None: nobody
    goes_to: Mapped[str] = mapped_column(String(255))  # where the person was sent back to
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # between the person's yes and the app's first request; used once
    code_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    code_challenge: Mapped[str | None] = mapped_column(String(43))
    code_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redirect_uri: Mapped[str] = mapped_column(String(2000))
    # exchanged for a new one with every use; the one before shows when somebody copied it
    refresh_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    refresh_before: Mapped[str | None] = mapped_column(String(64), index=True)
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CodeConnection(UUIDPrimaryKeyMixin, Base):
    """The account at GitLab that a member connected for one team (ADR-083). CloudPilot reads with
    it what that person can read, for the repositories that person chose."""

    __tablename__ = "code_connections"
    __table_args__ = (
        CheckConstraint("host IN ('GITLAB')", name="host_valid"),
        Index(
            "uq_code_connections_one_each",
            "team_id",
            "user_id",
            "host",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    host: Mapped[str] = mapped_column(String(8))
    account_id: Mapped[str] = mapped_column(String(50))  # its number there
    account_name: Mapped[str] = mapped_column(String(255))
    # the person let CloudPilot write back: show deployments, and be told about pushes
    writes: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # both tokens, encrypted (app/core/box.py); empty once it ended, like the account
    box: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # of the first token
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_reason: Mapped[str | None] = mapped_column(String(200))


class PipelineTrust(UUIDPrimaryKeyMixin, Base):
    """Runs of one repository on GitHub Actions or GitLab CI may deploy to one environment, without
    a key that somebody has to store: the host signs who they are (ADR-069). They act for the
    person who allowed it, for as long as that person may do it."""

    __tablename__ = "pipeline_trusts"
    __table_args__ = (CheckConstraint("host IN ('GITHUB','GITLAB')", name="host_valid"),)

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    host: Mapped[str] = mapped_column(String(8), default="GITHUB", server_default=text("'GITHUB'"))
    # its number there; a new repository under an old name has another one
    host_repository_id: Mapped[str] = mapped_column(String(50), index=True)
    repository: Mapped[str] = mapped_column(String(200))  # owner/name, as it was then
    ref: Mapped[str] = mapped_column(String(255))  # refs/heads/main, refs/tags/v*
    # the environment of the job, whose own rules a run has passed there; None: any
    job_environment: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
