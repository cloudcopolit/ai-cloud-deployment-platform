"""environments that live in the network of another one

Revision ID: a1d3f5b7c9e2
Revises: f9c1e3a5b7d8
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1d3f5b7c9e2"
down_revision: str | Sequence[str] | None = "f9c1e3a5b7d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "network_guests",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("door", sa.Integer(), nullable=False),
        sa.Column("service", sa.String(length=40), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["environments.id"],
            name=op.f("fk_network_guests_environment_id_environments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["host_id"],
            ["environments.id"],
            name=op.f("fk_network_guests_host_id_environments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_network_guests")),
    )
    there = sa.text("left_at IS NULL")
    op.create_index(
        "uq_network_guests_one_door",
        "network_guests",
        ["host_id", "door"],
        unique=True,
        postgresql_where=there,
    )
    op.create_index(
        "uq_network_guests_one_service",
        "network_guests",
        ["environment_id", "service"],
        unique=True,
        postgresql_where=there,
    )
    # its rule, like that of every table of a team (ADR-081)
    mine = (
        "EXISTS (SELECT 1 FROM environments WHERE environments.id = network_guests.environment_id)"
    )
    op.execute("ALTER TABLE network_guests ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY everybody ON network_guests USING (true) WITH CHECK (true)")
    op.execute(
        "CREATE POLICY own_teams ON network_guests AS RESTRICTIVE TO cloudpilot_person "
        f"USING ({mine}) WITH CHECK ({mine})"
    )


def downgrade() -> None:
    op.drop_index("uq_network_guests_one_service", table_name="network_guests")
    op.drop_index("uq_network_guests_one_door", table_name="network_guests")
    op.drop_table("network_guests")
