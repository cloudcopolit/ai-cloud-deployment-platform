"""Delivery on push: a rule per environment, what each push led to, and the analysis a deployment
was built from (its design may come from an older commit).

Revision ID: c4e8a2d6f0b1
Revises: b7d3f1a9c2e4
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4e8a2d6f0b1"
down_revision: str | Sequence[str] | None = "b7d3f1a9c2e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = ("CHECKING", "ANALYZING", "READY", "DEPLOYING", "UNDOING")
STATUSES = (*OPEN, "SUCCESS", "FAILED", "BLOCKED", "SUPERSEDED")


def _listed(values: Sequence[str]) -> str:
    return ",".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.add_column(
        "environments",
        sa.Column(
            "delivery", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )
    op.add_column(
        "environments", sa.Column("branch_checked_at", sa.DateTime(timezone=True), nullable=True)
    )

    op.add_column("deployments", sa.Column("analysis_id", sa.UUID(), nullable=True))
    op.execute(
        "UPDATE deployments d SET analysis_id = v.source_analysis_id"
        " FROM architecture_versions v WHERE v.id = d.architecture_version_id"
    )
    op.alter_column("deployments", "analysis_id", nullable=False)
    op.create_foreign_key(
        "fk_deployments_analysis_id_repository_analyses",
        "deployments",
        "repository_analyses",
        ["analysis_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_deployments_analysis_id", "deployments", ["analysis_id"])
    op.add_column(
        "deployments",
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "deliveries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("environment_id", sa.UUID(), nullable=False),
        sa.Column("repository_id", sa.UUID(), nullable=False),
        sa.Column("commit_id", sa.UUID(), nullable=False),
        sa.Column("branch_name", sa.String(255), nullable=False),
        sa.Column("requested_by", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "checks", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("analysis_id", sa.UUID(), nullable=True),
        sa.Column("deployment_id", sa.UUID(), nullable=True),
        sa.Column("github_deployment_id", sa.String(32), nullable=True),
        sa.Column("github_state", sa.String(16), nullable=True),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["environment_id"], ["environments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["commit_id"], ["commits.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["analysis_id"], ["repository_analyses.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["deployment_id"], ["deployments.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(f"status IN ({_listed(STATUSES)})", name="ck_deliveries_status"),
    )
    for column in ("repository_id", "commit_id", "requested_by", "analysis_id", "deployment_id"):
        op.create_index(f"ix_deliveries_{column}", "deliveries", [column])
    op.create_index(
        "ix_deliveries_environment_id_created_at", "deliveries", ["environment_id", "created_at"]
    )
    # what the worker and the runner look for, all the time
    op.create_index(
        "ix_deliveries_next_at",
        "deliveries",
        ["next_at"],
        postgresql_where=sa.text(f"status IN ({_listed(OPEN)})"),
    )


def downgrade() -> None:
    op.drop_table("deliveries")
    op.drop_column("deployments", "cancel_requested")
    op.drop_index("ix_deployments_analysis_id", table_name="deployments")
    op.drop_constraint(
        "fk_deployments_analysis_id_repository_analyses", "deployments", type_="foreignkey"
    )
    op.drop_column("deployments", "analysis_id")
    op.drop_column("environments", "branch_checked_at")
    op.drop_column("environments", "delivery")
