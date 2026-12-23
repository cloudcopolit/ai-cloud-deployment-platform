"""What an agent asks of CloudPilot. The API holds no signing key: it passes signed orders on and
serves the source an order names (ADR-055)."""

from __future__ import annotations

import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import reported
from app.core import audit
from app.core.config import settings
from app.core.errors import NotFound, ServiceUnavailable, UpstreamError
from app.core.one_time_secrets import SERVER_JOIN, digest_of
from app.deploy.source import UnsafeArchive
from app.integrations.github_app import GitHubClient
from app.jobs import archive
from app.models import Repository, Server, SigningHandover
from app.modules.agent.schemas import (
    Answer,
    Greeting,
    Handover,
    Joined,
    JoinRequest,
    Next,
    Order,
    Question,
)
from app.servers import progress, questions, signing

SOON_S, LATER_S = 3, 20


def join(db: Session, data: JoinRequest, request: Request) -> Joined:
    """Trade the one-time key of the install command for a lasting identity. Only the public
    halves of the server's keys arrive here."""
    if not settings.agent_signing_public_key:
        raise ServiceUnavailable("This installation of CloudPilot does not manage servers yet.")
    server = db.scalar(
        select(Server)
        .where(
            Server.join_token_hash == digest_of(data.token, SERVER_JOIN),
            Server.join_expires_at > datetime.now(UTC),
            Server.status != "REVOKED",
        )
        .with_for_update()
    )
    if server is None:
        raise NotFound("This install command is used or too old. Make a new one in CloudPilot.")
    origin = audit.request_info(request)
    again = server.status == "ACTIVE"
    server.status = "ACTIVE"
    server.join_token_hash = server.join_expires_at = None
    server.public_key, server.sealing_key = data.public_key, data.sealing_key
    server.agent_version = data.version
    server.trusts_key = signing.name_of(settings.agent_signing_public_key)
    server.facts = data.facts.model_dump()
    server.seen_address, server.last_seen_at = origin.ip, datetime.now(UTC)
    audit.record(
        db,
        team_id=server.team_id,
        action="SERVER_CONNECTED",
        target_type="server",
        target_id=server.id,
        request=origin,
        details={"server": server.name, "system": data.facts.os_name, "new_keys": again},
    )
    db.commit()
    return Joined(
        server_id=server.id, name=server.name, signing_key=settings.agent_signing_public_key
    )


def next_work(db: Session, server: Server, greeting: Greeting) -> Next:
    server.agent_version, server.trusts_key = greeting.version, greeting.trusts
    if greeting.facts is not None:
        server.facts = greeting.facts.model_dump()
    if greeting.state is not None:
        reported.take(db, server, greeting.state)
    db.commit()
    answer = Next(
        handover=next_key(db, server), questions=questions_for(db, server), seconds=SOON_S
    )
    work = progress.take(db, server)
    if work is not None:
        answer.order = Order(body=work.body, signatures=work.signatures)
    elif not (
        answer.handover or progress.is_working(db, server) or questions.is_watched(db, server)
    ):
        answer.seconds = LATER_S
    return answer


def next_key(db: Session, server: Server) -> Handover | None:
    """What follows the key this server trusts; nothing follows the newest one."""
    found = db.scalar(select(SigningHandover).where(SigningHandover.from_key == server.trusts_key))
    return Handover.model_validate(found) if found else None


def questions_for(db: Session, server: Server) -> list[Question]:
    rows = questions.take(db, server)
    return [Question.model_validate(row, from_attributes=True) for row in rows]


def take_answer(db: Session, server: Server, question_id: uuid.UUID, data: Answer) -> None:
    found = data.logs or data.metrics
    kept = found.model_dump(mode="json") if found else None
    questions.answer(db, server, question_id, kept, data.error)


def source_of(
    db: Session, server: Server, work_id: uuid.UUID, github: GitHubClient
) -> tuple[Path, tempfile.TemporaryDirectory[str]]:
    """The archive the approved plan names, made again: CloudPilot keeps no source code. The
    agent compares its fingerprint with the plan. The caller removes the folder."""
    _, deployment = progress.running_work(db, server, work_id)
    repository = db.get_one(Repository, deployment.repository_id)
    recipes = deployment.config["recipes"]
    folder = tempfile.TemporaryDirectory(prefix="source-")
    try:
        made = archive.build(
            db, github, repository, deployment.config["commit_sha"], recipes, Path(folder.name)
        )
    except UnsafeArchive as exc:
        folder.cleanup()
        raise UpstreamError(str(exc)) from exc
    except Exception:
        folder.cleanup()
        raise
    return made.path, folder
