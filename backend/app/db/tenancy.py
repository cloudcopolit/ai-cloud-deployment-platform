"""The second lock between teams (ADR-081). Services ask for the caller's team in every query; this
is for the day one of them forgets. As soon as a request belongs to a person, its connection takes
a role that PostgreSQL shows only rows of that person's teams, reading and writing.

Work that nobody in particular asked for (the worker, the runner, webhooks, agents of servers,
signing in) does not take that role. A request of a person leaves it for a few lines, by name, where
it has to: ``with beyond_own_teams(db, "why")``."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, suppress

from sqlalchemy import Connection, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransaction

from app.models import User

ROLE = "cloudpilot_person"
_WHO = "acts_for"  # in Session.info: the person, and the only team their key counts in

# How each table belongs to a team: by itself, or through the row it is about.
BY_TEAM = frozenset(
    {
        *("api_tokens", "audit_logs", "aws_accounts", "billing_accounts", "connected_apps"),
        *("credits", "invoices", "limit_overrides", "notification_channels", "payments"),
        *("projects", "role_overrides", "servers", "subscriptions", "support_consents"),
        *("support_visits", "team_invitations", "team_members", "usage_days"),
        *("ai_calls", "clients", "code_connections"),
    }
)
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
    "environment_servers": ("environment_id", "environments"),
    "environment_variables": ("environment_id", "environments"),
    "environments": ("project_id", "projects"),
    "infrastructure_resources": ("deployment_id", "deployments"),
    "invoice_lines": ("invoice_id", "invoices"),
    "network_guests": ("environment_id", "environments"),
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
# with a rule of their own: the team itself, and what belongs to one person in it
OTHERS = frozenset({"teams", "assistant_questions", "user_sessions"})
# the same for everybody, or needed to show a name; a person who left a team stays in its log
SHARED = frozenset(
    {
        *("announcements", "knowledge_passages", "plans", "price_versions", "process_beats"),
        *("rate_limit_buckets", "switches", "users"),
    }
)
# never read in the name of a person: the role has no right to them at all
CLOSED = frozenset(
    {
        *("audit_seals", "payment_events", "signing_handovers"),
        *("staff_audit_logs", "staff_changes", "staff_sessions", "staff_users"),
    }
)

_TELL = text(
    "SELECT set_config('role', :role, true), set_config('cloudpilot.person', :person, true), "
    "set_config('cloudpilot.team', :team, true)"
)


def _tell(connection: Connection, who: tuple[str, str] | None) -> None:
    """For the transaction that goes on now. It ends with the transaction."""
    person, team = who or ("", "")
    role = ROLE if who else "none"
    connection.execute(_TELL, {"role": role, "person": person, "team": team})


@event.listens_for(Session, "after_begin")
def _every_transaction(
    session: Session, _transaction: SessionTransaction, connection: Connection
) -> None:
    if who := session.info.get(_WHO):
        _tell(connection, who)


def act_for(db: Session, user: User) -> None:
    """From here on this session sees what this person sees. A key narrows it to its team."""
    who = (str(user.id), str(user.token.team_id) if user.token else "")
    db.info[_WHO] = who
    _tell(db.connection(), who)


def act_for_nobody(db: Session) -> None:
    db.info.pop(_WHO, None)
    _tell(db.connection(), None)


@contextmanager
def beyond_own_teams(db: Session, why: str) -> Iterator[None]:
    """For a question that is about all teams, or a team the person is only about to enter. What
    is found this way may be answered with yes or no, never shown. ``why`` is for the reader."""
    who = db.info.pop(_WHO, None)
    if who is None:
        yield
        return
    db.flush()
    _tell(db.connection(), None)
    try:
        yield
        db.flush()
    finally:
        db.info[_WHO] = who
        # a transaction that is broken already hears nothing; the next one is told
        with suppress(SQLAlchemyError):
            _tell(db.connection(), who)
