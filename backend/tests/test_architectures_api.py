import io
import uuid
import zipfile
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import (
    Branch,
    Commit,
    Project,
    Repository,
    RepositoryAnalysis,
    Team,
    TeamMember,
    User,
)
from tests.factories import (
    FASTAPI_FILES,
    connected_repository,
    headers_for,
    make_account,
    make_user,
    run_queued_job_inline,
)
from tests.fakes import FakeGitHub


def _setup_analyzed_repo(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> tuple[User, Team, Project, Repository, str, str]:
    user = User(
        github_user_id="arch-tester-1",
        name="Architecture Tester",
        email="arch@example.com",
    )
    db_session.add(user)
    db_session.flush()

    team = Team(name="Architecture Team")
    db_session.add(team)
    db_session.flush()

    membership = TeamMember(team_id=team.id, user_id=user.id, role="OWNER")
    db_session.add(membership)

    project = Project(team_id=team.id, name="Arch Project")
    db_session.add(project)
    db_session.flush()

    repo = Repository(
        project_id=project.id,
        host_repository_id="88801",
        owner="cloudpilot-test",
        name="cloudpilot-fastapi-service",
        url="https://github.com/cloudpilot-test/cloudpilot-fastapi-service",
    )
    db_session.add(repo)
    db_session.flush()

    branch = Branch(
        repository_id=repo.id,
        name="main",
        is_deployment_branch=True,
    )
    db_session.add(branch)
    db_session.flush()

    commit = Commit(
        repository_id=repo.id,
        branch_id=branch.id,
        sha=fake_github.add_repo("cloudpilot-test", "cloudpilot-fastapi-service").add_commit(
            "main", "init", FASTAPI_FILES
        ),
        message="feat: production api service",
        author_name="Arch Dev",
        committed_at=datetime.now(UTC),
    )
    db_session.add(commit)
    db_session.commit()

    token_resp = client.post(
        "/auth/dev-login",
        json={"github_user_id": user.github_user_id},
        headers={"Origin": "http://localhost:3000"},
    )
    token = token_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}

    # Run analysis
    analysis_resp = client.post(
        f"/repositories/{repo.id}/analyses",
        json={},
        headers=headers,
    )
    assert analysis_resp.status_code == 202
    analysis_id = analysis_resp.json()["id"]
    assert run_queued_job_inline(db_session, fake_github, uuid.UUID(analysis_id)) == "SUCCESS"

    return user, team, project, repo, token, analysis_id


def test_generate_and_retrieve_architecture(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.modules.architectures.service.settings.architect_automated_archetypes", True
    )
    _, _, project, _, token, analysis_id = _setup_analyzed_repo(client, db_session, fake_github)
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}

    # Generate Architecture Plan
    resp = client.post(
        f"/analyses/{analysis_id}/architectures",
        json={"region": "us-east-1"},
        headers=headers,
    )
    assert resp.status_code == 201
    plan_data = resp.json()
    assert plan_data["version_number"] == 1
    assert plan_data["status"] == "VALIDATED"
    assert plan_data["monthly_cost"] > 0
    arch_id = plan_data["architecture_id"]

    # Verify components
    components = plan_data["architecture_data"]["components"]
    component_types = [c["type"] for c in components]
    assert "vpc" in component_types
    assert "cloudfront" in component_types
    assert "ecs_service" in component_types
    # FastAPI + psycopg with a Dockerfile fits the automated archetype: priced from the AWS
    # price table (not the prototype's literals) and deployable end to end
    data = plan_data["architecture_data"]
    assert (data["archetype"], data["automated"]) == ("web-app", True)
    assert "rds" in component_types
    assert data["cost"]["pricing_as_of"][:2] == "20"
    assert plan_data["monthly_cost"] == data["cost"]["monthly_total"]

    # Retrieve Version
    get_ver_resp = client.get(
        f"/architectures/{arch_id}/versions/1",
        headers=headers,
    )
    assert get_ver_resp.status_code == 200
    assert get_ver_resp.json()["id"] == plan_data["id"]

    # List Project Architectures
    list_resp = client.get(f"/projects/{project.id}/architectures", headers=headers)
    assert list_resp.status_code == 200
    arch_list = list_resp.json()
    assert len(arch_list) == 1
    assert arch_list[0]["versions_count"] == 1
    assert arch_list[0]["latest_version"]["version_number"] == 1

    # Generate Version 2
    v2_resp = client.post(
        f"/analyses/{analysis_id}/architectures",
        json={"region": "sa-east-1"},
        headers=headers,
    )
    assert v2_resp.status_code == 201
    v2_data = v2_resp.json()
    assert v2_data["version_number"] == 2
    # no price table for sa-east-1 yet: honest fallback, not automated
    assert v2_data["architecture_data"]["automated"] is False
    assert v2_data["architecture_data"]["risks"][0]["code"] == "NOT_AUTOMATED"

    # Check that Version 1 is now marked SUPERSEDED
    v1_check = client.get(
        f"/architectures/{arch_id}/versions/1",
        headers=headers,
    )
    assert v1_check.status_code == 200
    assert v1_check.json()["status"] == "SUPERSEDED"


def test_architecture_permissions(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> None:
    _, _, _, _, _, analysis_id = _setup_analyzed_repo(client, db_session, fake_github)

    # Outsider
    outsider = User(
        github_user_id="outsider-arch-user",
        name="Outsider",
        email="outsider_arch@example.com",
    )
    db_session.add(outsider)
    db_session.commit()

    token_resp = client.post(
        "/auth/dev-login",
        json={"github_user_id": outsider.github_user_id},
        headers={"Origin": "http://localhost:3000"},
    )
    outsider_token = token_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {outsider_token}", "Origin": "http://localhost:3000"}

    resp = client.post(
        f"/analyses/{analysis_id}/architectures",
        json={},
        headers=headers,
    )
    # Foreign tenants must not learn that the object exists (08 §3).
    assert resp.status_code == 404


def test_architecture_not_found_handling(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> None:
    import uuid

    _, _, _, _, token, _analysis_id = _setup_analyzed_repo(client, db_session, fake_github)
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}

    # 404 for unknown analysis
    bad_arch_url = f"/analyses/{uuid.uuid4()}/architectures"
    assert client.post(bad_arch_url, json={}, headers=headers).status_code == 404

    # 404 for unknown architecture
    bad_ver_url = f"/architectures/{uuid.uuid4()}/versions/1"
    assert client.get(bad_ver_url, headers=headers).status_code == 404

    # 404 for unknown project architecture list
    bad_proj_arch_url = f"/projects/{uuid.uuid4()}/architectures"
    assert client.get(bad_proj_arch_url, headers=headers).status_code == 404


def test_with_the_rollout_flag_off_the_prototype_template_is_used(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-023: when ARCHITECT_AUTOMATED_ARCHETYPES is off, prototype template is used."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "architect_automated_archetypes", False)
    *_, token, analysis_id = _setup_analyzed_repo(client, db_session, fake_github)
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}
    resp = client.post(f"/analyses/{analysis_id}/architectures", json={}, headers=headers)
    assert resp.status_code == 201
    data = resp.json()["architecture_data"]
    assert data["automated"] is False
    assert data["archetype"] is None


def test_architecture_clarify_edit_and_template_endpoints(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> None:
    import uuid

    *_, token, analysis_id = _setup_analyzed_repo(client, db_session, fake_github)
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}

    # Clarify endpoint
    clarify = client.post(
        "/architectures/clarify",
        json={"conversation_history": ["10K users, 3x peak, us-east-1, 99.9% SLA"]},
        headers=headers,
    )
    assert clarify.status_code == 200
    assert clarify.json()["status"] == "ready"

    # Generate base architecture
    created = client.post(f"/analyses/{analysis_id}/architectures", json={}, headers=headers)
    assert created.status_code == 201
    arch_id = created.json()["architecture_id"]

    # an edit is a new version
    for number, message in ((1, "keep stack"), (2, "add ec2")):
        edit = client.post(
            f"/architectures/{arch_id}/versions/{number}/edit",
            json={"chat_message": message},
            headers=headers,
        )
        assert edit.status_code == 200
        assert edit.json()["version"]["version_number"] == number + 1

    # a design that CloudPilot does not deploy comes as a template in four forms
    for params in (
        {"format": "cloudformation"},
        {"format": "sam", "use_sam": "true"},
        {"format": "terraform", "network_mode": "external"},
        {"format": "ansible"},
    ):
        tpl = client.get(
            f"/architectures/{arch_id}/versions/3/template",
            params=params,
            headers=headers,
        )
        assert tpl.status_code == 200
        assert tpl.json()["template_yaml"]

    # Unknown architecture / version returns 404
    assert (
        client.post(
            f"/architectures/{uuid.uuid4()}/versions/1/edit",
            json={"chat_message": "add redis"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/architectures/{arch_id}/versions/999/edit",
            json={"chat_message": "add redis"},
            headers=headers,
        ).status_code
        == 404
    )


def test_a_design_cloudpilot_deploys_can_be_taken_along_as_code(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> None:
    """Leaving CloudPilot means running the same blocks with the same values."""
    *_, token, analysis_id = _setup_analyzed_repo(client, db_session, fake_github)
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}
    created = client.post(f"/analyses/{analysis_id}/architectures", json={}, headers=headers)
    versions = f"/architectures/{created.json()['architecture_id']}/versions"

    def code(version: int) -> dict[str, str]:
        answer = client.get(f"{versions}/{version}/code", headers=headers).json()
        return {file["path"]: file["content"] for file in answer["files"]}

    files = code(1)
    assert 'engine            = "postgres"' in files["data.tf"]
    assert "modules/database/main.tf" in files
    assert "modules/cache/main.tf" not in files  # only what the design uses
    assert "tofu apply" in files["README.md"]
    refused = client.get(f"{versions}/1/template", headers=headers)
    assert refused.status_code == 400
    assert "/code" in refused.json()["error"]["message"]

    archive = client.get(f"{versions}/1/code.zip", headers=headers)
    assert archive.headers["content-type"] == "application/zip"
    assert archive.content == client.get(f"{versions}/1/code.zip", headers=headers).content
    with zipfile.ZipFile(io.BytesIO(archive.content)) as packed:
        [folder] = {name.split("/")[0] for name in packed.namelist()}
        assert {name.removeprefix(f"{folder}/") for name in packed.namelist()} == files.keys()

    def edited(version: int, message: str) -> dict[str, Any]:
        path = f"{versions}/{version}/edit"
        body: dict[str, Any] = client.post(
            path, json={"chat_message": message}, headers=headers
        ).json()
        return body

    # a part the stack has: deployed as well
    assert edited(1, "add redis cache")["version"]["architecture_data"]["automated"] is True
    assert "cache.t4g.micro" in code(2)["data.tf"]

    # a part the stack does not have: drawn and priced, no longer deployed by CloudPilot
    edit = edited(2, "add ec2")
    assert edit["version"]["architecture_data"]["automated"] is False
    assert any("cannot deploy this by itself" in line for line in edit["diff_summary"])
    assert client.get(f"{versions}/3/template", headers=headers).json()["format"] != "opentofu"
    assert client.get(f"{versions}/3/code", headers=headers).status_code == 400

    theirs = headers_for(make_user(db_session))
    assert client.get(f"{versions}/1/code", headers=theirs).status_code == 404


def test_describing_the_load_keeps_the_design_deployable(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> None:
    """The web application always sends a workload profile."""
    *_, token, analysis_id = _setup_analyzed_repo(client, db_session, fake_github)
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}
    profile = {"expected_users": 10_000, "region": "eu-west-1"}
    created = client.post(
        f"/analyses/{analysis_id}/architectures",
        json={"region": "eu-west-1", "workload_profile": profile},
        headers=headers,
    ).json()["architecture_data"]
    assert (created["archetype"], created["automated"]) == ("web-app", True)
    assert created["region"] == "eu-west-1"
    assert "10,000 users" in created["assumptions"][0]["statement"]


def test_a_design_says_what_asked_for_each_part_and_how_the_ways_to_run_it_compare(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> None:
    owner, stranger = make_user(db_session), make_user(db_session)
    _, _, repository = connected_repository(db_session, fake_github, owner)
    h = headers_for(owner)
    analysis = client.post(f"/repositories/{repository.id}/analyses", json={}, headers=h).json()
    run_queued_job_inline(db_session, fake_github, uuid.UUID(analysis["id"]))
    made = client.post(f"/analyses/{analysis['id']}/architectures", json={}, headers=h).json()
    path = f"/architectures/{made['architecture_id']}/versions/1/reasons"
    reasons = client.get(path, headers=h).json()
    assert reasons["unasked"] == []
    by_id = {r["id"]: r for r in reasons["requirements"]}
    assert by_id["data:postgresql"]["met_by"] == ["db"]
    assert by_id["data:postgresql"]["where"][0].startswith("requirements.txt")
    assert reasons["options"][0]["id"] == "aws_production"
    assert client.get(path, headers=headers_for(stranger)).status_code == 404

    job = db_session.get_one(RepositoryAnalysis, uuid.UUID(analysis["id"]))
    job.analysis_data = None
    db_session.commit()
    assert client.get(path, headers=h).status_code == 404


def test_a_design_is_made_for_the_place_of_the_aws_account(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> None:
    """us-east-1 was assumed when nobody said a region, and a plan for it can never be applied
    by a team whose account is somewhere else."""
    _, team, _, _, token, analysis_id = _setup_analyzed_repo(client, db_session, fake_github)
    headers = {"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"}

    def region(**said: Any) -> str:
        made = client.post(f"/analyses/{analysis_id}/architectures", json=said, headers=headers)
        assert made.status_code == 201
        return str(made.json()["architecture_data"]["region"])

    assert region() == "us-east-1"  # no account yet
    make_account(db_session, team, "PENDING_VERIFICATION").default_region = "eu-central-1"
    make_account(db_session, team)
    assert region() == "eu-west-1"
    assert region(workload_profile={"expected_users": 500}) == "eu-west-1"
    assert region(region="eu-central-1") == "eu-central-1"
