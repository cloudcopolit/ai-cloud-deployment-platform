"""The status page says what is true, and staff add what only people know."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core import beats
from app.models import Announcement, ProcessBeat
from app.modules.status import service
from tests.ops_world import Hire


@pytest.fixture(autouse=True)
def fresh() -> Iterator[None]:
    service.forget()
    yield
    service.forget()


def status(client: TestClient) -> Any:
    service.forget()
    answer = client.get("/status")
    assert answer.status_code == 200
    return answer.json()


def states(read: Any) -> dict[str, str]:
    return {part["key"]: part["state"] for part in read["parts"]}


def test_what_is_there_and_what_is_silent(client: TestClient, db_session: Session) -> None:
    assert states(status(client))["analysis"] == "silent"
    beats.beat(db_session, "worker")
    beats.beat(db_session, "worker")
    beats.beat(db_session, "runner")
    assert set(states(status(client)).values()) == {"ok"}
    long_ago = datetime.now(UTC) - timedelta(minutes=5)
    db_session.execute(
        update(ProcessBeat).where(ProcessBeat.service == "runner").values(seen_at=long_ago)
    )
    db_session.commit()
    read = status(client)
    assert states(read)["deployments"] == "silent"
    [part] = [one for one in read["parts"] if one["key"] == "deployments"]
    assert "What waits is done when it is back" in part["note"]
    # the same answer for some seconds, however many ask
    db_session.execute(update(ProcessBeat).values(seen_at=datetime.now(UTC)))
    db_session.commit()
    assert states(client.get("/status").json())["deployments"] == "silent"


def test_a_switch_says_paused_and_why(client: TestClient, db_session: Session, hire: Hire) -> None:
    beats.beat(db_session, "worker")
    engineer = hire("ENGINEER")
    note = {"note": "GitHub has an incident.", "reason": "Ticket 1"}
    engineer.ask("PUT", "/switches/delivery", 204, on=False, **note)
    [part] = [one for one in status(client)["parts"] if one["key"] == "delivery"]
    assert (part["state"], part["note"]) == ("paused", "GitHub has an incident.")


def test_an_incident_from_its_beginning_to_its_end(client: TestClient, hire: Hire) -> None:
    engineer = hire("ENGINEER")
    said = {"title": "Deployments are slow", "text": "We look at it.", "parts": ["deployments"]}
    engineer.ask("POST", "/announcements", 204, kind="INCIDENT", **said)
    engineer.ask("POST", "/announcements", 400, kind="INCIDENT", **{**said, "parts": ["moon"]})
    [now] = status(client)["now"]
    assert (now["title"], now["ends_at"]) == ("Deployments are slow", None)
    path = f"/announcements/{now['id']}/say"
    engineer.ask("POST", path, 204, text="A disk was full. It has room again.", over=True)
    engineer.ask("POST", path, 409, text="One more thing.")
    read = status(client)
    assert read["now"] == []
    [past] = read["past"]
    assert [one["text"] for one in past["said"]] == [
        "We look at it.",
        "A disk was full. It has room again.",
    ]
    assert engineer.get("/announcements")["rows"][0]["id"] == now["id"]
    hire("SUPPORT").ask("POST", "/announcements", 403, kind="INCIDENT", **said)
    engineer.ask("POST", f"/announcements/{hire().person.id}/say", 404, text="Nothing here.")


def test_maintenance_is_planned(client: TestClient, db_session: Session, hire: Hire) -> None:
    engineer = hire("ENGINEER")
    begins = datetime.now(UTC) + timedelta(days=2)
    said = {"title": "A larger database", "text": "Pages are read-only for ten minutes."}
    times = {"starts_at": begins.isoformat(), "ends_at": (begins + timedelta(hours=1)).isoformat()}
    engineer.ask("POST", "/announcements", 400, kind="MAINTENANCE", **said)
    engineer.ask("POST", "/announcements", 400, kind="INCIDENT", **said, **times)
    engineer.ask("POST", "/announcements", 204, kind="MAINTENANCE", **said, **times)
    [planned] = status(client)["planned"]
    assert planned["kind"] == "MAINTENANCE"
    # it is not needed after all
    path = f"/announcements/{planned['id']}/say"
    engineer.ask("POST", path, 204, text="We do not need it.", over=True)
    read = status(client)
    assert (read["planned"], len(read["past"])) == ([], 1)
    db_session.execute(
        update(Announcement).values(
            starts_at=begins - timedelta(days=200), ends_at=begins - timedelta(days=199)
        )
    )
    db_session.commit()
    assert status(client)["past"] == []
