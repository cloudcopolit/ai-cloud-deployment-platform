"""GitLab as a host of code (ADR-083)

Revision ID: d7a9c1e3f5b6
Revises: c6f8b0d2e4a5
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7a9c1e3f5b6"
down_revision: str | Sequence[str] | None = "c6f8b0d2e4a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# names that said GitHub and mean the host of the code, whichever it is
RENAMED = (
    ("deliveries", "github_deployment_id", "host_deployment_id"),
    ("deliveries", "github_state", "host_state"),
    ("pipeline_trusts", "github_repository_id", "host_repository_id"),
    ("pipeline_trusts", "github_environment", "job_environment"),
    ("repositories", "github_repository_id", "host_repository_id"),
)
OLD_RULE, NEW_RULE = "show_on_github", "show_in_repository"
MODES = "'GITHUB_APP','TOKEN','ANONYMOUS'"


def _rename_rule(old: str, new: str) -> None:
    op.execute(
        f"UPDATE environments SET delivery = (delivery - '{old}') || "  # noqa: S608 - our names
        f"jsonb_build_object('{new}', delivery -> '{old}') WHERE delivery ? '{old}'"
    )


def _modes(allowed: str) -> None:
    op.drop_constraint(op.f("ck_repositories_access_mode_valid"), "repositories", type_="check")
    op.create_check_constraint(
        op.f("ck_repositories_access_mode_valid"), "repositories", f"access_mode IN ({allowed})"
    )


def upgrade() -> None:
    op.create_table(
        "code_connections",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("host", sa.String(length=8), nullable=False),
        sa.Column("account_id", sa.String(length=50), nullable=False),
        sa.Column("account_name", sa.String(length=255), nullable=False),
        sa.Column("writes", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("box", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_reason", sa.String(length=200), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("host IN ('GITLAB')", name=op.f("ck_code_connections_host_valid")),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_code_connections_team_id_teams"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_code_connections_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_code_connections")),
    )
    op.create_index(
        op.f("ix_code_connections_team_id"), "code_connections", ["team_id"], unique=False
    )
    op.create_index(
        op.f("ix_code_connections_user_id"), "code_connections", ["user_id"], unique=False
    )
    op.create_index(
        "uq_code_connections_one_each",
        "code_connections",
        ["team_id", "user_id", "host"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    # its rule, like that of every table of a team (ADR-081)
    mine = "code_connections.team_id = ANY ((SELECT cloudpilot_teams())::uuid[])"
    op.execute("ALTER TABLE code_connections ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY everybody ON code_connections USING (true) WITH CHECK (true)")
    op.execute(
        "CREATE POLICY own_teams ON code_connections AS RESTRICTIVE TO cloudpilot_person "
        f"USING ({mine}) WITH CHECK ({mine})"
    )

    for table, old, new in RENAMED:
        op.alter_column(table, old, new_column_name=new)
    op.execute(
        "ALTER INDEX ix_pipeline_trusts_github_repository_id RENAME TO ix_pipeline_trusts_host_repository_id"
    )
    _rename_rule(OLD_RULE, NEW_RULE)

    for table in ("pipeline_trusts", "repositories"):
        op.add_column(
            table,
            sa.Column(
                "host", sa.String(length=8), server_default=sa.text("'GITHUB'"), nullable=False
            ),
        )
        op.create_check_constraint(
            op.f(f"ck_{table}_host_valid"), table, "host IN ('GITHUB','GITLAB')"
        )
    op.add_column("repositories", sa.Column("connection_id", sa.Uuid(), nullable=True))
    op.add_column("repositories", sa.Column("hook_id", sa.String(length=32), nullable=True))
    op.add_column(
        "repositories", sa.Column("hook_secret_hash", sa.String(length=64), nullable=True)
    )
    op.create_index(op.f("ix_repositories_connection_id"), "repositories", ["connection_id"])
    op.create_foreign_key(
        op.f("fk_repositories_connection_id_code_connections"),
        "repositories",
        "code_connections",
        ["connection_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(op.f("uq_repositories_project_id"), "repositories", type_="unique")
    op.create_unique_constraint(
        op.f("uq_repositories_project_id"),
        "repositories",
        ["project_id", "host", "host_repository_id"],
    )
    _modes(f"{MODES},'CONNECTION'")


def downgrade() -> None:
    op.execute("UPDATE repositories SET access_mode = 'ANONYMOUS' WHERE access_mode = 'CONNECTION'")
    _modes(MODES)
    op.drop_constraint(op.f("uq_repositories_project_id"), "repositories", type_="unique")
    op.create_unique_constraint(
        op.f("uq_repositories_project_id"), "repositories", ["project_id", "host_repository_id"]
    )
    op.drop_constraint(
        op.f("fk_repositories_connection_id_code_connections"), "repositories", type_="foreignkey"
    )
    op.drop_index(op.f("ix_repositories_connection_id"), table_name="repositories")
    for column in ("hook_secret_hash", "hook_id", "connection_id"):
        op.drop_column("repositories", column)
    for table in ("pipeline_trusts", "repositories"):
        op.drop_constraint(op.f(f"ck_{table}_host_valid"), table, type_="check")
        op.drop_column(table, "host")
    _rename_rule(NEW_RULE, OLD_RULE)
    op.execute(
        "ALTER INDEX ix_pipeline_trusts_host_repository_id RENAME TO ix_pipeline_trusts_github_repository_id"
    )
    for table, old, new in RENAMED:
        op.alter_column(table, new, new_column_name=old)
    op.drop_table("code_connections")
