"""Worker process: `python -m app.jobs.worker`. Claims analysis jobs and the deployment steps that
need the internet, one at a time, sweeps stale ones, and stops cleanly on SIGTERM/SIGINT (the
current job finishes first)."""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
import uuid

from app.core import beats, metrics
from app.core.config import settings
from app.core.errors import CloudPilotError
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.deploy import jobs as deploy_jobs
from app.deploy.runner import keep_alive
from app.integrations.github_app import GitHubClient, get_github_client
from app.jobs import (
    assistant,
    billing,
    delivery,
    deployments,
    housekeeping,
    previews,
    watch,
    watcher,
)
from app.jobs.queue import claim_next, sweep
from app.jobs.runner import execute
from app.knowledge.store import embed_missing
from app.modules.support import service as support

logger = logging.getLogger("cloudpilot.worker")
SWEEP_EVERY_S = 15


def worker_id() -> str:
    return f"{socket.gethostname()[:30]}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


def _run_deployment_step(me: str, github: GitHubClient) -> bool:
    """At most one step of one deployment. People are waiting for these, so they come first."""
    with SessionLocal() as db:
        claimed = deploy_jobs.claim(db, me, deploy_jobs.WORKER_JOBS)
    if claimed is None:
        return False
    deployment_id, action = claimed
    logger.info("job_claimed", extra={"context": {"job_id": str(deployment_id), "step": action}})
    finish = keep_alive(deployment_id, me)
    try:
        with SessionLocal() as db:
            deployments.execute(db, deployment_id, action, github)
    finally:
        finish()
    return True


def _advance_deliveries(github: GitHubClient) -> bool:
    """A short look at one delivery. A mistake in one must not stop the others."""
    try:
        with SessionLocal() as db:
            return delivery.advance(db, github)
    except Exception:
        logger.exception("delivery_crashed")
        return True  # it comes back when its lease ends


def _look_at_pull_requests(github: GitHubClient) -> None:
    try:
        with SessionLocal() as db:
            previews.look(db, github)
    except Exception:  # the next look starts from what is there
        logger.exception("previews_crashed")


def _embed_knowledge() -> None:
    """Passages of a new version of the guide get their vectors, some at a time."""
    try:
        with SessionLocal() as db:
            if done := embed_missing(db):
                logger.info("knowledge_embedded", extra={"context": {"passages": done}})
    except CloudPilotError as exc:  # the next look tries again; search by words goes on
        logger.warning("knowledge_not_embedded", extra={"context": {"reason": exc.message}})


def _keep_books() -> None:
    try:
        with SessionLocal() as db:
            billing.keep_books(db)
    except Exception:  # in an hour, from what is there
        logger.exception("billing_crashed")


def _give_back() -> None:
    try:
        with SessionLocal() as db:
            billing.give_back(db)
    except Exception:
        logger.exception("refunds_crashed")


def run(stop: threading.Event, *, once: bool = False) -> int:
    """Main loop. With once=True, processes at most one job (used by tests). Returns jobs run."""
    me = worker_id()
    github = get_github_client()
    last_sweep = last_tidied = last_books = float("-inf")
    processed = 0
    logger.info("worker_started", extra={"context": {"worker_id": me}})
    while not stop.is_set():
        if time.monotonic() - last_sweep >= SWEEP_EVERY_S:
            with SessionLocal() as db:
                swept = sweep(db)
            if swept.requeued or swept.timed_out or swept.cancelled:
                logger.info("sweep", extra={"context": swept.__dict__})
            with SessionLocal() as db:
                delivery.look_at_branches(db, github)
            _look_at_pull_requests(github)
            _embed_knowledge()
            with SessionLocal() as db:
                watch.tell(db)
            with SessionLocal() as db:
                support.tell(db)
            _give_back()
            last_sweep = time.monotonic()
        if time.monotonic() - last_tidied >= housekeeping.EVERY_S:
            with SessionLocal() as db:
                logger.info("tidied", extra={"context": housekeeping.tidy(db)})
            last_tidied = time.monotonic()
        if time.monotonic() - last_books >= billing.EVERY_S:
            _keep_books()
            last_books = time.monotonic()
        if _run_deployment_step(me, github):
            processed += 1
            if once:
                break
            continue
        if _advance_deliveries(github):
            processed += 1
            if once:
                break
            continue
        with SessionLocal() as db:
            job_id = claim_next(db, me)
        if job_id is None:
            if once:
                break
            stop.wait(settings.worker_poll_interval_s)
            continue
        logger.info("job_claimed", extra={"context": {"job_id": str(job_id), "worker_id": me}})
        try:
            execute(job_id, me, session_factory=SessionLocal, github=github)
        except Exception:
            # Never crash the loop on one job; the sweeper will recover it if needed.
            logger.exception("job_crashed", extra={"context": {"job_id": str(job_id)}})
        processed += 1
        if once:
            break
    logger.info("worker_stopped", extra={"context": {"worker_id": me}})
    return processed


def main() -> None:  # pragma: no cover - process entry point
    configure_logging()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    metrics.say_alive("worker", stop)
    beats.start("worker", stop)
    watcher.start(stop)
    assistant.start(stop)
    run(stop)


if __name__ == "__main__":  # pragma: no cover
    main()
