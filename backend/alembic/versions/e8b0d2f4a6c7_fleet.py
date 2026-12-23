"""Several servers for one environment (ADR-084)

Revision ID: e8b0d2f4a6c7
Revises: d7a9c1e3f5b6
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e8b0d2f4a6c7"
down_revision: str | Sequence[str] | None = "d7a9c1e3f5b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "environment_servers",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("server_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["environments.id"],
            name=op.f("fk_environment_servers_environment_id_environments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["server_id"],
            ["servers.id"],
            name=op.f("fk_environment_servers_server_id_servers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_environment_servers")),
        sa.UniqueConstraint(
            "environment_id", "server_id", name=op.f("uq_environment_servers_environment_id")
        ),
    )
    op.create_index(
        op.f("ix_environment_servers_server_id"), "environment_servers", ["server_id"], unique=False
    )
    # its rule, like that of every table of a team (ADR-081)
    mine = "EXISTS (SELECT 1 FROM environments WHERE environments.id = environment_servers.environment_id)"
    op.execute("ALTER TABLE environment_servers ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY everybody ON environment_servers USING (true) WITH CHECK (true)")
    op.execute(
        "CREATE POLICY own_teams ON environment_servers AS RESTRICTIVE TO cloudpilot_person "
        f"USING ({mine}) WITH CHECK ({mine})"
    )
    op.add_column("environments", sa.Column("bridge_port", sa.Integer(), nullable=True))
    op.create_unique_constraint(
        "uq_environments_server_id_bridge_port", "environments", ["server_id", "bridge_port"]
    )
    op.add_column("server_questions", sa.Column("part_of", sa.Uuid(), nullable=True))
    op.add_column(
        "server_work", sa.Column("role", sa.String(length=8), server_default="MAIN", nullable=False)
    )
    op.create_check_constraint(
        "ck_server_work_role", "server_work", "role IN ('MAIN','OTHER','LEAVES')"
    )
    op.add_column(
        "server_work", sa.Column("said", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
    op.add_column("servers", sa.Column("inner_address", sa.String(length=45), nullable=True))


def downgrade() -> None:
    op.drop_column("servers", "inner_address")
    op.drop_column("server_work", "said")
    op.drop_constraint("ck_server_work_role", "server_work", type_="check")
    op.drop_column("server_work", "role")
    op.drop_column("server_questions", "part_of")
    op.drop_constraint("uq_environments_server_id_bridge_port", "environments", type_="unique")
    op.drop_column("environments", "bridge_port")
    op.drop_index(op.f("ix_environment_servers_server_id"), table_name="environment_servers")
    op.drop_table("environment_servers")
