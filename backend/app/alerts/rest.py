"""What happens when a deployment comes to rest."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.alerts import state, tell
from app.models import Deployment


def came_to_rest(db: Session, deployment: Deployment) -> None:
    """Tell whoever wants to know. Part of the same transaction; the caller commits."""
    if deployment.status == "DESTROYED":
        state.close_all(db, deployment.environment_id)
    tell.deployment(db, deployment)
