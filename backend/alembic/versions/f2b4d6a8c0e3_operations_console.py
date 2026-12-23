"""The operations console: staff, their sessions, changes and audit log, switches, limits for one
team, paused teams, and what every call to a language model cost.

Revision ID: f2b4d6a8c0e3
Revises: e3a5c7b9d1f4
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2b4d6a8c0e3"
down_revision: str | Sequence[str] | None = "e3a5c7b9d1f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _time(name: str, *, now: bool = False, needed: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=not (now or needed),
        server_default=sa.func.now() if now else None,
    )


NO_FIELDS, NO_ITEMS = sa.text("'{}'::jsonb"), sa.text("'[]'::jsonb")


def _json(name: str, empty: sa.TextClause) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(), nullable=False, server_default=empty)


def _references(**columns: str) -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint([column], [f"{table}.id"], ondelete="RESTRICT")
        for column, table in columns.items()
    ]


def upgrade() -> None:
    op.add_column("teams", _time("paused_at"))
    op.add_column("teams", sa.Column("paused_reason", sa.String(300), nullable=True))
    op.add_column("deployments", _time("replan_at"))

    op.create_table(
        "staff_users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("github_login", sa.String(39), nullable=False),
        sa.Column("github_user_id", sa.String(50), nullable=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("added_by", sa.UUID(), nullable=True),
        _time("created_at", now=True),
        _time("signed_in_at"),
        _time("removed_at"),
        sa.PrimaryKeyConstraint("id"),
        *_references(added_by="staff_users"),
        sa.UniqueConstraint("github_login", name="uq_staff_users_github_login"),
        sa.UniqueConstraint("github_user_id", name="uq_staff_users_github_user_id"),
        sa.CheckConstraint(
            "role IN ('SUPPORT','BILLING','ENGINEER','SUPERADMIN')", name="ck_staff_users_role"
        ),
        sa.CheckConstraint("github_login = lower(github_login)", name="ck_staff_users_login"),
    )
    op.create_table(
        "staff_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("staff_id", sa.UUID(), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        _time("created_at", now=True),
        _time("used_at", now=True),
        _time("expires_at", needed=True),
        _time("ended_at"),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        *_references(staff_id="staff_users"),
        sa.UniqueConstraint("key_hash", name="uq_staff_sessions_key_hash"),
    )
    op.create_index("ix_staff_sessions_staff_id", "staff_sessions", ["staff_id"])
    op.create_table(
        "staff_audit_logs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("staff_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=True),
        sa.Column("team_id", sa.UUID(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        _json("details", NO_FIELDS),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("prev_hash", sa.String(64), nullable=True),
        sa.Column("entry_hash", sa.String(64), nullable=False),
        _time("created_at", now=True),
        sa.PrimaryKeyConstraint("id"),
        *_references(staff_id="staff_users", team_id="teams"),
    )
    for column in ("created_at", "staff_id", "team_id"):
        op.create_index(f"ix_staff_audit_logs_{column}", "staff_audit_logs", [column])
    op.execute(
        """
        CREATE FUNCTION cloudpilot_staff_audit_logs_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'staff_audit_logs is append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER staff_audit_logs_append_only
        BEFORE UPDATE OR DELETE ON staff_audit_logs
        FOR EACH ROW EXECUTE FUNCTION cloudpilot_staff_audit_logs_append_only();
        """
    )
    op.create_table(
        "staff_changes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("asked_by", sa.UUID(), nullable=False),
        sa.Column("decided_by", sa.UUID(), nullable=True),
        _time("created_at", now=True),
        _time("expires_at", needed=True),
        _time("decided_at"),
        sa.PrimaryKeyConstraint("id"),
        *_references(asked_by="staff_users", decided_by="staff_users"),
        sa.CheckConstraint(
            "kind IN ('MAKE_SUPERADMIN','PAUSE_PAYING_TEAM')", name="ck_staff_changes_kind"
        ),
        sa.CheckConstraint(
            "status IN ('WAITING','DONE','REFUSED','EXPIRED')", name="ck_staff_changes_status"
        ),
        sa.CheckConstraint(
            "status <> 'DONE' OR (decided_by IS NOT NULL AND decided_by <> asked_by)",
            name="ck_staff_changes_two_people",
        ),
    )
    op.create_index("ix_staff_changes_status", "staff_changes", ["status"])
    op.create_table(
        "switches",
        sa.Column("key", sa.String(32), nullable=False),
        sa.Column("on", sa.Boolean(), nullable=False),
        _json("except_teams", NO_ITEMS),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("changed_by", sa.UUID(), nullable=False),
        _time("changed_at", now=True),
        sa.PrimaryKeyConstraint("key"),
        *_references(changed_by="staff_users"),
    )
    op.create_table(
        "limit_overrides",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("limit_key", sa.String(48), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
        _time("until", needed=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("made_by", sa.UUID(), nullable=False),
        _time("created_at", now=True),
        _time("ended_at"),
        sa.PrimaryKeyConstraint("id"),
        *_references(team_id="teams", made_by="staff_users"),
        sa.CheckConstraint("value >= 0", name="ck_limit_overrides_value"),
    )
    op.create_index(
        "uq_limit_overrides_team_id_limit_key",
        "limit_overrides",
        ["team_id", "limit_key"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "ai_calls",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=True),
        sa.Column("task", sa.String(48), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        _time("created_at", now=True),
        sa.PrimaryKeyConstraint("id"),
        *_references(team_id="teams"),
    )
    op.create_index("ix_ai_calls_created_at", "ai_calls", ["created_at"])
    op.create_index("ix_ai_calls_team_id_created_at", "ai_calls", ["team_id", "created_at"])


def downgrade() -> None:
    for table in ("ai_calls", "limit_overrides", "switches", "staff_changes", "staff_audit_logs"):
        op.drop_table(table)
    op.execute("DROP FUNCTION cloudpilot_staff_audit_logs_append_only()")
    op.drop_table("staff_sessions")
    op.drop_table("staff_users")
    op.drop_column("deployments", "replan_at")
    op.drop_column("teams", "paused_reason")
    op.drop_column("teams", "paused_at")
