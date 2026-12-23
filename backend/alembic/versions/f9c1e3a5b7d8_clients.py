"""Clients of a team, and whose turn it is (ADR-087, ADR-088)

Revision ID: f9c1e3a5b7d8
Revises: e8b0d2f4a6c7
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f9c1e3a5b7d8"
down_revision: str | Sequence[str] | None = "e8b0d2f4a6c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ONE_CLIENT = "client_id IS NULL OR role IN ('DEVELOPER','APPROVER','VIEWER')"
# Clients somebody was invited to, and teams they are in without such a limit. A key counts in its
# own team only, as in cloudpilot_teams() (ADR-081).
LIMITS = {
    "cloudpilot_clients": ("client_id", "client_id IS NOT NULL"),
    "cloudpilot_whole_teams": ("team_id", "client_id IS NULL"),
}
OWN_TEAMS = "projects.team_id = ANY ((SELECT cloudpilot_teams())::uuid[])"
_WHOLE = "team_id = ANY ((SELECT cloudpilot_whole_teams())::uuid[])"
_CLIENTS = "= ANY ((SELECT cloudpilot_clients())::uuid[])"
# everything inside of a project follows the rule of projects
OWN_PROJECTS = f"projects.{_WHOLE} OR projects.client_id {_CLIENTS}"
OWN_CLIENTS = f"clients.{_WHOLE} OR clients.id {_CLIENTS}"


def _rule(table: str, rule: str) -> None:
    op.execute(
        f"CREATE POLICY own_teams ON {table} AS RESTRICTIVE TO cloudpilot_person "
        f"USING ({rule}) WITH CHECK ({rule})"
    )


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("report_language", sa.String(length=2), server_default="en", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "report_language IN ('en','ar')", name=op.f("ck_clients_report_language")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_clients_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["teams.id"], name=op.f("fk_clients_team_id_teams"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clients")),
        sa.UniqueConstraint("team_id", "id", name="uq_clients_team_id_id"),
    )
    op.create_index(op.f("ix_clients_created_by"), "clients", ["created_by"], unique=False)
    op.create_index(
        "uq_clients_team_id_name",
        "clients",
        ["team_id", sa.literal_column("lower(name)")],
        unique=True,
        postgresql_where=sa.text("archived_at IS NULL"),
    )
    op.add_column("aws_accounts", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_aws_accounts_client_id"), "aws_accounts", ["client_id"], unique=False)
    op.create_foreign_key(
        "fk_aws_accounts_client",
        "aws_accounts",
        "clients",
        ["team_id", "client_id"],
        ["team_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_deployments_started_at", "deployments", ["started_at"], unique=False)
    op.add_column("projects", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_projects_client_id"), "projects", ["client_id"], unique=False)
    op.create_foreign_key(
        "fk_projects_client",
        "projects",
        "clients",
        ["team_id", "client_id"],
        ["team_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_repository_analyses_started_at", "repository_analyses", ["started_at"], unique=False
    )
    op.add_column("servers", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_servers_client_id"), "servers", ["client_id"], unique=False)
    op.create_foreign_key(
        "fk_servers_client",
        "servers",
        "clients",
        ["team_id", "client_id"],
        ["team_id", "id"],
        ondelete="RESTRICT",
    )
    op.add_column("team_invitations", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_team_invitations_client_id"), "team_invitations", ["client_id"], unique=False
    )
    op.create_foreign_key(
        "fk_team_invitations_client",
        "team_invitations",
        "clients",
        ["team_id", "client_id"],
        ["team_id", "id"],
        ondelete="RESTRICT",
    )
    op.add_column("team_members", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_team_members_client_id"), "team_members", ["client_id"], unique=False)
    op.create_foreign_key(
        "fk_team_members_client",
        "team_members",
        "clients",
        ["team_id", "client_id"],
        ["team_id", "id"],
        ondelete="RESTRICT",
    )

    for table in ("team_members", "team_invitations"):
        op.create_check_constraint(op.f(f"ck_{table}_one_client"), table, ONE_CLIENT)
    for name, (what, which) in LIMITS.items():
        op.execute(
            f"""
            CREATE FUNCTION {name}() RETURNS uuid[]
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
                SELECT coalesce(array_agg({what}), '{{}}') FROM team_members
                WHERE user_id = nullif(current_setting('cloudpilot.person', true), '')::uuid
                  AND {which}
                  AND team_id = coalesce(
                      nullif(current_setting('cloudpilot.team', true), '')::uuid, team_id)
            $$
            """  # noqa: S608 - names from this file
        )
    op.execute("ALTER TABLE clients ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY everybody ON clients USING (true) WITH CHECK (true)")
    _rule("clients", OWN_CLIENTS)
    op.execute("DROP POLICY own_teams ON projects")
    _rule("projects", OWN_PROJECTS)


def downgrade() -> None:
    op.execute("DROP POLICY own_teams ON projects")
    _rule("projects", OWN_TEAMS)
    op.execute("DROP POLICY own_teams ON clients")
    for name in LIMITS:
        op.execute(f"DROP FUNCTION {name}()")
    for table in ("team_members", "team_invitations"):
        op.drop_constraint(op.f(f"ck_{table}_one_client"), table, type_="check")
    op.drop_constraint("fk_team_members_client", "team_members", type_="foreignkey")
    op.drop_index(op.f("ix_team_members_client_id"), table_name="team_members")
    op.drop_column("team_members", "client_id")
    op.drop_constraint("fk_team_invitations_client", "team_invitations", type_="foreignkey")
    op.drop_index(op.f("ix_team_invitations_client_id"), table_name="team_invitations")
    op.drop_column("team_invitations", "client_id")
    op.drop_constraint("fk_servers_client", "servers", type_="foreignkey")
    op.drop_index(op.f("ix_servers_client_id"), table_name="servers")
    op.drop_column("servers", "client_id")
    op.drop_index("ix_repository_analyses_started_at", table_name="repository_analyses")
    op.drop_constraint("fk_projects_client", "projects", type_="foreignkey")
    op.drop_index(op.f("ix_projects_client_id"), table_name="projects")
    op.drop_column("projects", "client_id")
    op.drop_index("ix_deployments_started_at", table_name="deployments")
    op.drop_constraint("fk_aws_accounts_client", "aws_accounts", type_="foreignkey")
    op.drop_index(op.f("ix_aws_accounts_client_id"), table_name="aws_accounts")
    op.drop_column("aws_accounts", "client_id")
    op.drop_index(
        "uq_clients_team_id_name",
        table_name="clients",
        postgresql_where=sa.text("archived_at IS NULL"),
    )
    op.drop_index(op.f("ix_clients_created_by"), table_name="clients")
    op.drop_table("clients")
