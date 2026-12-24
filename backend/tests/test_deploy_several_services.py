"""A repository with a site, an API and a worker in one environment, and a site on its own."""

from __future__ import annotations

import io
import itertools
import tarfile
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.deploy import release
from tests.deploy_world import FakeWorkspace, World, build_world
from tests.factories import make_environment
from tests.fakes import FakeGitHub

SITE = {
    "package.json": '{"name":"web","scripts":{"build":"vite build"},'
    '"dependencies":{"react":"18.3.1"},"devDependencies":{"vite":"5.4.0"}}',
    "package-lock.json": "{}",
    "index.html": "<html></html>",
}
BACKEND = {
    "backend/requirements.txt": "fastapi==0.115.0\nuvicorn==0.30.0\ncelery==5.4.0\nredis==5.0.8\n",
    "backend/main.py": "from fastapi import FastAPI\napp = FastAPI()\n"
    '@app.get("/api/items")\ndef items(): return []\n',
    "backend/Procfile": "web: uvicorn main:app --port $PORT\nworker: celery -A tasks worker\n"
    "release: python migrate.py\n",
}


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    files = {f"frontend/{name}": text for name, text in SITE.items()} | BACKEND
    made = build_world(client, db_session, fake_github, monkeypatch, files)
    FakeWorkspace.plan_name = "site_api_worker"
    made.environment.settings = {"access": "public", "monthly_budget_usd": 200}
    db_session.commit()
    return made


def test_one_release_brings_the_site_the_api_and_the_worker(world: World) -> None:
    created = world.deploy(allow_missing_variables=True)
    assert world.run("source") == "QUEUED"
    [archive] = world.uploads.values()
    with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
        names = packed.getnames()
    assert {"backend/Dockerfile", "frontend/Dockerfile"} <= set(names)  # both were written

    assert world.run("plan") == "AWAITING_APPROVAL"
    builds = [b["values"] for b in world.aws.builds.values()]
    assert sorted(b["OUTPUT"] for b in builds) == ["image", "site"]  # the worker shares an image
    stack = FakeWorkspace.made[-1].variables
    assert stack["site"]["spa"] is True
    assert stack["cache"]["node_type"] == "cache.t4g.micro"
    backend, worker = stack["services"]["backend"], stack["services"]["worker"]
    assert backend["image"] == worker["image"]
    assert (backend["path"], worker["path"], worker["port"]) == ("/api", None, None)

    world.approve(created["id"])
    assert world.run("apply") == "VERIFY_QUEUED"
    [command] = world.aws.called("ecs:RunTask")  # once, in the image of the API
    assert command["overrides"]["containerOverrides"][0]["command"][-1] == "python migrate.py"
    assert {c["service"] for c in world.aws.called("ecs:UpdateService")} == {
        "cp-x-backend",
        "cp-x-worker",
    }
    assert world.run("verify") == "SUCCESS"
    done = world.get(f"/deployments/{created['id']}")
    assert done["site"] == stack["site"]["release"]
    assert {s["name"]: s["path"] for s in done["services"]} == {"backend": "/api", "worker": None}


def test_only_what_changed_is_built_again(world: World) -> None:
    first = world.release(allow_missing_variables=True)
    second = world.deploy(allow_missing_variables=True)
    assert second["status"] == "QUEUED"  # nothing to build
    assert second["site"] == first["site"]
    assert len(world.aws.builds) == 2


def test_the_previous_site_comes_back_with_the_previous_images(world: World) -> None:
    first = world.release(allow_missing_variables=True)
    world.aws.objects = {k: v for k, v in world.aws.objects.items() if "manifests/" not in k}
    for images in world.aws.images.values():
        images.clear()  # so the next release is built again
    second = world.release(allow_missing_variables=True)
    assert second["site"] != first["site"]
    back = world.post(f"/environments/{world.environment.id}/rollback", status=201)
    assert back["site"] == first["site"]
    assert [s["image_uri"] for s in back["services"]] == [s["image_uri"] for s in first["services"]]


def test_an_image_cannot_stand_in_for_several_services(world: World) -> None:
    image = "333888905249.dkr.ecr.eu-west-1.amazonaws.com/mine@sha256:" + "a" * 64
    refused = world.deploy(400, source={"type": "image", "image_uri": image})
    assert "cannot replace everything" in refused["error"]["message"]


def test_each_service_can_have_its_own_size(world: World) -> None:
    size = {"cpu": 1024, "memory": 2048, "min_tasks": 2, "max_tasks": 4}
    path = f"/environments/{world.environment.id}"
    estimate = world.post(f"{path}/estimate", {"settings": {"services": {"worker": size}}})
    assert (estimate["site"], estimate["cache"], estimate["database"]) == (True, True, None)
    sizes = {s["name"]: s["size"] for s in estimate["services"]}
    assert sizes["worker"] == size
    assert sizes["backend"]["cpu"] == 256
    changed = world.client.patch(
        path, json={"settings": {"services": {"worker": size}}}, headers=world.h
    )
    assert changed.json()["settings"]["services"] == {"worker": size}
    world.release(allow_missing_variables=True)
    services = FakeWorkspace.made[-1].variables["services"]
    assert (services["worker"]["cpu"], services["backend"]["cpu"]) == (1024, 256)
    removed = world.client.patch(
        path, json={"settings": {"services": {"worker": None}}}, headers=world.h
    )
    assert removed.json()["settings"]["services"] == {}
    assert "services.worker.cpu" not in removed.json()["pending_settings"]


def test_a_site_on_its_own_has_nothing_to_roll_out(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = build_world(client, db_session, fake_github, monkeypatch, SITE)
    world.environment.settings = {"access": "public"}
    FakeWorkspace.plan_name = "site_only"
    done = world.release()
    states = {s["step_type"]: s["status"] for s in done["steps"]}
    assert (states["RELEASE"], states["ROLLOUT"], states["HEALTH_CHECK"]) == (
        "SKIPPED",
        "SKIPPED",
        "SUCCESS",
    )
    assert done["services"] == []
    assert not world.aws.images  # no registry for files

    # destroying the only environment removes the files as well
    assert any(key.endswith("index.html") for key in world.aws.objects)
    world.post(f"/environments/{world.environment.id}/destroy", {"confirm": world.environment.name})
    assert world.run("destroy") == "DESTROYED"
    assert not any(key.endswith((".html", ".json")) for key in world.aws.objects)


def test_new_files_are_live_when_every_place_has_them(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = build_world(client, db_session, fake_github, monkeypatch, SITE)
    world.environment.settings = {"access": "public"}
    FakeWorkspace.plan_name, FakeWorkspace.remembers = "site_only", True
    world.release()
    asked = ("cloudfront:GetDistribution", {"Id": "EDGE1"})
    assert asked not in world.aws.calls  # nobody uses a new address yet

    world.aws.objects = {k: v for k, v in world.aws.objects.items() if "manifests/" not in k}
    again = world.release()
    rollout = next(s for s in again["steps"] if s["step_type"] == "ROLLOUT")
    assert (rollout["status"], world.aws.calls.count(asked)) == ("SUCCESS", 2)

    world.aws.objects = {k: v for k, v in world.aws.objects.items() if "manifests/" not in k}
    world.aws.edge = ["InProgress"]
    clock = itertools.count(step=700)
    later = SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda _: None)
    monkeypatch.setattr(release, "time", later)
    late = world.deploy()
    for action, status in (("source", "QUEUED"), ("plan", "AWAITING_APPROVAL")):
        assert world.run(action) == status
    world.approve(late["id"])
    assert world.run("apply") == "FAILED"
    assert world.get(f"/deployments/{late['id']}")["error_code"] == "EDGE_TIMEOUT"


def test_files_stay_while_another_environment_may_show_them(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = build_world(client, db_session, fake_github, monkeypatch, SITE)
    world.environment.settings = {"access": "public"}
    make_environment(db_session, world.project, world.account, name="prod")
    FakeWorkspace.plan_name = "site_only"
    world.release()
    world.post(f"/environments/{world.environment.id}/destroy", {"confirm": world.environment.name})
    world.run("destroy")
    assert any(key.endswith("index.html") for key in world.aws.objects)
