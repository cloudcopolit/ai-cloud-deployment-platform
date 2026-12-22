import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import TimestampMixin, UUIDPrimaryKeyMixin

ENVIRONMENT_SIZES = ("development", "staging", "production")


class Environment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One running copy of a project: its AWS account, size, access, variables and domain.
    Every deployment of the environment updates the same infrastructure (ADR-036)."""

    __tablename__ = "environments"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_environments_project_id_name"),
        CheckConstraint(
            "size IN ('development','staging','production')", name="ck_environments_size"
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    aws_account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(20))
    size: Mapped[str] = mapped_column(String(16))
    # EnvironmentSettings (sizes, access, database, budget): validated on every write
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    # hidden from everybody but admins and people named for it, except that it exists
    restricted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # whoever asks for a deployment may not approve it
    four_eyes: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # DeliveryRule (deploy on push, checks, standing approval): validated on every write
    delivery: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    # last look at the branch, for repositories that send no webhook
    branch_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # a protected environment cannot be destroyed until an OWNER lifts the protection
    protected: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # where the secret values live (AWS Secrets Manager in the customer's account), never here
    secret_arn: Mapped[str | None] = mapped_column(Text)
    secret_version_id: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EnvironmentVariable(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Name and kind of one variable. A secret's value is written to the customer's account and
    never stored: the constraint makes that impossible, not just unintended."""

    __tablename__ = "environment_variables"
    __table_args__ = (
        UniqueConstraint("environment_id", "name", name="uq_environment_variables_env_id_name"),
        CheckConstraint("kind IN ('plain','secret')", name="ck_environment_variables_kind"),
        CheckConstraint(
            "kind = 'plain' OR plain_value IS NULL", name="ck_environment_variables_no_secret"
        ),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(8))
    plain_value: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )


class EnvironmentDomain(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The customer's own address for an environment and its certificate."""

    __tablename__ = "environment_domains"
    __table_args__ = (
        UniqueConstraint("environment_id", name="uq_environment_domains_environment_id"),
        CheckConstraint(
            "status IN ('PENDING_VALIDATION','ISSUED','FAILED')",
            name="ck_environment_domains_status",
        ),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(253))
    certificate_arn: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="PENDING_VALIDATION")
    # DNS records the customer adds: [{"name", "type", "value"}]
    validation_records: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
