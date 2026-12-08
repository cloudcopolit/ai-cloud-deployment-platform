"""Add partial unique index preventing concurrent duplicate in-flight promotions.

Revision ID: 9f4b2c6d3e1a
Revises: 8e3a1f5c2d9e
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9f4b2c6d3e1a"
down_revision: str | Sequence[str] | None = "8e3a1f5c2d9e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_deployments_active_promotion",
        "deployments",
        ["promoted_from_id", "environment"],
        unique=True,
        postgresql_where=sa.text(
            "promoted_from_id IS NOT NULL "
            "AND status IN ('QUEUED', 'PLANNING', 'AWAITING_APPROVAL', 'APPLYING')"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_deployments_active_promotion", table_name="deployments")
