"""Questions to customers' servers: short-lived, unlogged.

Revision ID: d3f5b7c9e1a2
Revises: c1e3a5b7d9f0
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d3f5b7c9e1a2"
down_revision: str | Sequence[str] | None = "c1e3a5b7d9f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "server_questions",
        sa.Column("server_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("asked_by", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("question", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="ASKED", nullable=False),
        sa.Column("answer", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("message", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('LOGS','METRICS')", name=op.f("ck_server_questions_ck_server_questions_kind")
        ),
        sa.CheckConstraint(
            "status IN ('ASKED','TAKEN','DONE','FAILED')",
            name=op.f("ck_server_questions_ck_server_questions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["asked_by"],
            ["users.id"],
            name=op.f("fk_server_questions_asked_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["environments.id"],
            name=op.f("fk_server_questions_environment_id_environments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["server_id"],
            ["servers.id"],
            name=op.f("fk_server_questions_server_id_servers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_server_questions")),
        prefixes=["UNLOGGED"],
    )
    op.create_index(
        op.f("ix_server_questions_asked_by"), "server_questions", ["asked_by"], unique=False
    )
    op.create_index(
        op.f("ix_server_questions_environment_id"),
        "server_questions",
        ["environment_id"],
        unique=False,
    )
    op.create_index(
        "ix_server_questions_server_id_created_at",
        "server_questions",
        ["server_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_server_questions_server_id_created_at", table_name="server_questions")
    op.drop_index(op.f("ix_server_questions_environment_id"), table_name="server_questions")
    op.drop_index(op.f("ix_server_questions_asked_by"), table_name="server_questions")
    op.drop_table("server_questions")
