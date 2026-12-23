"""Questions to the assistant, and who may ask

Revision ID: a7c9e1f3b5d6
Revises: f6b8d0e2a4c5
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7c9e1f3b5d6"
down_revision: str | Sequence[str] | None = "f6b8d0e2a4c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistant_questions",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=True),
        sa.Column("deployment_id", sa.Uuid(), nullable=True),
        sa.Column("question", sa.String(length=2000), nullable=False),
        sa.Column("about", sa.String(length=200), nullable=False),
        sa.Column("may_look_at", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("may_propose", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="QUEUED", nullable=False),
        sa.Column("round", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "wanted", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column(
            "steps", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("answer", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("held_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("used_deployment_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('QUEUED','THINKING','LOOKING','DONE','FAILED')",
            name=op.f("ck_assistant_questions_ck_assistant_questions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployments.id"],
            name=op.f("fk_assistant_questions_deployment_id_deployments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["environments.id"],
            name=op.f("fk_assistant_questions_environment_id_environments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_assistant_questions_team_id_teams"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["used_deployment_id"],
            ["deployments.id"],
            name=op.f("fk_assistant_questions_used_deployment_id_deployments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_assistant_questions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_questions")),
    )
    op.create_index(
        op.f("ix_assistant_questions_deployment_id"),
        "assistant_questions",
        ["deployment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_questions_environment_id"),
        "assistant_questions",
        ["environment_id"],
        unique=False,
    )
    op.create_index(
        "ix_assistant_questions_open",
        "assistant_questions",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('QUEUED','THINKING')"),
    )
    op.create_index(
        "ix_assistant_questions_team_id_created_at",
        "assistant_questions",
        ["team_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_questions_thread_id"), "assistant_questions", ["thread_id"], unique=False
    )
    op.create_index(
        op.f("ix_assistant_questions_used_deployment_id"),
        "assistant_questions",
        ["used_deployment_id"],
        unique=False,
    )
    op.create_index(
        "ix_assistant_questions_user_id_created_at",
        "assistant_questions",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "assistant_notes",
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("look", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("found", sa.Text(), nullable=True),
        sa.Column("failed", sa.Boolean(), nullable=False),
        sa.Column("deployments", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("pages", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reading_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["assistant_questions.id"],
            name=op.f("fk_assistant_notes_question_id_assistant_questions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_notes")),
        prefixes=["UNLOGGED"],
    )
    op.create_index(
        "ix_assistant_notes_question_id_number",
        "assistant_notes",
        ["question_id", "number"],
        unique=True,
    )
    op.add_column(
        "environments",
        sa.Column("assistant_logs", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "teams",
        sa.Column("assistant", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("teams", "assistant")
    op.drop_column("environments", "assistant_logs")
    op.drop_index("ix_assistant_notes_question_id_number", table_name="assistant_notes")
    op.drop_table("assistant_notes")
    op.drop_index("ix_assistant_questions_user_id_created_at", table_name="assistant_questions")
    op.drop_index(
        op.f("ix_assistant_questions_used_deployment_id"), table_name="assistant_questions"
    )
    op.drop_index(op.f("ix_assistant_questions_thread_id"), table_name="assistant_questions")
    op.drop_index("ix_assistant_questions_team_id_created_at", table_name="assistant_questions")
    op.drop_index(
        "ix_assistant_questions_open",
        table_name="assistant_questions",
        postgresql_where=sa.text("status IN ('QUEUED','THINKING')"),
    )
    op.drop_index(op.f("ix_assistant_questions_environment_id"), table_name="assistant_questions")
    op.drop_index(op.f("ix_assistant_questions_deployment_id"), table_name="assistant_questions")
    op.drop_table("assistant_questions")
