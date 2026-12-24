"""Connecting an AWS account: names, the onboarding stack, and the proof that the role answers
only to its External ID (ADR-027/028/040)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.deploy import network
from app.deploy.onboarding import VERSION
from app.models import AWSAccount, TeamMember
from app.modules.aws_accounts import service
from tests.factories import headers_for, make_account, make_team, make_user
from tests.fake_aws import ACCOUNT, FakeAWS

PRINCIPAL = "arn:aws:sts::333888905249:assumed-role/cloudpilot/x"


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> FakeAWS:
    fake = FakeAWS()
    fake.install(monkeypatch)
    monkeypatch.setattr(service, "_principal_cache", None)
    return fake


def connected(client: TestClient, db: Session) -> tuple[dict[str, str], Any]:
    owner = make_user(db)
    team = make_team(db, {owner: "OWNER"})
    h = headers_for(owner)
    body = {"aws_account_id": ACCOUNT, "default_region": "eu-west-1"}
    account = client.post(f"/teams/{team.id}/aws-accounts", json=body, headers=h)
    assert account.status_code == 201, account.text
    return h, account.json()


def test_every_account_gets_its_own_names_and_external_id(
    client: TestClient, db_session: Session, aws: FakeAWS
) -> None:
    h, first = connected(client, db_session)
    body = {"aws_account_id": ACCOUNT}
    second = client.post(f"/teams/{first['team_id']}/aws-accounts", json=body, headers=h).json()
    assert first["status"] == "PENDING_VERIFICATION"
    assert len(first["external_id"]) >= 32
    assert first["external_id"] != second["external_id"]
    assert first["role_arn"] != second["role_arn"]
    assert first["state_bucket"].startswith(f"cloudpilot-state-{ACCOUNT}-")
    listed = client.get(f"/teams/{first['team_id']}/aws-accounts", headers=h).json()
    assert {a["id"] for a in listed} == {first["id"], second["id"]}


def test_the_onboarding_page_has_all_the_ways_in(
    client: TestClient, db_session: Session, aws: FakeAWS, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, account = connected(client, db_session)
    path = f"/aws-accounts/{account['id']}/onboarding"
    page = client.get(path, headers=h).json()
    assert page["platform_principal_arn"] == PRINCIPAL
    assert page["quick_create_url"] is None  # CloudFormation opens only a published template
    template = json.loads(page["template"])
    assert set(template["Parameters"]) == {"ExternalId", "PlatformPrincipal", "Suffix"}
    assert account["external_id"] not in page["template"]  # the same template for everyone
    for value in (account["external_id"], PRINCIPAL, page["stack_name"]):
        assert value in page["cli_command"]

    monkeypatch.setattr(
        settings, "onboarding_template_url", "https://cp.s3.amazonaws.com/onboarding.json"
    )
    link = client.get(path, headers=h).json()["quick_create_url"]
    assert link.startswith("https://eu-west-1.console.aws.amazon.com/cloudformation/home")
    assert f"param_ExternalId={account['external_id']}" in link
    assert len(aws.called("sts:GetCallerIdentity")) == 1  # asked once, then remembered


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"enforce_external_id": False}, "WITHOUT the External ID"),
        ({"bucket_ok": False}, "not reachable"),
        ({"onboarding_version": "1"}, "older version"),
        ({"fail": {"sts:AssumeRole": "AccessDenied"}}, "AssumeRole with the External ID failed"),
        ({"fail": {"codebuild:BatchGetProjects": "AccessDenied"}}, "older version"),
    ],
)
def test_verification_says_what_is_wrong(
    client: TestClient,
    db_session: Session,
    aws: FakeAWS,
    change: dict[str, Any],
    message: str,
) -> None:
    h, account = connected(client, db_session)
    for name, value in change.items():
        setattr(aws, name, value)
    result = client.post(f"/aws-accounts/{account['id']}/verify", headers=h).json()
    assert result["status"] == "VERIFICATION_FAILED"
    assert message in result["verification_message"]
    assert result["last_verified_at"] is None


def test_a_verified_account_is_active(
    client: TestClient, db_session: Session, aws: FakeAWS
) -> None:
    h, account = connected(client, db_session)
    result = client.post(f"/aws-accounts/{account['id']}/verify", headers=h).json()
    assert result["status"] == "ACTIVE"
    assert result["external_id_enforced"] is True
    assert result["onboarding_version"] == VERSION
    assert result["last_verified_at"] is not None


def test_a_role_of_another_account_is_refused(
    client: TestClient, db_session: Session, aws: FakeAWS
) -> None:
    h, account = connected(client, db_session)
    row = db_session.get(AWSAccount, uuid.UUID(account["id"]))
    assert row is not None
    row.aws_account_id = "999999999999"
    db_session.commit()
    result = client.post(f"/aws-accounts/{account['id']}/verify", headers=h).json()
    assert "belongs to account 333888905249" in result["verification_message"]


def test_only_admins_connect_and_others_see_nothing(
    client: TestClient, db_session: Session, aws: FakeAWS
) -> None:
    owner, member, stranger = (make_user(db_session) for _ in range(3))
    team = make_team(db_session, {owner: "OWNER"})
    db_session.add(TeamMember(team_id=team.id, user_id=member.id, role="DEVELOPER"))
    account = make_account(db_session, team)
    base, one = f"/teams/{team.id}/aws-accounts", f"/aws-accounts/{account.id}"
    for user, expected in ((member, 403), (stranger, 404)):
        h = headers_for(user)
        body = {"aws_account_id": ACCOUNT}
        assert client.post(base, json=body, headers=h).status_code == expected
        assert client.get(f"{one}/onboarding", headers=h).status_code == expected
        assert client.post(f"{one}/verify", headers=h).status_code == expected
    unknown = "/aws-accounts/00000000-0000-4000-8000-000000000000/verify"
    assert client.post(unknown, headers=headers_for(owner)).status_code == 404


def test_without_an_identity_nothing_is_attempted(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "cloudpilot_aws_access_key_id", None)
    h, account = connected(client, db_session)
    answer = client.post(f"/aws-accounts/{account['id']}/verify", headers=h)
    assert (answer.status_code, "No AWS call was made" in answer.text) == (503, True)


def test_cloudpilots_address_is_detected_once_or_configured(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    class Answer:
        text = "203.0.113.7\n"

    def get(url: str, timeout: float) -> Answer:
        asked.append(url)
        return Answer()

    monkeypatch.setattr(network, "_cache", None)
    monkeypatch.setattr(network.httpx, "get", get)
    h = headers_for(make_user(db_session))
    assert client.get("/network/egress-ip", headers=h).json()["cidr"] == "203.0.113.7/32"
    assert network.platform_cidrs() == ["203.0.113.7/32"]
    assert asked == ["https://checkip.amazonaws.com"]
    monkeypatch.setattr(settings, "platform_egress_cidrs", "192.0.2.1/32, 192.0.2.2/32")
    assert network.platform_cidrs() == ["192.0.2.1/32", "192.0.2.2/32"]


def test_an_unknown_address_is_an_upstream_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.errors import UpstreamError

    def get(url: str, timeout: float) -> None:
        raise network.httpx.ConnectError("no route")

    monkeypatch.setattr(network, "_cache", None)
    monkeypatch.setattr(network.httpx, "get", get)
    with pytest.raises(UpstreamError):
        network.detected_ip()
