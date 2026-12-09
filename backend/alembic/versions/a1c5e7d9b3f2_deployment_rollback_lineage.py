"""Add rollback lineage columns and partial unique index for active rollbacks.

Revision ID: a1c5e7d9b3f2
Revises: 9f4b2c6d3e1a
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c5e7d9b3f2"
down_revision: str | Sequence[str] | None = "9f4b2c6d3e1a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "deployments",
        sa.Column(
            "rolled_back_from_id",
            sa.Uuid(),
            sa.ForeignKey("deployments.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "deployments",
        sa.Column(
            "rollback_target_id",
            sa.Uuid(),
            sa.ForeignKey("deployments.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_deployments_rolled_back_from_id", "deployments", ["rolled_back_from_id"])
    op.create_index("ix_deployments_rollback_target_id", "deployments", ["rollback_target_id"])
    op.create_index(
        "uq_deployments_active_rollback",
        "deployments",
        ["rolled_back_from_id", "environment"],
        unique=True,
        postgresql_where=sa.text(
            "rolled_back_from_id IS NOT NULL "
            "AND status IN ('QUEUED', 'PLANNING', 'AWAITING_APPROVAL', 'APPLYING')"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_deployments_active_rollback", table_name="deployments")
    op.drop_index("ix_deployments_rollback_target_id", table_name="deployments")
    op.drop_index("ix_deployments_rolled_back_from_id", table_name="deployments")
    op.drop_column("deployments", "rollback_target_id")
    op.drop_column("deployments", "rolled_back_from_id")
