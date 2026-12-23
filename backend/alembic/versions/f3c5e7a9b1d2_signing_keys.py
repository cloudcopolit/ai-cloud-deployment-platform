"""Keys that sign orders for servers can be changed

Revision ID: f3c5e7a9b1d2
Revises: e1a3b5d7f9c0
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f3c5e7a9b1d2"
down_revision: str | Sequence[str] | None = "e1a3b5d7f9c0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signing_handovers",
        sa.Column("from_key", sa.String(length=16), nullable=False),
        sa.Column("public_key", sa.String(length=255), nullable=False),
        sa.Column("signature", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signing_handovers")),
        sa.UniqueConstraint("from_key", name=op.f("uq_signing_handovers_from_key")),
    )
    # orders that wait at this moment get no signature: the agent refuses them, and they end by themselves
    op.add_column(
        "server_work",
        sa.Column(
            "signatures",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
    )
    op.alter_column("server_work", "signatures", server_default=None)
    op.drop_column("server_work", "signature")
    op.add_column("servers", sa.Column("trusts_key", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("servers", "trusts_key")
    op.add_column(
        "server_work",
        sa.Column("signature", sa.String(length=128), server_default="", nullable=False),
    )
    op.alter_column("server_work", "signature", server_default=None)
    op.drop_column("server_work", "signatures")
    op.drop_table("signing_handovers")
