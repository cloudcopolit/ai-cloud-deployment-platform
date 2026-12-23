"""Which repositories a person showed they may read (ADR-082)

Revision ID: c6f8b0d2e4a5
Revises: b5e7a9c1d3f4
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c6f8b0d2e4a5"
down_revision: str | Sequence[str] | None = "b5e7a9c1d3f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('repositories', sa.Column('proven', sa.String(length=8), nullable=True))
    op.create_check_constraint(op.f('ck_repositories_proven_valid'), 'repositories', "proven IN ('READ','WRITE')")


def downgrade() -> None:
    op.drop_column('repositories', 'proven')
