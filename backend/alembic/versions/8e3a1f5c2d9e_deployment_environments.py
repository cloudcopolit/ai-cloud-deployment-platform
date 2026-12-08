"""Add explicit deployment environments for safe promotion workflows."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8e3a1f5c2d9e"
down_revision: str | Sequence[str] | None = "7d2e4f6a8b10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "deployments",
        sa.Column("environment", sa.String(length=16), nullable=False, server_default="staging"),
    )
    # Existing deployments predate the environment field and followed the production apply path.
    op.execute(sa.text("UPDATE deployments SET environment = 'production'"))
    op.create_check_constraint(
        "ck_deployments_environment",
        "deployments",
        "environment IN ('development','staging','production')",
    )
    op.create_index("ix_deployments_environment", "deployments", ["environment"], unique=False)
    op.add_column(
        "deployments",
        sa.Column("promoted_from_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_deployments_promoted_from_id_deployments",
        "deployments",
        "deployments",
        ["promoted_from_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_deployments_promoted_from_id", "deployments", ["promoted_from_id"])


def downgrade() -> None:
    op.drop_index("ix_deployments_environment", table_name="deployments")
    op.drop_index("ix_deployments_promoted_from_id", table_name="deployments")
    op.drop_constraint(
        "fk_deployments_promoted_from_id_deployments", "deployments", type_="foreignkey"
    )
    op.drop_column("deployments", "promoted_from_id")
    op.drop_constraint("ck_deployments_environment", "deployments", type_="check")
    op.drop_column("deployments", "environment")
