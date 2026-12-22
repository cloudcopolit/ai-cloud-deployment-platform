"""Environments with settings, variables and domains; builds from source.

Every existing deployment moves to an environment row named after its old text column.

Revision ID: b7d3f1a9c2e4
Revises: a1c5e7d9b3f2
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7d3f1a9c2e4"
down_revision: str | Sequence[str] | None = "a1c5e7d9b3f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = (
    "QUEUED",
    "PLANNING",
    "AWAITING_APPROVAL",
    "BLOCKED",
    "APPLY_QUEUED",
    "APPLYING",
    "VERIFYING",
    "SUCCESS",
    "FAILED",
    "TIMED_OUT",
    "CANCELLED",
    "DESTROY_QUEUED",
    "DESTROYING",
    "DESTROYED",
    "DESTROY_FAILED",
)
NEW_STATUSES = (*OLD_STATUSES, "SOURCE_QUEUED", "FETCHING_SOURCE", "BUILDING", "VERIFY_QUEUED")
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
OLD_ACTIVE = "'QUEUED', 'PLANNING', 'AWAITING_APPROVAL', 'APPLYING'"


def _listed(values: Sequence[str]) -> str:
    return ",".join(f"'{v}'" for v in values)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "environments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("aws_account_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(20), nullable=False),
        sa.Column("size", sa.String(16), nullable=False),
        sa.Column(
            "settings",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("protected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("secret_arn", sa.Text(), nullable=True),
        sa.Column("secret_version_id", sa.String(64), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "size IN ('development','staging','production')", name="ck_environments_size"
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["aws_account_id"], ["aws_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name", name="uq_environments_project_id_name"),
    )
    for column in ("project_id", "aws_account_id", "created_by"):
        op.create_index(f"ix_environments_{column}", "environments", [column])

    op.create_table(
        "environment_variables",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("plain_value", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("kind IN ('plain','secret')", name="ck_environment_variables_kind"),
        sa.CheckConstraint(
            "kind = 'plain' OR plain_value IS NULL", name="ck_environment_variables_no_secret"
        ),
        sa.ForeignKeyConstraint(["environment_id"], ["environments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("environment_id", "name", name="uq_environment_variables_env_id_name"),
    )
    for column in ("environment_id", "updated_by"):
        op.create_index(f"ix_environment_variables_{column}", "environment_variables", [column])

    op.create_table(
        "environment_domains",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(253), nullable=False),
        sa.Column("certificate_arn", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column(
            "validation_records",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('PENDING_VALIDATION','ISSUED','FAILED')",
            name="ck_environment_domains_status",
        ),
        sa.ForeignKeyConstraint(["environment_id"], ["environments.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("environment_id", name="uq_environment_domains_environment_id"),
    )
    op.create_index(
        "ix_environment_domains_environment_id", "environment_domains", ["environment_id"]
    )

    op.add_column("aws_accounts", sa.Column("onboarding_version", sa.Integer(), nullable=True))

    # deployments: text column -> environment row (one per project and name)
    op.execute(
        """
        INSERT INTO environments (id, project_id, aws_account_id, name, size, created_at, updated_at)
        SELECT gen_random_uuid(), d.project_id,
               (array_agg(d.aws_account_id ORDER BY d.created_at DESC))[1],
               d.environment, d.environment, min(d.created_at), max(d.created_at)
        FROM deployments d
        GROUP BY d.project_id, d.environment
        """
    )
    op.add_column("deployments", sa.Column("environment_id", sa.Uuid(), nullable=True))
    op.execute(
        """
        UPDATE deployments d SET environment_id = e.id
        FROM environments e WHERE e.project_id = d.project_id AND e.name = d.environment
        """
    )
    op.alter_column("deployments", "environment_id", nullable=False)
    op.create_foreign_key(
        "fk_deployments_environment_id_environments",
        "deployments",
        "environments",
        ["environment_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_deployments_environment_id", "deployments", ["environment_id"])
    op.drop_index("uq_deployments_active_promotion", table_name="deployments")
    op.drop_index("uq_deployments_active_rollback", table_name="deployments")
    op.drop_index("ix_deployments_environment", table_name="deployments")
    op.drop_column("deployments", "environment")

    # unfinished work of the previous stack cannot continue; the newest rows keep their history
    op.execute(
        """
        UPDATE deployments SET status = 'CANCELLED', completed_at = now(),
               error_code = 'SUPERSEDED', error_message = 'Replaced by a CloudPilot upgrade.'
        WHERE status IN ('QUEUED', 'PLANNING', 'AWAITING_APPROVAL')
        """
    )
    op.drop_constraint("ck_deployments_status", "deployments", type_="check")
    op.create_check_constraint(
        "ck_deployments_status", "deployments", f"status IN ({_listed(NEW_STATUSES)})"
    )
    op.create_index(
        "uq_deployments_in_progress",
        "deployments",
        ["environment_id"],
        unique=True,
        postgresql_where=sa.text(f"status IN ({_listed(IN_PROGRESS)})"),
    )


def downgrade() -> None:
    op.drop_index("uq_deployments_in_progress", table_name="deployments")
    op.execute(
        "UPDATE deployments SET status = 'FAILED' WHERE status IN "
        "('SOURCE_QUEUED', 'FETCHING_SOURCE', 'BUILDING', 'VERIFY_QUEUED')"
    )
    op.drop_constraint("ck_deployments_status", "deployments", type_="check")
    op.create_check_constraint(
        "ck_deployments_status", "deployments", f"status IN ({_listed(OLD_STATUSES)})"
    )
    op.add_column(
        "deployments",
        sa.Column("environment", sa.String(16), nullable=False, server_default="staging"),
    )
    # the old column knows three names: a custom environment falls back to its size
    op.execute(
        "UPDATE deployments d SET environment = e.size FROM environments e "
        "WHERE e.id = d.environment_id"
    )
    op.alter_column("deployments", "environment", server_default=None)
    op.create_check_constraint(
        "ck_deployments_environment",
        "deployments",
        "environment IN ('development','staging','production')",
    )
    op.create_index("ix_deployments_environment", "deployments", ["environment"])
    for name, column in (("promotion", "promoted_from_id"), ("rollback", "rolled_back_from_id")):
        op.create_index(
            f"uq_deployments_active_{name}",
            "deployments",
            [column, "environment"],
            unique=True,
            postgresql_where=sa.text(f"{column} IS NOT NULL AND status IN ({OLD_ACTIVE})"),
        )
    op.drop_index("ix_deployments_environment_id", table_name="deployments")
    op.drop_constraint(
        "fk_deployments_environment_id_environments", "deployments", type_="foreignkey"
    )
    op.drop_column("deployments", "environment_id")
    op.drop_column("aws_accounts", "onboarding_version")
    op.drop_table("environment_domains")
    op.drop_table("environment_variables")
    op.drop_table("environments")
