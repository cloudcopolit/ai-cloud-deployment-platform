"""The part of a worker that watches and tells. It has a thread of its own: an analysis that takes
minutes must not delay the news that an application is down."""

from __future__ import annotations

import logging
import threading
import time

from app.alerts import send, site
from app.db.session import SessionLocal

logger = logging.getLogger("cloudpilot.watcher")
PAUSE_S = 2.0
SERVERS_EVERY_S = 60.0


def once(servers: bool = True) -> int:
    """One round. A mistake in one part leaves the others alone."""
    done = 0
    try:
        with SessionLocal() as db:
            done += site.check(db)
    except Exception:
        logger.exception("site_check_crashed")
    if servers:
        try:
            with SessionLocal() as db:
                site.silent_servers(db)
        except Exception:
            logger.exception("server_check_crashed")
    try:
        with SessionLocal() as db:
            while send.send_next(db):
                done += 1
    except Exception:
        logger.exception("sending_crashed")
    return done


def start(stop: threading.Event) -> threading.Thread:
    def run() -> None:
        looked = float("-inf")
        while not stop.is_set():
            servers = time.monotonic() - looked >= SERVERS_EVERY_S
            if servers:
                looked = time.monotonic()
            once(servers)
            stop.wait(PAUSE_S)

    thread = threading.Thread(target=run, name="watcher", daemon=True)
    thread.start()
    return thread
