"""Environments on a customer's own server: servers with their agent, signed orders, sealed
secrets.

Revision ID: e3a5c7b9d1f4
Revises: d9f1b3c5a7e2
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e3a5c7b9d1f4"
down_revision: str | Sequence[str] | None = "d9f1b3c5a7e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IN_PROGRESS = (
    "SOURCE_QUEUED",
    "FETCHING_SOURCE",
    "QUEUED",
    "BUILDING",
    "PLANNING",
    "AWAITING_APPROVAL",
    "APPLY_QUEUED",
    "APPLYING",
    "VERIFY_QUEUED",
    "VERIFYING",
    "DESTROY_QUEUED",
    "DESTROYING",
)
FINISHED = (
    "BLOCKED",
    "SUCCESS",
    "FAILED",
    "TIMED_OUT",
    "CANCELLED",
    "DESTROYED",
    "DESTROY_FAILED",
)


def _time(name: str, *, now: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=not now,
        server_default=sa.func.now() if now else None,
    )


def _statuses(*extra: str) -> None:
    """The list of statuses, and the rule that an environment has one deployment at a time."""
    op.drop_constraint("ck_deployments_status", "deployments", type_="check")
    listed = ",".join(f"'{s}'" for s in (*IN_PROGRESS, *extra, *FINISHED))
    op.create_check_constraint("ck_deployments_status", "deployments", f"status IN ({listed})")
    op.drop_index("uq_deployments_in_progress", table_name="deployments")
    op.create_index(
        "uq_deployments_in_progress",
        "deployments",
        ["environment_id"],
        unique=True,
        postgresql_where=sa.column("status").in_((*IN_PROGRESS, *extra)),
    )


def upgrade() -> None:
    op.create_table(
        "servers",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("join_token_hash", sa.String(64), nullable=True),
        _time("join_expires_at"),
        sa.Column("public_key", sa.String(64), nullable=True),
        sa.Column("sealing_key", sa.String(64), nullable=True),
        sa.Column("agent_version", sa.String(32), nullable=True),
        sa.Column("facts", postgresql.JSONB(), nullable=True),
        sa.Column("seen_address", sa.String(45), nullable=True),
        sa.Column("address", sa.String(45), nullable=True),
        _time("last_seen_at"),
        sa.Column("created_by", sa.UUID(), nullable=True),
        _time("revoked_at"),
        _time("created_at", now=True),
        _time("updated_at", now=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("join_token_hash"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("status IN ('PENDING','ACTIVE','REVOKED')", name="ck_servers_status"),
        sa.CheckConstraint(
            "status <> 'ACTIVE' OR (public_key IS NOT NULL AND sealing_key IS NOT NULL)",
            name="ck_servers_active_has_keys",
        ),
    )
    op.create_index("ix_servers_team_id", "servers", ["team_id"])
    op.create_index("ix_servers_created_by", "servers", ["created_by"])

    op.add_column("environments", sa.Column("server_id", sa.UUID(), nullable=True))
    op.add_column("environments", sa.Column("server_port", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "environments_server_id_fkey",
        "environments",
        "servers",
        ["server_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_environments_server_id", "environments", ["server_id"])
    op.create_unique_constraint(
        "uq_environments_server_id_server_port", "environments", ["server_id", "server_port"]
    )
    op.create_check_constraint(
        "ck_environments_one_place",
        "environments",
        "aws_account_id IS NULL OR server_id IS NULL",
    )
    op.add_column("environment_variables", sa.Column("sealed_value", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_environment_variables_only_secrets_sealed",
        "environment_variables",
        "kind = 'secret' OR sealed_value IS NULL",
    )
    op.alter_column("environment_domains", "certificate_arn", nullable=True)

    op.alter_column("deployments", "aws_account_id", nullable=True)
    op.add_column("deployments", sa.Column("server_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "deployments_server_id_fkey",
        "deployments",
        "servers",
        ["server_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_deployments_server_id", "deployments", ["server_id"])
    op.create_check_constraint(
        "ck_deployments_one_place",
        "deployments",
        "(aws_account_id IS NULL) <> (server_id IS NULL)",
    )
    _statuses("SERVER_QUEUED")

    op.create_table(
        "server_work",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("server_id", sa.UUID(), nullable=False),
        sa.Column("deployment_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="QUEUED"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("signature", sa.String(128), nullable=False),
        _time("created_at", now=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _time("taken_at"),
        _time("finished_at"),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["server_id"], ["servers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["deployment_id"], ["deployments.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("kind IN ('DEPLOY','DESTROY')", name="ck_server_work_kind"),
        sa.CheckConstraint(
            "status IN ('QUEUED','RUNNING','DONE','FAILED','WITHDRAWN')",
            name="ck_server_work_status",
        ),
    )
    op.create_index("ix_server_work_deployment_id", "server_work", ["deployment_id"])
    op.create_index("ix_server_work_server_id_status", "server_work", ["server_id", "status"])


def downgrade() -> None:
    op.drop_table("server_work")
    _statuses()
    op.drop_constraint("ck_deployments_one_place", "deployments", type_="check")
    op.drop_index("ix_deployments_server_id", table_name="deployments")
    op.drop_constraint("deployments_server_id_fkey", "deployments", type_="foreignkey")
    op.drop_column("deployments", "server_id")
    op.alter_column("deployments", "aws_account_id", nullable=False)
    op.alter_column("environment_domains", "certificate_arn", nullable=False)
    op.drop_constraint(
        "ck_environment_variables_only_secrets_sealed", "environment_variables", type_="check"
    )
    op.drop_column("environment_variables", "sealed_value")
    op.drop_constraint("ck_environments_one_place", "environments", type_="check")
    op.drop_constraint("uq_environments_server_id_server_port", "environments", type_="unique")
    op.drop_index("ix_environments_server_id", table_name="environments")
    op.drop_constraint("environments_server_id_fkey", "environments", type_="foreignkey")
    op.drop_column("environments", "server_port")
    op.drop_column("environments", "server_id")
    op.drop_table("servers")
