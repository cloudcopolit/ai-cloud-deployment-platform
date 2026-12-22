"""Named roles, exceptions per project and environment, invitations, API tokens, and two people
per deployment.

Revision ID: d9f1b3c5a7e2
Revises: c4e8a2d6f0b1
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d9f1b3c5a7e2"
down_revision: str | Sequence[str] | None = "c4e8a2d6f0b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = "'OWNER','ADMIN','DEVELOPER','APPROVER','BILLING','VIEWER'"
OLD_ROLES = "'OWNER','ADMIN','MEMBER'"


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def _references(**columns: str) -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint([column], [f"{table}.id"], ondelete="RESTRICT")
        for column, table in columns.items()
    ]


def upgrade() -> None:
    op.drop_constraint("role_valid", "team_members", type_="check")
    op.execute("UPDATE team_members SET role = 'DEVELOPER' WHERE role = 'MEMBER'")
    op.create_check_constraint("role_valid", "team_members", f"role IN ({ROLES})")

    op.add_column("users", sa.Column("github_login", sa.String(39), nullable=True))
    op.create_index("ix_users_github_login", "users", ["github_login"])
    for name in ("restricted", "four_eyes"):
        op.add_column(
            "environments",
            sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()),
        )

    op.create_table(
        "role_overrides",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("environment_id", sa.UUID(), nullable=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id"),
        *_references(
            team_id="teams",
            user_id="users",
            project_id="projects",
            environment_id="environments",
            created_by="users",
        ),
        sa.CheckConstraint(f"role IN ({ROLES}) AND role <> 'OWNER'", name="ck_role_overrides_role"),
    )
    op.create_index(
        "uq_role_overrides_place",
        "role_overrides",
        ["user_id", "project_id", "environment_id"],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )

    op.create_table(
        "team_invitations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("github_login", sa.String(39), nullable=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("invited_by", sa.UUID(), nullable=False),
        _created_at(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by", sa.UUID(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        *_references(team_id="teams", invited_by="users", accepted_by="users"),
        sa.UniqueConstraint("token_hash"),
        sa.CheckConstraint(f"role IN ({ROLES})", name="ck_team_invitations_role"),
        sa.CheckConstraint(
            "(email IS NULL) <> (github_login IS NULL)", name="ck_team_invitations_one_person"
        ),
    )

    op.create_table(
        "api_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("prefix", sa.String(12), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "scopes", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        _created_at(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        *_references(team_id="teams", user_id="users"),
        sa.UniqueConstraint("token_hash"),
    )
    for table, columns in {
        "role_overrides": ("team_id", "project_id", "environment_id", "created_by"),
        "team_invitations": ("team_id", "invited_by", "accepted_by"),
        "api_tokens": ("team_id", "user_id"),
    }.items():
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table in ("api_tokens", "team_invitations", "role_overrides"):
        op.drop_table(table)
    for name in ("four_eyes", "restricted"):
        op.drop_column("environments", name)
    op.drop_index("ix_users_github_login", table_name="users")
    op.drop_column("users", "github_login")
    op.drop_constraint("role_valid", "team_members", type_="check")
    op.execute(
        "UPDATE team_members SET role = 'MEMBER' WHERE role NOT IN ('OWNER', 'ADMIN', 'MEMBER')"
    )
    op.create_check_constraint("role_valid", "team_members", f"role IN ({OLD_ROLES})")
