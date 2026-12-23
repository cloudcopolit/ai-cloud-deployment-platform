"""Sessions the server can end, and which token acted

Revision ID: e5a7c9d1f3b4
Revises: d3f5b7c9e1a2
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5a7c9d1f3b4"
down_revision: str | Sequence[str] | None = "d3f5b7c9e1a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "used_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_sessions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_user_sessions_key_hash")),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.add_column("approvals", sa.Column("approved_with", sa.String(length=60), nullable=True))
    op.add_column(
        "approvals",
        sa.Column("in_advance", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    # the words the rule wrote are the only trace of it in older rows
    op.execute(
        "UPDATE approvals SET in_advance = true WHERE reason LIKE 'Allowed in advance for %'"
    )
    op.add_column("audit_logs", sa.Column("actor_token", sa.String(length=60), nullable=True))
    op.add_column("deployments", sa.Column("created_with", sa.String(length=60), nullable=True))


def downgrade() -> None:
    op.drop_column("deployments", "created_with")
    op.drop_column("audit_logs", "actor_token")
    op.drop_column("approvals", "in_advance")
    op.drop_column("approvals", "approved_with")
    op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
    op.drop_table("user_sessions")
