"""Copies for pull requests, working hours, and pipelines that need no key

Revision ID: b8d0f2a4c6e7
Revises: a7c9e1f3b5d6
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8d0f2a4c6e7"
down_revision: str | Sequence[str] | None = "a7c9e1f3b5d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pipeline_trusts",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("github_repository_id", sa.String(length=50), nullable=False),
        sa.Column("repository", sa.String(length=200), nullable=False),
        sa.Column("ref", sa.String(length=255), nullable=False),
        sa.Column("github_environment", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_pipeline_trusts_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["environments.id"],
            name=op.f("fk_pipeline_trusts_environment_id_environments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pipeline_trusts")),
    )
    op.create_index(
        op.f("ix_pipeline_trusts_created_by"), "pipeline_trusts", ["created_by"], unique=False
    )
    op.create_index(
        op.f("ix_pipeline_trusts_environment_id"),
        "pipeline_trusts",
        ["environment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pipeline_trusts_github_repository_id"),
        "pipeline_trusts",
        ["github_repository_id"],
        unique=False,
    )
    op.add_column(
        "deliveries",
        sa.Column("from_pipeline", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("api_tokens", sa.Column("environment_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_api_tokens_environment_id"), "api_tokens", ["environment_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_api_tokens_environment_id_environments"),
        "api_tokens",
        "environments",
        ["environment_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column(
        "environments",
        sa.Column(
            "previews",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "environments", sa.Column("previews_checked_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("environments", sa.Column("preview_of_id", sa.Uuid(), nullable=True))
    op.add_column(
        "environments", sa.Column("preview", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
    op.add_column(
        "environments", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "environments",
        sa.Column(
            "hours",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "environments", sa.Column("power", sa.String(length=8), server_default="ON", nullable=False)
    )
    op.add_column(
        "environments", sa.Column("power_since", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("environments", sa.Column("power_error", sa.String(length=300), nullable=True))
    op.add_column(
        "environments", sa.Column("power_next_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "environments", sa.Column("awake_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        op.f("ix_environments_preview_of_id"), "environments", ["preview_of_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_environments_preview_of_id_environments"),
        "environments",
        "environments",
        ["preview_of_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_environments_ck_environments_power"),
        "environments",
        "power IN ('ON','STOPPING','OFF','STARTING')",
    )
    op.create_check_constraint(
        op.f("ck_environments_ck_environments_preview_whole"),
        "environments",
        "(preview_of_id IS NULL) = (preview IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_environments_ck_environments_preview_whole"), "environments")
    op.drop_constraint(op.f("ck_environments_ck_environments_power"), "environments")
    op.drop_constraint(
        op.f("fk_environments_preview_of_id_environments"), "environments", type_="foreignkey"
    )
    op.drop_index(op.f("ix_environments_preview_of_id"), table_name="environments")
    op.drop_column("environments", "awake_until")
    op.drop_column("environments", "power_next_at")
    op.drop_column("environments", "power_error")
    op.drop_column("environments", "power_since")
    op.drop_column("environments", "power")
    op.drop_column("environments", "hours")
    op.drop_column("environments", "expires_at")
    op.drop_column("environments", "preview")
    op.drop_column("environments", "preview_of_id")
    op.drop_column("environments", "previews_checked_at")
    op.drop_column("environments", "previews")
    op.drop_constraint(
        op.f("fk_api_tokens_environment_id_environments"), "api_tokens", type_="foreignkey"
    )
    op.drop_index(op.f("ix_api_tokens_environment_id"), table_name="api_tokens")
    op.drop_column("api_tokens", "environment_id")
    op.drop_column("deliveries", "from_pipeline")
    op.drop_index(op.f("ix_pipeline_trusts_github_repository_id"), table_name="pipeline_trusts")
    op.drop_index(op.f("ix_pipeline_trusts_environment_id"), table_name="pipeline_trusts")
    op.drop_index(op.f("ix_pipeline_trusts_created_by"), table_name="pipeline_trusts")
    op.drop_table("pipeline_trusts")
