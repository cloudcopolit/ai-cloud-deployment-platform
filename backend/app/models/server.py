import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.client import of_a_client
from app.models.type import TimestampMixin, UUIDPrimaryKeyMixin


class Server(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A machine of the customer with CloudPilot's agent on it. It proves who it is with a key it
    made itself; CloudPilot holds the public halves only."""

    __tablename__ = "servers"
    __table_args__ = (
        of_a_client("servers"),
        CheckConstraint("status IN ('PENDING','ACTIVE','REVOKED')", name="ck_servers_status"),
        CheckConstraint(
            "status <> 'ACTIVE' OR (public_key IS NOT NULL AND sealing_key IS NOT NULL)",
            name="ck_servers_active_has_keys",
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    # only this client's projects may run here
    client_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(16), default="PENDING", server_default="PENDING")
    # the one-time key of the install command, as a hash
    join_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    join_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Ed25519: signs every request of the agent. X25519: only the server opens what is sealed to it
    public_key: Mapped[str | None] = mapped_column(String(64))
    sealing_key: Mapped[str | None] = mapped_column(String(64))
    agent_version: Mapped[str | None] = mapped_column(String(32))
    # name of the key of CloudPilot that this server obeys (app/servers/signing.py)
    trusts_key: Mapped[str | None] = mapped_column(String(16))
    # Facts: system, size, disk, Docker, open ports. Never file contents or values.
    facts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # where its requests come from, and the address people use when that differs (NAT)
    seen_address: Mapped[str | None] = mapped_column(String(45))
    address: Mapped[str | None] = mapped_column(String(45))
    # where other servers of the team reach it, when that is another one (a private network)
    inner_address: Mapped[str | None] = mapped_column(String(45))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def public_address(self) -> str | None:
        return self.address or self.seen_address


class EnvironmentServer(UUIDPrimaryKeyMixin, Base):
    """Another server that runs copies of an environment, next to the main one (ADR-084). It counts
    with the next deployment."""

    __tablename__ = "environment_servers"
    __table_args__ = (UniqueConstraint("environment_id", "server_id"),)

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT")
    )
    server_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("servers.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SigningHandover(UUIDPrimaryKeyMixin, Base):
    """An older key of CloudPilot says which one follows it. Rows stay: a server that was switched
    off for a year finds its way from key to key."""

    __tablename__ = "signing_handovers"

    from_key: Mapped[str] = mapped_column(String(16), unique=True)
    public_key: Mapped[str] = mapped_column(String(255))
    signature: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ServerWork(UUIDPrimaryKeyMixin, Base):
    """One signed order for one server. The deploy runner writes it after it has checked the
    approval; the API only passes it on and cannot make one."""

    __tablename__ = "server_work"
    __table_args__ = (
        CheckConstraint("kind IN ('DEPLOY','DESTROY')", name="ck_server_work_kind"),
        CheckConstraint(
            "status IN ('QUEUED','RUNNING','DONE','FAILED','WITHDRAWN')",
            name="ck_server_work_status",
        ),
        CheckConstraint("role IN ('MAIN','OTHER','LEAVES')", name="ck_server_work_role"),
        Index("ix_server_work_server_id_status", "server_id", "status"),
    )

    server_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("servers.id", ondelete="RESTRICT"))
    deployment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("deployments.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    # OTHER: next to the main server. LEAVES: it no longer belongs to the environment
    role: Mapped[str] = mapped_column(String(8), default="MAIN", server_default="MAIN")
    status: Mapped[str] = mapped_column(String(16), default="QUEUED", server_default="QUEUED")
    # exactly the text that was signed
    body: Mapped[str] = mapped_column(Text)
    # by the name of the key; two while the key is being changed
    signatures: Mapped[dict[str, str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # what the server said at the end of destroying: what is left, and what stays on purpose
    said: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ServerQuestion(UUIDPrimaryKeyMixin, Base):
    """Something somebody wants to see from a server now. Unlogged: its rows are in no backup and
    on no standby, and they live for minutes (app/servers/questions.py)."""

    __tablename__ = "server_questions"
    __table_args__ = (
        CheckConstraint("kind IN ('LOGS','METRICS')", name="ck_server_questions_kind"),
        CheckConstraint(
            "status IN ('ASKED','TAKEN','DONE','FAILED')", name="ck_server_questions_status"
        ),
        Index("ix_server_questions_server_id_created_at", "server_id", "created_at"),
        {"prefixes": ["UNLOGGED"]},
    )

    server_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("servers.id", ondelete="RESTRICT"))
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    asked_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # the same question to several servers of an environment: the id of the first one
    part_of: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(16))
    question: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="ASKED", server_default="ASKED")
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    message: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
