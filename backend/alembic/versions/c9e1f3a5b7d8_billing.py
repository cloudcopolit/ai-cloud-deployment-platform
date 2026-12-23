"""Billing: versioned prices, days of use, invoices and payments; the end of a team

Revision ID: c9e1f3a5b7d8
Revises: b8d0f2a4c6e7
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c9e1f3a5b7d8"
down_revision: str | Sequence[str] | None = "b8d0f2a4c6e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = "kind IN ('MAKE_SUPERADMIN','PAUSE_PAYING_TEAM')"
AFTER = (
    "kind IN ('MAKE_SUPERADMIN','PAUSE_PAYING_TEAM','PUBLISH_PRICES','REFUND',"
    "'GIVE_CREDIT','NOTE_BANK_TRANSFER','TAKE_BACK_INVOICE')"
)

# What an invoice says stays as it was issued, whoever writes to the database.
KEEP_INVOICES = """
CREATE FUNCTION keep_invoices() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'invoices' THEN
        IF (NEW.number, NEW.team_id, NEW.period_start, NEW.period_end, NEW.currency, NEW.subtotal,
            NEW.credit, NEW.tax_percent, NEW.tax, NEW.total, NEW.issued_at)
           IS NOT DISTINCT FROM
           (OLD.number, OLD.team_id, OLD.period_start, OLD.period_end, OLD.currency, OLD.subtotal,
            OLD.credit, OLD.tax_percent, OLD.tax, OLD.total, OLD.issued_at) THEN
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION 'an invoice is never changed or deleted';
END;
$$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    op.create_table(
        "billing_accounts",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=True),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("tax_id", sa.String(length=64), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("extra_ai_runs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("budget_usd", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("budget_stops", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("budget_told", sa.Integer(), server_default="0", nullable=False),
        sa.Column("budget_told_on", sa.Date(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "budget_usd > 0", name=op.f("ck_billing_accounts_ck_billing_accounts_budget")
        ),
        sa.CheckConstraint(
            "extra_ai_runs >= 0", name=op.f("ck_billing_accounts_ck_billing_accounts_extra_ai_runs")
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
            name=op.f("fk_billing_accounts_team_id_teams"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("team_id", name=op.f("pk_billing_accounts")),
    )
    op.create_table(
        "price_versions",
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="USD", nullable=False),
        sa.Column("prices", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="PROPOSED", nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("made_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('PROPOSED','LIVE','RETIRED','REFUSED')",
            name=op.f("ck_price_versions_ck_price_versions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["made_by"],
            ["staff_users.id"],
            name=op.f("fk_price_versions_made_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["plans.id"],
            name=op.f("fk_price_versions_plan_id_plans"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_versions")),
        sa.UniqueConstraint("plan_id", "number", name=op.f("uq_price_versions_plan_id")),
    )
    op.create_index(
        "uq_price_versions_live",
        "price_versions",
        ["plan_id", "currency"],
        unique=True,
        postgresql_where=sa.text("status = 'LIVE'"),
    )
    op.create_table(
        "invoices",
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("plan_name", sa.String(length=100), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("subtotal", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("credit", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("tax_percent", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("tax", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("seller", sa.Text(), nullable=False),
        sa.Column("buyer", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=8), server_default="OPEN", nullable=False),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("told_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('OPEN','PAID','VOID')", name=op.f("ck_invoices_ck_invoices_status")
        ),
        sa.CheckConstraint("total >= 0", name=op.f("ck_invoices_ck_invoices_total")),
        sa.ForeignKeyConstraint(
            ["team_id"], ["teams.id"], name=op.f("fk_invoices_team_id_teams"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
        sa.UniqueConstraint("number", name=op.f("uq_invoices_number")),
    )
    op.create_index(
        "ix_invoices_open",
        "invoices",
        ["due_at"],
        unique=False,
        postgresql_where=sa.text("status = 'OPEN'"),
    )
    op.create_index(op.f("ix_invoices_team_id"), "invoices", ["team_id"], unique=False)
    op.create_index(
        "uq_invoices_team_id_period",
        "invoices",
        ["team_id", "period_start"],
        unique=True,
        postgresql_where=sa.text("status <> 'VOID'"),
    )
    op.create_table(
        "credits",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("given_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("amount <> 0", name=op.f("ck_credits_ck_credits_amount")),
        sa.ForeignKeyConstraint(
            ["given_by"],
            ["staff_users.id"],
            name=op.f("fk_credits_given_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_credits_invoice_id_invoices"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["teams.id"], name=op.f("fk_credits_team_id_teams"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credits")),
    )
    op.create_index(op.f("ix_credits_team_id"), "credits", ["team_id"], unique=False)
    op.create_table(
        "invoice_lines",
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("price_version_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("project", sa.String(length=300), nullable=True),
        sa.Column("text", sa.String(length=400), nullable=False),
        sa.Column("how", sa.String(length=400), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_invoice_lines_invoice_id_invoices"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["price_version_id"],
            ["price_versions.id"],
            name=op.f("fk_invoice_lines_price_version_id_price_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_invoice_lines_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoice_lines")),
        sa.UniqueConstraint("invoice_id", "position", name=op.f("uq_invoice_lines_invoice_id")),
    )
    op.create_table(
        "payments",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("provider_order", sa.String(length=64), nullable=False),
        sa.Column("provider_transaction", sa.String(length=64), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("status", sa.String(length=8), server_default="STARTED", nullable=False),
        sa.Column("started_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('STARTED','PAID','FAILED')", name=op.f("ck_payments_ck_payments_status")
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payments_ck_payments_amount")),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_payments_invoice_id_invoices"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["started_by"],
            ["users.id"],
            name=op.f("fk_payments_started_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["teams.id"], name=op.f("fk_payments_team_id_teams"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
        sa.UniqueConstraint("provider", "provider_order", name=op.f("uq_payments_provider")),
    )
    op.create_index(op.f("ix_payments_team_id"), "payments", ["team_id"], unique=False)
    op.create_index(op.f("ix_payments_invoice_id"), "payments", ["invoice_id"], unique=False)
    op.create_table(
        "usage_days",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("environment_id", sa.Uuid(), nullable=True),
        sa.Column("server_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=300), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("basis", sa.String(length=8), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('ENVIRONMENT','COPY','SERVER','AI_RUNS')",
            name=op.f("ck_usage_days_ck_usage_days_kind"),
        ),
        sa.CheckConstraint("quantity >= 0", name=op.f("ck_usage_days_ck_usage_days_quantity")),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["environments.id"],
            name=op.f("fk_usage_days_environment_id_environments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_usage_days_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["server_id"],
            ["servers.id"],
            name=op.f("fk_usage_days_server_id_servers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["teams.id"], name=op.f("fk_usage_days_team_id_teams"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_days")),
        sa.UniqueConstraint(
            "team_id",
            "day",
            "kind",
            "environment_id",
            "server_id",
            name="uq_usage_days_subject",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "payment_events",
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("event_key", sa.String(length=128), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("facts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_payment_events_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_events")),
        sa.UniqueConstraint("provider", "event_key", name=op.f("uq_payment_events_provider")),
    )
    op.create_index(
        op.f("ix_payment_events_payment_id"), "payment_events", ["payment_id"], unique=False
    )
    op.create_index(
        op.f("ix_payment_events_received_at"), "payment_events", ["received_at"], unique=False
    )
    op.create_table(
        "refunds",
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=8), server_default="WAITING", nullable=False),
        sa.Column("asked_by", sa.Uuid(), nullable=False),
        sa.Column("agreed_by", sa.Uuid(), nullable=True),
        sa.Column("provider_transaction", sa.String(length=64), nullable=True),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('WAITING','SENDING','DONE','FAILED')",
            name=op.f("ck_refunds_ck_refunds_status"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_refunds_ck_refunds_amount")),
        sa.ForeignKeyConstraint(
            ["agreed_by"],
            ["staff_users.id"],
            name=op.f("fk_refunds_agreed_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["asked_by"],
            ["staff_users.id"],
            name=op.f("fk_refunds_asked_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_refunds_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refunds")),
    )
    op.create_index(op.f("ix_refunds_payment_id"), "refunds", ["payment_id"], unique=False)
    op.add_column("ai_calls", sa.Column("analysis_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_ai_calls_analysis_id_repository_analyses"),
        "ai_calls",
        "repository_analyses",
        ["analysis_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column(
        "aws_accounts",
        sa.Column("reads_costs", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "aws_accounts", sa.Column("costs_read_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("aws_accounts", sa.Column("costs_error", sa.String(length=300), nullable=True))
    op.add_column(
        "environments", sa.Column("detached_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("subscriptions", sa.Column("price_version_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_subscriptions_price_version_id_price_versions"),
        "subscriptions",
        "price_versions",
        ["price_version_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column("teams", sa.Column("unpaid_since", sa.DateTime(timezone=True), nullable=True))
    op.add_column("teams", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("teams", sa.Column("forgotten_at", sa.DateTime(timezone=True), nullable=True))

    op.execute(KEEP_INVOICES)
    for table in ("invoices", "invoice_lines"):
        op.execute(
            f"CREATE TRIGGER keep_{table} BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION keep_invoices()"
        )
    op.drop_constraint("ck_staff_changes_kind", "staff_changes", type_="check")
    op.create_check_constraint("ck_staff_changes_kind", "staff_changes", AFTER)
    # members were never meant to cost anything; the one paid plan so far becomes Pro
    op.execute("UPDATE plans SET code = 'PRO', name = 'Pro', limits = '{}' WHERE code = 'STANDARD'")
    op.execute(
        "UPDATE plans SET limits = "
        """'{"max_projects": 1, "max_environments": 1, "production": false}' """
        "WHERE code = 'FREE'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE plans SET code = 'STANDARD', name = 'Standard', limits = "
        """'{"max_projects": 10, "max_team_members": 10, "max_deployments_per_month": 200}' """
        "WHERE code = 'PRO'"
    )
    op.execute(
        "UPDATE plans SET limits = "
        """'{"max_projects": 1, "max_team_members": 3, "max_deployments_per_month": 10}' """
        "WHERE code = 'FREE'"
    )
    op.drop_constraint("ck_staff_changes_kind", "staff_changes", type_="check")
    op.create_check_constraint("ck_staff_changes_kind", "staff_changes", BEFORE)
    op.drop_column("teams", "forgotten_at")
    op.drop_column("teams", "closed_at")
    op.drop_column("teams", "unpaid_since")
    op.drop_constraint(
        op.f("fk_subscriptions_price_version_id_price_versions"),
        "subscriptions",
        type_="foreignkey",
    )
    op.drop_column("subscriptions", "price_version_id")
    op.drop_column("environments", "detached_at")
    op.drop_column("aws_accounts", "costs_error")
    op.drop_column("aws_accounts", "costs_read_at")
    op.drop_column("aws_accounts", "reads_costs")
    op.drop_constraint(
        op.f("fk_ai_calls_analysis_id_repository_analyses"), "ai_calls", type_="foreignkey"
    )
    op.drop_column("ai_calls", "analysis_id")
    op.drop_index(op.f("ix_refunds_payment_id"), table_name="refunds")
    op.drop_table("refunds")
    op.drop_index(op.f("ix_payment_events_received_at"), table_name="payment_events")
    op.drop_index(op.f("ix_payment_events_payment_id"), table_name="payment_events")
    op.drop_table("payment_events")
    op.drop_table("usage_days")
    op.drop_index(op.f("ix_payments_invoice_id"), table_name="payments")
    op.drop_index(op.f("ix_payments_team_id"), table_name="payments")
    op.drop_table("payments")
    op.drop_table("invoice_lines")
    op.drop_index(op.f("ix_credits_team_id"), table_name="credits")
    op.drop_table("credits")
    op.drop_index(
        "uq_invoices_team_id_period",
        table_name="invoices",
        postgresql_where=sa.text("status <> 'VOID'"),
    )
    op.drop_index(op.f("ix_invoices_team_id"), table_name="invoices")
    op.drop_index(
        "ix_invoices_open", table_name="invoices", postgresql_where=sa.text("status = 'OPEN'")
    )
    op.drop_table("invoices")
    op.drop_index(
        "uq_price_versions_live",
        table_name="price_versions",
        postgresql_where=sa.text("status = 'LIVE'"),
    )
    op.drop_table("price_versions")
    op.drop_table("billing_accounts")
    op.execute("DROP FUNCTION keep_invoices()")
