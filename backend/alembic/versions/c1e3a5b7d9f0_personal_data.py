"""Accounts can be closed; the e-mail address of a commit's author is no longer kept.

Revision ID: c1e3a5b7d9f0
Revises: a7c9e1b3d5f8
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1e3a5b7d9f0"
down_revision: str | Sequence[str] | None = "a7c9e1b3d5f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
    # stored since the first version and never shown to anybody
    op.drop_column("commits", "author_email")


def downgrade() -> None:
    op.add_column("commits", sa.Column("author_email", sa.String(length=320), nullable=True))
    op.drop_column("users", "closed_at")
