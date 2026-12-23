"""What was sealed is found missing, also when only the end of a log was cut off."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import audit, seals
from app.core.config import settings
from app.deploy import aws, sealing
from app.models import AuditSeal, StaffUser, Team
from app.ops.record import record
from tests.factories import make_team, make_user


@pytest.fixture
def teams(db_session: Session) -> list[Team]:
    made = [make_team(db_session, {make_user(db_session): "OWNER"}) for _ in range(2)]
    for number in range(3):
        for team in made:
            audit.record(db_session, team_id=team.id, action=f"DID_{number}", target_type="team")
    staff = StaffUser(github_login="mona", role="SUPERADMIN")
    db_session.add(staff)
    db_session.flush()
    record(db_session, staff, "LOOKED", "team", made[0].id)
    db_session.commit()
    return made


def write(folder: Path, db: Session, day: date) -> None:
    content, logs = seals.make(db, day)
    assert logs == 3
    path = folder / seals.key_of(day)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    db.add(AuditSeal(day=day, key=str(path), sha256=seals.fingerprint(content), logs=logs))
    db.commit()


def test_a_log_whose_end_was_cut_off(
    db_session: Session, teams: list[Team], tmp_path: Path
) -> None:
    write(tmp_path, db_session, date(2027, 1, 1))
    audit.record(db_session, team_id=teams[0].id, action="LATER", target_type="team")
    write(tmp_path, db_session, date(2027, 1, 2))
    assert seals.check(db_session, tmp_path) == []

    # somebody with every right in the database removes the last entry, and the chain looks whole
    db_session.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER USER"))
    db_session.execute(text("DELETE FROM audit_logs WHERE action = 'LATER'"))
    db_session.commit()
    assert audit.check_chain(db_session, teams[0].id)[1] is None
    [wrong] = seals.check(db_session, tmp_path)
    assert wrong.startswith(f"2027-01-02.json: the log of team {teams[0].id} lost or changed")


def test_a_seal_that_is_missing(db_session: Session, teams: list[Team], tmp_path: Path) -> None:
    for day in (1, 2, 3):
        write(tmp_path, db_session, date(2027, 1, day))
    (tmp_path / seals.key_of(date(2027, 1, 2))).unlink()
    assert seals.check(db_session, tmp_path) == [
        "2027-01-03.json: a seal before it is missing or was changed."
    ]
    assert "no seals" in seals.check(db_session, tmp_path / "empty")[0]


def test_the_runner_seals_once_a_day(
    db_session: Session, teams: list[Team], monkeypatch: pytest.MonkeyPatch
) -> None:
    written: list[dict[str, Any]] = []

    class S3:
        fails = False

        def put_object(self, **about: Any) -> None:
            if self.fails:
                raise aws.ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
            written.append(about)

    s3 = S3()
    monkeypatch.setattr(aws, "client", lambda session, service: s3)
    assert sealing.step(db_session) is False  # there is no bucket for it
    monkeypatch.setattr(settings, "seals_bucket", "seals")
    s3.fails = True
    assert sealing.step(db_session) is False
    s3.fails = False
    assert sealing.step(db_session) is False  # not again at once
    monkeypatch.setattr(sealing, "_failed_at", datetime.min.replace(tzinfo=UTC))
    assert sealing.step(db_session) is True
    assert sealing.step(db_session) is False
    [one] = written
    today = datetime.now(UTC).date()
    assert (one["Bucket"], one["Key"]) == ("seals", f"seals/{today:%Y}/{today}.json")
    assert db_session.get_one(AuditSeal, today).sha256 == seals.fingerprint(one["Body"])


def test_checking_on_the_command_line(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert seals.main([]) == 2
    assert seals.main(["check", str(tmp_path)]) == 1
    assert "There are no seals" in capsys.readouterr().out
