"""Apps of others that act for a person (ADR-078).

Revision ID: e1a3b5d7f9c0
Revises: d0f2a4c6b8e9
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e1a3b5d7f9c0"
down_revision: str | Sequence[str] | None = "d0f2a4c6b8e9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "connected_apps",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.String(length=2000), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=True),
        sa.Column("goes_to", sa.String(length=255), nullable=False),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("code_hash", sa.String(length=64), nullable=True),
        sa.Column("code_challenge", sa.String(length=43), nullable=True),
        sa.Column("code_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("redirect_uri", sa.String(length=2000), nullable=False),
        sa.Column("refresh_hash", sa.String(length=64), nullable=True),
        sa.Column("refresh_before", sa.String(length=64), nullable=True),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_connected_apps_team_id_teams"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_connected_apps_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connected_apps")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_connected_apps_code_hash")),
        sa.UniqueConstraint("refresh_hash", name=op.f("uq_connected_apps_refresh_hash")),
    )
    op.create_index(
        op.f("ix_connected_apps_refresh_before"), "connected_apps", ["refresh_before"], unique=False
    )
    op.create_index(op.f("ix_connected_apps_team_id"), "connected_apps", ["team_id"], unique=False)
    op.create_index(op.f("ix_connected_apps_user_id"), "connected_apps", ["user_id"], unique=False)
    op.add_column("api_tokens", sa.Column("app_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_api_tokens_app_id"), "api_tokens", ["app_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_api_tokens_app_id_connected_apps"),
        "api_tokens",
        "connected_apps",
        ["app_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column(
        "teams", sa.Column("apps", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )


def downgrade() -> None:
    op.drop_column("teams", "apps")
    op.drop_constraint(
        op.f("fk_api_tokens_app_id_connected_apps"), "api_tokens", type_="foreignkey"
    )
    op.drop_index(op.f("ix_api_tokens_app_id"), table_name="api_tokens")
    op.drop_column("api_tokens", "app_id")
    op.drop_index(op.f("ix_connected_apps_user_id"), table_name="connected_apps")
    op.drop_index(op.f("ix_connected_apps_team_id"), table_name="connected_apps")
    op.drop_index(op.f("ix_connected_apps_refresh_before"), table_name="connected_apps")
    op.drop_table("connected_apps")
