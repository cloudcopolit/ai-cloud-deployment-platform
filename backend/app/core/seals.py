"""The ends of all activity logs, written down once a day where nobody can change them (ADR-074).

A chain of hashes shows an entry that was changed or taken out of the middle. It cannot show that
somebody with the database cut off its end. A seal names the last entry of every log on a day, so
after that a missing end is found too:

    aws s3 sync s3://<bucket>/seals ./seals
    python -m app.core.seals check ./seals
"""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import AuditLog, AuditSeal, StaffAuditLog

VERSION = 1
STAFF = "staff"


def key_of(day: date) -> str:
    return f"seals/{day:%Y}/{day.isoformat()}.json"


def fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def make(db: Session, day: date) -> tuple[bytes, int]:
    """The file for a day and how many logs it names. It holds the fingerprint of the one before,
    so a file that is taken away is missed as well."""
    ends = db.execute(
        select(AuditLog.team_id, AuditLog.id, AuditLog.entry_hash)
        .ext(distinct_on(AuditLog.team_id))
        .order_by(AuditLog.team_id, AuditLog.created_at.desc(), AuditLog.id.desc())
    ).all()
    logs = [[str(team_id), str(id_), entry_hash] for team_id, id_, entry_hash in ends]
    staff = db.execute(
        select(StaffAuditLog.id, StaffAuditLog.entry_hash)
        .order_by(StaffAuditLog.created_at.desc(), StaffAuditLog.id.desc())
        .limit(1)
    ).one_or_none()
    if staff is not None:
        logs.append([STAFF, str(staff[0]), staff[1]])
    before = db.scalar(
        select(AuditSeal.sha256).where(AuditSeal.day < day).order_by(AuditSeal.day.desc()).limit(1)
    )
    content = {"version": VERSION, "day": day.isoformat(), "before": before, "logs": logs}
    return json.dumps(content, separators=(",", ":")).encode(), len(logs)


# ───────────────────────── checking ─────────────────────────
def _hash_now(db: Session, log: str, entry_id: str) -> str | None:
    table: Any = StaffAuditLog if log == STAFF else AuditLog
    query = select(table.entry_hash).where(table.id == uuid.UUID(entry_id))
    if log != STAFF:
        query = query.where(table.team_id == uuid.UUID(log))
    found: str | None = db.scalar(query)
    return found


def check(db: Session, folder: Path) -> list[str]:
    """What does not fit, in words; nothing means that every log still holds what was sealed. The
    chain of each log is checked on its own (``GET /teams/{id}/audit/verification``)."""
    wrong: list[str] = []
    before: str | None = None
    files = sorted(folder.rglob("*.json"), key=lambda path: path.stem)
    if not files:
        return [f"There are no seals in {folder}."]
    for at, path in enumerate(files):
        content = path.read_bytes()
        seal = json.loads(content)
        if at and seal["before"] != before:
            wrong.append(f"{path.name}: a seal before it is missing or was changed.")
        before = fingerprint(content)
        for log, entry_id, entry_hash in seal["logs"]:
            if _hash_now(db, log, entry_id) != entry_hash:
                whose = "the staff" if log == STAFF else f"team {log}"
                wrong.append(f"{path.name}: the log of {whose} lost or changed {entry_id}.")
    return wrong


def main(arguments: list[str]) -> int:
    if len(arguments) != 2 or arguments[0] != "check":
        print("usage: python -m app.core.seals check <folder with the seals>")
        return 2
    with SessionLocal() as db:
        wrong = check(db, Path(arguments[1]))
    print("\n".join(wrong) or "Every log holds what was sealed.")
    return 1 if wrong else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
