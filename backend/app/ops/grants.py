"""What the console's own database role may touch (ADR-057). `python -m app.ops.grants <role>`
prints the statements; the platform's administrator runs them after every migration.

The role never reads variables, tokens, keys, reports on code or the output of builds. It can ask
for a deployment to be stopped or planned again and cannot write an approval, so even somebody who
took over the console cannot deploy anything."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field

ALL = "*"


@dataclass(frozen=True)
class Grant:
    """Columns per kind of access; ``*`` is the whole table."""

    read: str = ""
    insert: str = ""
    update: str = ""
    columns: dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        wanted = {"SELECT": self.read, "INSERT": self.insert, "UPDATE": self.update}
        object.__setattr__(self, "columns", {k: v for k, v in wanted.items() if v})


JOB = (
    "id, status, created_at, started_at, completed_at, heartbeat_at, attempts, locked_by, "
    "cancel_requested, error_code, error_message"
)
STEP = "id, step_order, status, created_at, started_at, completed_at, error_code, error_message"

GRANTS: dict[str, Grant] = {
    # customers
    "teams": Grant(ALL, update="paused_at, paused_reason, unpaid_since, updated_at"),
    "team_members": Grant(ALL),
    "users": Grant("id, name, email, github_login"),
    "plans": Grant(ALL, update="monthly_price"),
    "subscriptions": Grant(ALL),
    # money: an invoice is never changed (a trigger keeps it), only paid, taken back or due later
    "price_versions": Grant(ALL, insert=ALL, update="status, published_at, retired_at"),
    "billing_accounts": Grant(ALL),
    "usage_days": Grant(ALL),
    "invoices": Grant(ALL, update="status, due_at, reminded_at, paid_at, voided_at, void_reason"),
    "invoice_lines": Grant(ALL),
    "credits": Grant(ALL, insert=ALL),
    "payments": Grant(ALL, insert=ALL, update="status, settled_at"),
    "payment_events": Grant(ALL),
    "refunds": Grant(ALL, insert=ALL),
    "projects": Grant(ALL),
    "repositories": Grant("id, project_id, owner, name, access_mode"),
    "commits": Grant("id, sha"),
    "environments": Grant(
        "id, project_id, name, aws_account_id, server_id, archived_at, preview_of_id"
    ),
    "architectures": Grant("id, project_id"),
    "aws_accounts": Grant(
        "id, team_id, aws_account_id, status, default_region, connected_at, last_verified_at"
    ),
    "servers": Grant(
        "id, team_id, name, status, last_seen_at, agent_version, trusts_key, facts, created_at"
    ),
    # work
    "repository_analyses": Grant(
        f"{JOB}, repository_id, commit_id, requested_by, branch_name, parent_analysis_id, "
        "user_answers",
        insert="id, repository_id, commit_id, status, requested_by, report_schema_version, "
        "error_code, error_message, analysis_data, branch_name, parent_analysis_id, user_answers, "
        "idempotency_key, attempts, locked_by, heartbeat_at, deadline_at, cancel_requested, "
        "warnings, started_at, completed_at",
        update="cancel_requested",
    ),
    "deployments": Grant(
        f"{JOB}, project_id, repository_id, commit_id, environment_id, aws_account_id, server_id, "
        "created_by, plan_summary, cost_estimate, sessions, replan_at",
        update="cancel_requested, replan_at",
    ),
    "deployment_steps": Grant(f"{STEP}, deployment_id, step_type"),
    "agent_runs": Grant("id, analysis_id, created_at"),
    "agent_tasks": Grant(f"{STEP}, agent_run_id, task_type"),
    "deliveries": Grant(ALL),
    "ai_calls": Grant(ALL),
    # a line in the customer's own log; reading it is not needed, only what the chain needs
    "audit_logs": Grant("id, team_id, created_at, entry_hash", insert=ALL),
    # the console's own
    "staff_users": Grant(
        ALL,
        insert=ALL,
        update="github_user_id, name, role, signed_in_at, removed_at",
    ),
    "staff_sessions": Grant(ALL, insert=ALL, update="used_at, ended_at"),
    "staff_audit_logs": Grant(ALL, insert=ALL),
    "staff_changes": Grant(ALL, insert=ALL, update="status, decided_by, decided_at"),
    "switches": Grant(ALL, insert=ALL, update=ALL),
    "support_consents": Grant(ALL),
    # never the key of a visit, and no way to give oneself a consent
    "support_visits": Grant(
        "id, consent_id, team_id, staff_id, staff_login, reason, created_at, opened_at, "
        "expires_at, ended_at",
        insert=ALL,
    ),
    "announcements": Grant(ALL, insert=ALL, update="title, parts, said, starts_at, ends_at"),
    "process_beats": Grant(ALL),
    "audit_seals": Grant(ALL),
    "limit_overrides": Grant(ALL, insert=ALL, update="ended_at"),
    "rate_limit_buckets": Grant(ALL, insert=ALL, update="count"),
    # it waits for the tables of its version before it starts (app.db.wait)
    "alembic_version": Grant(ALL),
}


def statements(role: str) -> list[str]:
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("The name of a role has small letters, digits and _.")
    found = [
        f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}",
        f"GRANT USAGE ON SCHEMA public TO {role}",
    ]
    for table, grant in GRANTS.items():
        # a revoke on the table leaves rights on single columns, and new ones may be fewer
        for access, columns in grant.columns.items():
            listed = "" if columns == ALL else f" ({columns})"
            found.append(f"GRANT {access}{listed} ON {table} TO {role}")
    return found


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print("usage: python -m app.ops.grants <role>")
        return 2
    print("BEGIN;")
    for statement in statements(arguments[0]):
        print(f"{statement};")
    print("COMMIT;")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
