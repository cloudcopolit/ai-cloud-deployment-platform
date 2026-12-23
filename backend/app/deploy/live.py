"""What answers visitors now, as a query."""

from sqlalchemy import Subquery, select
from sqlalchemy.dialects.postgresql import distinct_on

from app.models import Deployment, Environment


def live_deployments() -> Subquery:
    """What answers visitors in each environment: the last one that succeeded, unless the
    environment was taken down since, or detached: then it is no longer ours to count."""
    here = select(Environment.id).where(Environment.archived_at.is_(None))
    last = (
        select(Deployment.id, Deployment.environment_id, Deployment.status)
        .add_columns(Deployment.project_id)
        .add_columns(Deployment.cost_estimate["monthly_total"].as_float().label("usd"))
        .where(Deployment.status.in_(["SUCCESS", "DESTROYED"]), Deployment.environment_id.in_(here))
        .ext(distinct_on(Deployment.environment_id))
        .order_by(Deployment.environment_id, Deployment.created_at.desc())
        .subquery()
    )
    return select(last).where(last.c.status == "SUCCESS").subquery()
