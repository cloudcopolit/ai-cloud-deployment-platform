"""Signs of life for the status page: each process that does work in the background says every
minute that it is there. The alarms do not use this; they look at metrics (app.core.metrics)."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import ProcessBeat

logger = logging.getLogger("cloudpilot")
EVERY_S = 60.0


def beat(db: Session, service: str) -> None:
    query = insert(ProcessBeat).values(service=service, seen_at=datetime.now(UTC))
    db.execute(
        query.on_conflict_do_update(
            index_elements=[ProcessBeat.service], set_={"seen_at": func.now()}
        )
    )
    db.commit()


def start(service: str, stop: threading.Event) -> None:  # pragma: no cover - a thread
    def tell() -> None:
        while True:
            try:
                with SessionLocal() as db:
                    beat(db, service)
            except SQLAlchemyError:  # the page shows it as silent, which is true
                logger.warning("beat_not_written")
            if stop.wait(EVERY_S):
                return

    threading.Thread(target=tell, daemon=True).start()
