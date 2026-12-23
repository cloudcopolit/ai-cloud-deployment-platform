"""Seals of the logs, support with consent, announcements, signs of life

Revision ID: d0f2a4c6b8e9
Revises: c9e1f3a5b7d8
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d0f2a4c6b8e9"
down_revision: str | Sequence[str] | None = "c9e1f3a5b7d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_seals",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("logs", sa.Integer(), nullable=False),
        sa.Column(
            "sealed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_audit_seals")),
    )
    op.create_table(
        "process_beats",
        sa.Column("service", sa.String(length=16), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("service", name=op.f("pk_process_beats")),
    )
    op.create_table(
        "announcements",
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column(
            "parts", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("said", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("made_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('INCIDENT','MAINTENANCE')",
            name=op.f("ck_announcements_ck_announcements_kind"),
        ),
        sa.CheckConstraint(
            "ends_at IS NULL OR ends_at >= starts_at",
            name=op.f("ck_announcements_ck_announcements_order"),
        ),
        sa.ForeignKeyConstraint(
            ["made_by"],
            ["staff_users.id"],
            name=op.f("fk_announcements_made_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_announcements")),
    )
    op.create_index("ix_announcements_starts_at", "announcements", ["starts_at"], unique=False)
    op.create_table(
        "support_consents",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("given_by", sa.Uuid(), nullable=False),
        sa.Column(
            "given_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["given_by"],
            ["users.id"],
            name=op.f("fk_support_consents_given_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_support_consents_team_id_teams"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_support_consents")),
    )
    op.create_index(
        op.f("ix_support_consents_given_by"), "support_consents", ["given_by"], unique=False
    )
    op.create_index(
        "uq_support_consents_open",
        "support_consents",
        ["team_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "support_visits",
        sa.Column("consent_id", sa.Uuid(), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("staff_id", sa.Uuid(), nullable=False),
        sa.Column("staff_login", sa.String(length=39), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("told_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["consent_id"],
            ["support_consents.id"],
            name=op.f("fk_support_visits_consent_id_support_consents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["staff_id"],
            ["staff_users.id"],
            name=op.f("fk_support_visits_staff_id_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_support_visits_team_id_teams"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_support_visits")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_support_visits_key_hash")),
    )
    op.create_index(
        op.f("ix_support_visits_consent_id"), "support_visits", ["consent_id"], unique=False
    )
    op.create_index(op.f("ix_support_visits_team_id"), "support_visits", ["team_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_support_visits_team_id"), table_name="support_visits")
    op.drop_index(op.f("ix_support_visits_consent_id"), table_name="support_visits")
    op.drop_table("support_visits")
    op.drop_index(
        "uq_support_consents_open",
        table_name="support_consents",
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.drop_index(op.f("ix_support_consents_given_by"), table_name="support_consents")
    op.drop_table("support_consents")
    op.drop_index("ix_announcements_starts_at", table_name="announcements")
    op.drop_table("announcements")
    op.drop_table("process_beats")
    op.drop_table("audit_seals")
