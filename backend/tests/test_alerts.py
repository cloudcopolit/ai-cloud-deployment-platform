"""What goes wrong with a customer's application becomes one alert, and a message to whoever asked
to be told: from outside, from an alarm in their AWS account, or from their server."""

from __future__ import annotations

import base64
import json
import smtplib
import time
import uuid
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.alerts import aws, box, send, site, state, tell
from app.core.config import settings
from app.deploy.verify import HealthResult
from app.jobs import watcher
from app.models import (
    Alert,
    AuditLog,
    AWSAccount,
    Environment,
    Notification,
    NotificationChannel,
    Server,
    SiteCheck,
    TeamMember,
    User,
)
from app.modules.alerts import service
from app.servers.plan import app_name
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub
from tests.server_world import OnServer, join_server, use_keys

GOOD = HealthResult(True, "https://x", 1, 200, 40)
BAD = HealthResult(False, "https://x", 1, 502, 40)


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    use_keys(monkeypatch)
    key = base64.b64encode(b"k" * 32).decode()
    values = {
        "channel_key": key,
        "smtp_host": "mail.test",
        "mail_from": "CloudPilot <alerts@cloudpilot.test>",
        "slack_client_id": "slack-id",
        "slack_client_secret": "slack-secret",
        "api_url": "https://api.cloudpilot.test",
    }
    for name, value in values.items():
        monkeypatch.setattr(settings, name, value)
    world = build_world(client, db_session, fake_github, monkeypatch)
    world.owner.email = "owner@example.com"
    db_session.commit()
    return world


@pytest.fixture
def vps(world: World) -> OnServer:
    vps = join_server(world)
    vps.release()
    return vps


def patch(world: World, path: str, body: Any, status: int = 200) -> Any:
    answer = world.client.patch(path, json=body, headers=world.h)
    assert answer.status_code == status, answer.text
    return answer.json()


def turn_on(world: World, status: int = 200, environment: Any = None, **alerts: Any) -> Any:
    where = environment or world.environment.id
    return patch(world, f"/environments/{where}", {"settings": {"alerts": alerts}}, status)


def watched(world: World, environment: Any = None) -> Any:
    return world.get(f"/environments/{environment or world.environment.id}/alerts")


def look(world: World, *results: HealthResult) -> None:
    for result in results:
        world.db.execute(update(SiteCheck).values(next_at=datetime.now(UTC)))
        world.db.commit()
        assert site.check(world.db, partial(_same, result)) == 1


def _same(result: HealthResult, _: str) -> HealthResult:
    return result


def told(world: World) -> list[tuple[str, str]]:
    rows = world.db.scalars(select(Notification).order_by(Notification.created_at))
    return [(row.event, row.message["text"]) for row in rows]


def channel(world: World, status: int = 201, **values: Any) -> Any:
    return world.post(f"/teams/{world.team.id}/channels", {"kind": "EMAIL"} | values, status)


# ───────────────────────── from outside ─────────────────────────
def test_nothing_is_watched_until_somebody_asks(world: World) -> None:
    world.release()
    assert watched(world) == {
        "open": [],
        "past": [],
        "site": None,
        "waits_for_deployment": False,
    }
    assert world.db.scalar(select(SiteCheck)) is None


def test_a_site_that_is_down_is_told_once_and_again_when_it_is_back(world: World) -> None:
    channel(world, topics=["alerts"])
    world.release()
    assert turn_on(world, site=True)["pending_settings"] == []  # counts at once
    look(world, BAD, BAD)
    assert watched(world)["open"] == []  # twice can be a hiccup
    look(world, BAD, BAD)
    (alert,) = watched(world)["open"]
    assert (alert["kind"], alert["subject"]) == ("SITE_DOWN", "site")
    assert alert["message"].endswith("The last answer was: HTTP 502.")
    assert world.get(f"/environments/{world.environment.id}")["open_alerts"] == 1
    look(world, GOOD)
    assert len(watched(world)["open"]) == 1
    look(world, GOOD)
    now = watched(world)
    assert (now["open"], len(now["past"]), now["site"]["result"]) == ([], 1, "HTTP 200 in 40 ms")
    assert [event for event, _ in told(world)] == ["ALERT_OPENED", "ALERT_CLOSED"]


def test_something_that_comes_and_goes_is_not_told_every_time(world: World) -> None:
    channel(world, topics=["alerts"])
    world.release()
    turn_on(world, site=True)
    for _ in range(5):
        look(world, BAD, BAD, BAD, GOOD, GOOD)
    events = told(world)
    assert [e for e, _ in events].count("ALERT_OPENED") == state.MOST_TOLD
    assert "last message about it" in [t for e, t in events if e == "ALERT_OPENED"][-1]
    assert len(watched(world)["past"]) == 5  # the page shows all of them


def test_turning_it_off_and_taking_it_down_end_the_alert(world: World) -> None:
    world.release()
    turn_on(world, site=True)
    look(world, BAD, BAD, BAD)
    turn_on(world, site=False)
    assert watched(world)["open"] == []
    assert world.db.scalar(select(SiteCheck)) is None
    turn_on(world, site=True)
    look(world, BAD, BAD, BAD)
    body = {"confirm": world.environment.name}
    destroyed = world.post(f"/environments/{world.environment.id}/destroy", body)
    assert world.run("destroy") == "DESTROYED"
    assert destroyed["id"]
    assert watched(world)["open"] == []


# ───────────────────────── alarms on AWS ─────────────────────────
class Amazon:
    """A key and a certificate like the ones Amazon signs its messages with."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, account: str, environment: str) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.amazonaws.com")])
        now = datetime.now(UTC)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(self.key.public_key())
            .serial_number(1)
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .sign(self.key, hashes.SHA256())
        )
        monkeypatch.setattr(aws, "_certificate", lambda url: certificate)
        self.confirmed: list[str] = []
        monkeypatch.setattr(aws, "_confirm", lambda topic, token: self.confirmed.append(token))
        self.topic = f"arn:aws:sns:eu-west-1:{account}:cp-{environment[:8]}-alarms"

    def message(self, text: Any, **changed: Any) -> dict[str, Any]:
        body = {
            "Type": "Notification",
            "MessageId": str(uuid.uuid4()),
            "TopicArn": self.topic,
            "Message": text if isinstance(text, str) else json.dumps(text),
            "Timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "SignatureVersion": "2",
            "SigningCertURL": "https://sns.eu-west-1.amazonaws.com/"
            f"SimpleNotificationService-{'a' * 32}.pem",
        } | {k: v for k, v in changed.items() if k != "after"}
        raw = self.key.sign(aws._text(body, body["Type"]), PKCS1v15(), hashes.SHA256())
        return body | {"Signature": base64.b64encode(raw).decode()} | changed.get("after", {})


@pytest.fixture
def amazon(world: World, monkeypatch: pytest.MonkeyPatch) -> Amazon:
    return Amazon(monkeypatch, world.account.aws_account_id, str(world.environment.id))


def bring(world: World, message: dict[str, Any], status: int = 204) -> None:
    answer = world.client.post("/webhooks/aws-alarms", content=json.dumps(message))
    assert answer.status_code == status, answer.text


def alarm(world: World, name: str, now: str = "ALARM") -> dict[str, str]:
    return {
        "AlarmName": f"cp-{str(world.environment.id)[:8]}-{name}",
        "NewStateValue": now,
        "NewStateReason": "Threshold Crossed",
    }


def alarms_on(world: World) -> None:
    world.account.onboarding_version = 3
    world.db.commit()
    assert turn_on(world, resources=True, cpu_percent=70)["settings"]["alerts"]["resources"]


def test_an_alarm_of_the_account_opens_and_closes_an_alert(world: World, amazon: Amazon) -> None:
    alarms_on(world)
    released = world.release()
    assert released["status"] == "SUCCESS"
    asked = world.db.scalar(select(Environment))
    assert asked is not None
    bring(world, amazon.message(alarm(world, "cpu-web")))
    (found,) = watched(world)["open"]
    assert (found["kind"], found["subject"]) == ("CPU_HIGH", "web")
    bring(world, amazon.message(alarm(world, "cpu-web")))  # Amazon sends some twice
    assert len(watched(world)["open"]) == 1
    bring(world, amazon.message(alarm(world, "cpu-web", "OK")))
    assert watched(world)["open"] == []


def test_a_subscription_is_confirmed_for_an_environment_we_know(
    world: World, amazon: Amazon
) -> None:
    more = {"Token": "t" * 20, "SubscribeURL": "https://sns.eu-west-1.amazonaws.com/?x"}
    bring(world, amazon.message("hello", Type="SubscriptionConfirmation", **more))
    assert amazon.confirmed == ["t" * 20]
    amazon.topic = amazon.topic.replace(world.account.aws_account_id, "999999999999")
    bring(world, amazon.message("hello", Type="SubscriptionConfirmation", **more))
    assert len(amazon.confirmed) == 1


def test_only_amazon_brings_alarms(world: World, amazon: Amazon) -> None:
    alarms_on(world)
    world.release()
    good = alarm(world, "cpu-web")
    old = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    bring(world, amazon.message(good, after={"Message": json.dumps(good) + " "}), 401)
    bring(world, amazon.message(good, Timestamp=old), 401)
    elsewhere = "https://sns.eu-west-1.amazonaws.com.evil.test/x.pem"
    bring(world, amazon.message(good, SigningCertURL=elsewhere), 401)
    bring(world, amazon.message(good, SigningCertURL="https://s3.amazonaws.com/x.pem"), 401)
    bring(world, amazon.message(good, SignatureVersion="1"), 400)
    bring(world, amazon.message(good, TopicArn="arn:aws:sns:eu-west-1:1:other"), 400)
    assert world.client.post("/webhooks/aws-alarms", content=b"{").status_code == 400
    large = world.client.post("/webhooks/aws-alarms", content=b"x" * 300_000)
    assert large.status_code in {400, 413}
    # signed, and about something that is not ours
    for text in ("words", {"AlarmName": "their-own", "NewStateValue": "ALARM"}, ["a"]):
        bring(world, amazon.message(text))
    assert watched(world)["open"] == []


def test_alarms_need_a_role_that_may_make_them_and_an_address_aws_can_call(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.account.onboarding_version = 2
    world.db.commit()
    assert turn_on(world, resources=True)["pending_settings"] == []  # nothing runs yet
    refused = world.deploy(400)
    assert "older than the alarms" in json.dumps(refused)
    world.account.onboarding_version = 3
    world.db.commit()
    monkeypatch.setattr(settings, "api_url", "http://localhost:8000")
    assert "no public address" in json.dumps(world.deploy(400))


def test_alarms_wait_for_the_next_deployment_and_have_a_price(world: World) -> None:
    world.release()
    before = world.post(f"/environments/{world.environment.id}/estimate", {})
    wanted = {"settings": {"alerts": {"resources": True}}}
    after = world.post(f"/environments/{world.environment.id}/estimate", wanted)
    assert after["monthly_usd"] > before["monthly_usd"]
    assert any("CloudWatch" in line["basis"] for line in after["lines"])
    alarms_on(world)
    now = world.get(f"/environments/{world.environment.id}")
    assert "alerts.resources" in now["pending_settings"]
    assert watched(world)["waits_for_deployment"] is True


# ───────────────────────── on a server ─────────────────────────
def says(vps: OnServer, disk: float = 20, memory: float = 30, **web: Any) -> None:
    environment = vps.world.db.get_one(Environment, uuid.UUID(vps.environment_id))
    doing = {"cpu": 5, "memory": 10, "disk": 0, "down": 0} | web
    visitors = {"requests": doing.pop("requests", 0), "errors": doing.pop("errors", 0)}
    app = {"services": {"web": doing}, **visitors}
    state_now = {
        "server": {"cpu": 5, "memory": memory, "disk": disk, "down": 0},
        "apps": {app_name(environment): app},
    }
    body = {"version": "0.1.0", "state": state_now}
    vps.agent.call("POST", "/agent/v1/work", body)


def kinds(vps: OnServer) -> set[tuple[str, str]]:
    now = watched(vps.world, vps.environment_id)["open"]
    return {(alert["kind"], alert["subject"]) for alert in now}


def test_a_server_says_what_is_wrong_and_we_compare(vps: OnServer) -> None:
    says(vps, disk=99, cpu=99, down=5)
    assert kinds(vps) == set()  # nobody asked
    answer = turn_on(vps.world, environment=vps.environment_id, resources=True, errors_percent=10)
    assert answer["pending_settings"] == []  # on a server it counts at once
    says(vps, disk=90, memory=97, cpu=99, down=3, requests=100, errors=20)
    assert kinds(vps) == {
        ("STORAGE_LOW", "server"),
        ("MEMORY_HIGH", "server"),
        ("CPU_HIGH", "web"),
        ("NOT_RUNNING", "web"),
        ("ERRORS_HIGH", "site"),
    }
    says(vps, requests=3, errors=3)  # three visitors are no percentage
    assert kinds(vps) == set()


def test_a_server_that_goes_silent(vps: OnServer) -> None:
    turn_on(vps.world, environment=vps.environment_id, resources=True)
    db = vps.world.db
    db.execute(update(Server).values(last_seen_at=datetime.now(UTC) - timedelta(minutes=6)))
    db.commit()
    site.silent_servers(db)
    assert kinds(vps) == {("SERVER_SILENT", "server")}
    vps.agent.ask()
    site.silent_servers(db)
    assert kinds(vps) == set()


# ───────────────────────── channels ─────────────────────────
def test_everybody_may_ask_for_their_own_mail_and_admins_connect_the_rest(world: World) -> None:
    viewer = make_user(world.db, "Vera")
    world.db.add(TeamMember(team_id=world.team.id, user_id=viewer.id, role="VIEWER"))
    world.db.commit()
    own = headers_for(viewer)
    address = f"/teams/{world.team.id}/channels"
    mail = world.client.post(address, json={"kind": "EMAIL"}, headers=own)
    assert mail.status_code == 201, mail.text
    twice = world.client.post(address, json={"kind": "EMAIL"}, headers=own)
    assert "already" in twice.text
    hook: Any = {"kind": "WEBHOOK", "url": "https://hooks.example.com/x"}
    assert world.client.post(address, json=hook, headers=own).status_code == 403
    made = channel(world, **hook)
    assert len(made["signing_key"]) == 64
    listed = world.client.get(address, headers=own)
    assert "hooks.example.com/x" not in listed.text  # the name is the host, the rest is a key
    assert "signing_key" not in listed.text
    other = f"/channels/{made['id']}"
    assert world.client.delete(other, headers=own).status_code == 403
    # somebody who leaves is not told anything more
    answer = world.client.delete(f"/teams/{world.team.id}/members/{viewer.id}", headers=world.h)
    assert answer.status_code == 204, answer.text
    assert [c["kind"] for c in world.get(address)["channels"]] == ["WEBHOOK"]


def test_what_a_channel_may_be(world: World) -> None:
    channel(world, 400, kind="WEBHOOK")
    channel(world, 400, kind="WEBHOOK", url="http://hooks.example.com")
    channel(world, 400, url="https://hooks.example.com")
    channel(world, 422, kind="SLACK")
    channel(world, 422, topics=[])
    channel(world, 404, project_id=str(uuid.uuid4()))
    made = channel(world, topics=["releases", "alerts"], project_id=str(world.project.id))
    assert made["topics"] == ["alerts", "releases"]
    patch(world, f"/channels/{made['id']}", {"topics": ["failures"]})
    outsider = headers_for(make_user(world.db, "Out"))
    assert world.client.delete(f"/channels/{made['id']}", headers=outsider).status_code == 404
    assert world.client.delete(f"/channels/{made['id']}", headers=world.h).status_code == 204
    assert world.client.delete(f"/channels/{made['id']}", headers=world.h).status_code == 404
    actions = set(world.db.scalars(select(AuditLog.action)))
    assert {"CHANNEL_ADDED", "CHANNEL_CHANGED", "CHANNEL_REMOVED"} <= actions


def test_a_way_that_is_not_set_up_is_not_offered(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = f"/teams/{world.team.id}/channels"
    assert world.get(path)["available"] == ["EMAIL", "SLACK", "WEBHOOK"]
    monkeypatch.setattr(settings, "channel_key", None)
    monkeypatch.setattr(settings, "smtp_host", None)
    assert world.get(path)["available"] == []
    channel(world, 503)


class Post:
    """Takes what is sent to Slack and to webhooks."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.sent: list[httpx.Request] = []
        self.status = 200

        def answer(request: httpx.Request) -> httpx.Response:
            self.sent.append(request)
            return httpx.Response(self.status)

        monkeypatch.setattr(send, "PublicOnly", lambda: httpx.MockTransport(answer))


def test_a_webhook_is_signed_and_tried_again(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    post = Post(monkeypatch)
    made = channel(world, kind="WEBHOOK", url="https://hooks.example.com/x", topics=["approvals"])
    created = world.deploy()
    world.run("source")
    world.run("plan")
    post.status = 500
    assert send.send_next(world.db)
    row = world.db.scalar(select(Notification))
    assert row is not None
    assert (row.status, row.attempts, row.event) == ("QUEUED", 1, "APPROVAL_NEEDED")
    listed = world.get(f"/teams/{world.team.id}/channels")["channels"][0]
    assert listed["last_error"] == "It answered with HTTP 500."
    assert not send.send_next(world.db)  # not before the pause is over
    row.next_at, post.status = datetime.now(UTC), 204
    world.db.commit()
    assert send.send_next(world.db)
    request = post.sent[-1]
    body = json.loads(request.content)
    assert (body["event"], body["deployment_id"]) == ("APPROVAL_NEEDED", created["id"])
    assert "Nothing changes until somebody approves it." in body["text"]
    at = request.headers["X-CloudPilot-Signature"].split(",")[0].removeprefix("t=")
    expected = send.signature(made["signing_key"], request.content, int(at))
    assert request.headers["X-CloudPilot-Signature"] == expected["X-CloudPilot-Signature"]
    assert abs(int(at) - time.time()) < 60


def test_a_channel_that_is_gone_is_given_up(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    post = Post(monkeypatch)
    made = channel(world, kind="WEBHOOK", url="https://hooks.example.com/x")
    world.client.post(f"/channels/{made['id']}/test", headers=world.h)
    post.status = 410
    assert send.send_next(world.db)
    world.client.post(f"/channels/{made['id']}/test", headers=world.h)
    world.client.delete(f"/channels/{made['id']}", headers=world.h)
    assert send.send_next(world.db)
    assert set(world.db.scalars(select(Notification.status))) == {"GIVEN_UP"}
    assert len(post.sent) == 1
    row = world.db.scalar(select(NotificationChannel))
    assert row is not None
    assert row.sealed is None  # its address is forgotten


def test_mail_goes_to_the_member_and_holds_no_header_of_a_stranger(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[Any] = []

    class Mail:
        fails: Exception | None = None

        def __init__(self, host: str, port: int, timeout: int) -> None:
            assert (host, port) == ("mail.test", 587)

        def __enter__(self) -> Mail:
            return self

        def __exit__(self, *_: object) -> None: ...

        def starttls(self, context: object) -> None: ...

        def send_message(self, mail: Any) -> None:
            if self.fails:
                raise self.fails
            sent.append(mail)

    monkeypatch.setattr(send.smtplib, "SMTP", Mail)
    made = channel(world)
    row = tell.test_message(
        world.db, world.db.get_one(NotificationChannel, uuid.UUID(made["id"])), world.team.id
    )
    row.message = {**row.message, "title": "Shop\r\nBcc: everybody@example.com"}
    world.db.commit()
    assert send.send_next(world.db)
    assert sent[0]["To"] == "owner@example.com"
    assert sent[0]["Bcc"] is None
    assert sent[0]["Subject"] == "Shop Bcc: everybody@example.com"
    Mail.fails = smtplib.SMTPServerDisconnected("away")
    world.client.post(f"/channels/{made['id']}/test", headers=world.h)
    assert send.send_next(world.db)
    listed = world.get(f"/teams/{world.team.id}/channels")["channels"][0]
    assert listed["last_error"].startswith("The mail server did not take it")
    world.db.execute(update(User).where(User.id == world.owner.id).values(email=None))
    world.client.post(f"/channels/{made['id']}/test", headers=world.h)
    assert send.send_next(world.db)
    statuses = list(world.db.scalars(select(Notification.status)))
    assert sorted(statuses) == ["GIVEN_UP", "QUEUED", "SENT"]


def test_slack_is_connected_without_pasting_anything(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    hook = {"url": "https://hooks.slack.com/services/T/B/x", "channel": "#ops"}
    answer = {"ok": True, "incoming_webhook": hook, "team": {"name": "Nile Books"}}
    calls: list[Any] = []

    def slack(url: str, data: Any, timeout: int) -> httpx.Response:
        calls.append(data)
        return httpx.Response(200, json=answer)

    monkeypatch.setattr(service.httpx, "post", slack)
    start = world.post(f"/teams/{world.team.id}/slack", {"topics": ["alerts"]})["url"]
    asked = httpx.URL(start).params
    assert asked["scope"] == "incoming-webhook"  # may write to one channel and read nothing
    assert str(world.team.id) not in start  # what travels through Slack is sealed

    def back(state_: str, code: str = "c", headers: Any = None) -> str:
        path = httpx.URL("/slack/callback", params={"code": code, "state": state_})
        reply = world.client.get(str(path), headers=headers or world.h, follow_redirects=False)
        assert reply.status_code == 303
        return str(reply.headers["location"])

    failed = f"{settings.frontend_url}/dashboard?slack=failed"
    assert back(asked["state"], headers=headers_for(make_user(world.db, "Other"))) == failed
    assert back("nonsense") == failed
    assert back(asked["state"], code="") == failed
    assert calls == []
    assert back(asked["state"]).endswith(f"/team/{world.team.id}?tab=notifications")
    assert calls[0]["client_secret"] == "slack-secret"
    listed = world.get(f"/teams/{world.team.id}/channels")["channels"]
    assert [(c["kind"], c["name"], c["topics"]) for c in listed] == [
        ("SLACK", "#ops in Nile Books", ["alerts"])
    ]
    post = Post(monkeypatch)
    assert send.send_next(world.db)  # a first message, to see that it works
    assert str(post.sent[0].url) == hook["url"]
    hook["url"] = "https://evil.example/hook"
    assert back(httpx.URL(start).params["state"]) == failed
    later = datetime.now(UTC) + timedelta(minutes=11)

    class Later(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return later

    monkeypatch.setattr(service, "datetime", Later)
    assert back(asked["state"]) == failed


def test_a_name_calls_nobody_in_slack() -> None:
    message = {"title": "<!channel> & co", "text": "a < b", "url": "https://x"}
    body = send.slack_body(message)
    assert body["text"] == "&lt;!channel&gt; &amp; co"


def test_an_address_belongs_to_its_channel(world: World) -> None:
    one, two = uuid.uuid4(), uuid.uuid4()
    sealed = box.close(one, {"url": "https://x"})
    assert box.open_box(one, sealed) == {"url": "https://x"}
    with pytest.raises(Exception, match="cannot be read"):
        box.open_box(two, sealed)


def test_a_mistake_in_one_part_leaves_the_others(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []

    def broken(*_: object) -> int:
        ran.append("broken")
        raise RuntimeError("mistake")

    monkeypatch.setattr(watcher.site, "check", broken)
    monkeypatch.setattr(watcher.site, "silent_servers", broken)
    monkeypatch.setattr(watcher.send, "send_next", lambda _: ran.append("sent"))
    assert watcher.once() == 0
    assert ran == ["broken", "broken", "sent"]


def test_closing_an_account_forgets_its_channels(world: World) -> None:
    channel(world)
    channel(world, kind="WEBHOOK", url="https://hooks.example.com/x")
    answer = world.client.request(
        "DELETE", "/auth/me", json={"confirm": "close my account"}, headers=world.h
    )
    assert answer.status_code in {200, 204}, answer.text
    rows = world.db.scalars(select(NotificationChannel)).all()
    assert all(row.removed_at is not None and row.sealed is None for row in rows)


def test_alerts_keep_nothing_of_another_team(world: World) -> None:
    outsider = headers_for(make_user(world.db, "Out"))
    path = f"/environments/{world.environment.id}/alerts"
    assert world.client.get(path, headers=outsider).status_code == 404
    assert world.db.scalar(select(Alert)) is None
    assert world.db.scalar(select(AWSAccount)) is not None
