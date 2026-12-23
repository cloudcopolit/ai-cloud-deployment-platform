"""Environments that take approvals with a second factor only (ADR-080)

Revision ID: a4d6f8b0c2e3
Revises: f3c5e7a9b1d2
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a4d6f8b0c2e3"
down_revision: str | Sequence[str] | None = "f3c5e7a9b1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('environments', sa.Column('second_factor', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('users', sa.Column('second_factor', sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'second_factor')
    op.drop_column('environments', 'second_factor')
