"""Writes the daily seal of all activity logs (app.core.seals). The runner does it because it has
an identity in our AWS account. It may only add files there; the bucket keeps them unchanged for as
long as it was told to (seals.tf in cloudpilot-infrastructure)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import metrics, seals
from app.core.config import settings
from app.deploy import aws
from app.models import AuditSeal

logger = logging.getLogger("cloudpilot.deploy")
AGAIN_AFTER = timedelta(minutes=15)
_failed_at = datetime.min.replace(tzinfo=UTC)


def step(db: Session) -> bool:
    """Today's seal, if there is none yet. Several runners may ask; one of them writes it."""
    global _failed_at
    now = datetime.now(UTC)
    if not settings.seals_bucket or now - _failed_at < AGAIN_AFTER:
        return False
    if db.get(AuditSeal, now.date()) is not None:
        db.rollback()
        return False
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext('audit-seal'))")):
        db.rollback()
        return False
    content, logs = seals.make(db, now.date())
    key = seals.key_of(now.date())
    try:
        aws.client(aws.own_session(), "s3").put_object(
            Bucket=settings.seals_bucket, Key=key, Body=content, ContentType="application/json"
        )
    except (ClientError, BotoCoreError) as exc:
        db.rollback()
        _failed_at = now
        logger.error("audit_not_sealed", extra={"context": {"error": type(exc).__name__}})
        return False
    db.add(AuditSeal(day=now.date(), key=key, sha256=seals.fingerprint(content), logs=logs))
    db.commit()
    metrics.emit({"Sealed": (1, "Count")}, Service="runner")
    return True
