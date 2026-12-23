"""Passages of the guide, found by words and by meaning (pgvector).

Revision ID: a7c9e1b3d5f8
Revises: f2b4d6a8c0e3
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.models.knowledge import Vector

revision: str = "a7c9e1b3d5f8"
down_revision: str | Sequence[str] | None = "f2b4d6a8c0e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORDS = (
    "setweight(to_tsvector('english'::regconfig, heading), 'A') || "
    "setweight(to_tsvector('english'::regconfig, title), 'B') || "
    "setweight(to_tsvector('english'::regconfig, text), 'D')"
)


def upgrade() -> None:
    # needs a superuser, or rds_superuser on Amazon RDS, the first time
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "knowledge_passages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("source", sa.String(100), nullable=False),
        sa.Column("anchor", sa.String(200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("heading", sa.String(200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("codes", postgresql.ARRAY(sa.String(64)), nullable=False, server_default="{}"),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("words", postgresql.TSVECTOR(), sa.Computed(WORDS, persisted=True)),
        sa.Column("embedding", Vector(), nullable=True),
        sa.Column("embedding_model", sa.String(128), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "anchor", name="uq_knowledge_passages_source_anchor"),
    )
    op.create_index(
        "ix_knowledge_passages_words", "knowledge_passages", ["words"], postgresql_using="gin"
    )


def downgrade() -> None:
    op.drop_table("knowledge_passages")
    op.execute("DROP EXTENSION IF EXISTS vector")
