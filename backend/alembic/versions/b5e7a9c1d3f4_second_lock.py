"""A second lock between teams: what a request of a person can reach at all (ADR-081)

Revision ID: b5e7a9c1d3f4
Revises: a4d6f8b0c2e3
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b5e7a9c1d3f4"
down_revision: str | Sequence[str] | None = "a4d6f8b0c2e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "cloudpilot_person"
# Written out here on purpose: a migration does not change when app/db/tenancy.py does.
BY_TEAM = [
    "ai_calls",
    "api_tokens",
    "audit_logs",
    "aws_accounts",
    "billing_accounts",
    "connected_apps",
    "credits",
    "invoices",
    "limit_overrides",
    "notification_channels",
    "payments",
    "projects",
    "role_overrides",
    "servers",
    "subscriptions",
    "support_consents",
    "support_visits",
    "team_invitations",
    "team_members",
    "usage_days",
]
THROUGH = {
    "agent_runs": ("project_id", "projects"),
    "agent_tasks": ("agent_run_id", "agent_runs"),
    "alerts": ("environment_id", "environments"),
    "approvals": ("deployment_id", "deployments"),
    "architecture_versions": ("architecture_id", "architectures"),
    "architectures": ("project_id", "projects"),
    "assistant_notes": ("question_id", "assistant_questions"),
    "branches": ("repository_id", "repositories"),
    "commits": ("repository_id", "repositories"),
    "deliveries": ("environment_id", "environments"),
    "deployment_steps": ("deployment_id", "deployments"),
    "deployments": ("project_id", "projects"),
    "environment_domains": ("environment_id", "environments"),
    "environment_variables": ("environment_id", "environments"),
    "environments": ("project_id", "projects"),
    "infrastructure_resources": ("deployment_id", "deployments"),
    "invoice_lines": ("invoice_id", "invoices"),
    "notifications": ("channel_id", "notification_channels"),
    "pipeline_trusts": ("environment_id", "environments"),
    "refunds": ("payment_id", "payments"),
    "repositories": ("project_id", "projects"),
    "repository_analyses": ("repository_id", "repositories"),
    "server_questions": ("environment_id", "environments"),
    "server_work": ("server_id", "servers"),
    "services": ("analysis_id", "repository_analyses"),
    "site_checks": ("environment_id", "environments"),
}
CLOSED = [
    "audit_seals",
    "payment_events",
    "signing_handovers",
    "staff_audit_logs",
    "staff_changes",
    "staff_sessions",
    "staff_users",
]

# once for each query and not for each row, because it is written as a query of its own
MINE = "= ANY ((SELECT cloudpilot_teams())::uuid[])"
ME = "(SELECT nullif(current_setting('cloudpilot.person', true), '')::uuid)"
RULES = {
    **{table: f"{table}.team_id {MINE}" for table in BY_TEAM},
    **{
        table: f"EXISTS (SELECT 1 FROM {parent} WHERE {parent}.id = {table}.{column})"  # noqa: S608
        for table, (column, parent) in THROUGH.items()
    },
    "teams": f"teams.id {MINE}",
    "assistant_questions": f"assistant_questions.team_id {MINE} AND user_id = {ME}",
    "user_sessions": f"user_sessions.user_id = {ME}",
}


def upgrade() -> None:
    # a role belongs to the whole server: another database on it may have made it before
    op.execute(
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} NOLOGIN;
            END IF;
            EXECUTE format('GRANT {ROLE} TO %I', current_user);
        END $$
        """
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    everything = "SELECT, INSERT, UPDATE, DELETE"
    op.execute(f"GRANT {everything} ON ALL TABLES IN SCHEMA public TO {ROLE}")
    op.execute(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {ROLE}")
    # tables of later migrations; a test asks for their rule (tests/test_tenancy.py)
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT {everything} ON TABLES TO {ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO {ROLE}")
    for table in (*CLOSED, "alembic_version"):
        op.execute(f"REVOKE ALL ON {table} FROM {ROLE}")

    # Reads team_members as the owner of the tables: with the rights of the person it would ask
    # its own rule for ever.
    op.execute(
        """
        CREATE FUNCTION cloudpilot_teams() RETURNS uuid[]
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
            SELECT coalesce(array_agg(team_id), '{}') FROM team_members
            WHERE user_id = nullif(current_setting('cloudpilot.person', true), '')::uuid
              AND team_id = coalesce(
                  nullif(current_setting('cloudpilot.team', true), '')::uuid, team_id)
        $$
        """
    )
    for table, rule in RULES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # the console's role has its rights by column (app/ops/grants.py); this keeps them
        op.execute(f"CREATE POLICY everybody ON {table} USING (true) WITH CHECK (true)")
        op.execute(
            f"CREATE POLICY own_teams ON {table} AS RESTRICTIVE TO {ROLE} "
            f"USING ({rule}) WITH CHECK ({rule})"
        )


def downgrade() -> None:
    for table in RULES:
        op.execute(f"DROP POLICY own_teams ON {table}")
        op.execute(f"DROP POLICY everybody ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION cloudpilot_teams()")
    op.execute(f"DROP OWNED BY {ROLE}")  # its rights in this database; the role itself stays
