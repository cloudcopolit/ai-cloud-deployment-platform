"""The assistant: who may ask, what is looked at and with whose rights, and what becomes of a
suggestion. The model is a script here; what it says is tested in the AI package."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from cloudpilot_ai.assistant.contracts import Reply
from cloudpilot_ai.contracts import ErrorCode, Usage
from cloudpilot_ai.errors import AgentError
from cloudpilot_ai.ports import LLMResponse
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.jobs import assistant as thinker
from app.jobs import housekeeping
from app.knowledge import store
from app.models import (
    AssistantNote,
    AssistantQuestion,
    AuditLog,
    Deployment,
    Environment,
    TeamMember,
    User,
)
from app.modules.assistant import looks
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub
from tests.server_world import join_server, use_keys

Said = dict[str, Any] | AgentError


class Model:
    """Says one line of its script after the other, and keeps what it was told."""

    def __init__(self, *script: Said, available: bool = True) -> None:
        self.script, self.available, self.told = list(script), available, []

    def complete_json(self, *, task: str, system: str, user: str, schema: Any) -> LLMResponse:
        self.told.append((system, user))
        said = self.script.pop(0)
        if isinstance(said, AgentError):
            raise said
        return LLMResponse(data=Reply(**said), usage=Usage())


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    use_keys(monkeypatch)
    world = build_world(client, db_session, fake_github, monkeypatch)
    world.team.assistant = True
    world.db.commit()
    return world


def ask(world: World, question: str = "Why is it slow?", status: int = 202, **about: Any) -> Any:
    where = about or {"environment_id": str(world.environment.id)}
    return world.post("/assistant/questions", {"question": question, **where}, status)


def think(world: World, model: Model) -> bool:
    return thinker.think_once(world.db, lambda db, row: model)  # type: ignore[arg-type,return-value]


def answer(world: World, asked: Any, model: Model) -> Any:
    """What the page does: look when it is asked to, wait otherwise."""
    for _ in range(12):
        now = world.get(f"/assistant/questions/{asked['id']}")
        if now["status"] in {"DONE", "FAILED"}:
            return now
        if now["status"] == "LOOKING":
            world.post(f"/assistant/questions/{asked['id']}/go-on")
        else:
            assert think(world, model)
    raise AssertionError(now)


def notes(world: World) -> int:
    return world.db.scalar(select(func.count()).select_from(AssistantNote)) or 0


def join(world: World, role: str) -> tuple[User, dict[str, str]]:
    user = make_user(world.db, role)
    world.db.add(TeamMember(team_id=world.team.id, user_id=user.id, role=role))
    world.db.commit()
    return user, headers_for(user)


# ───────────────────────── a question and its answer ─────────────────────────
def test_it_is_off_until_an_admin_turns_it_on(world: World) -> None:
    where = f"/teams/{world.team.id}"
    world.team.assistant = False
    world.db.commit()
    assert "off for this team" in ask(world, status=409)["error"]["message"]
    _, member = join(world, "VIEWER")
    body = {"assistant": True}
    assert world.client.patch(where, json=body, headers=member).status_code == 403
    changed = world.client.patch(where, json=body, headers=world.h).json()
    assert changed["assistant"] is True
    assert changed["name"] == world.team.name
    ask(world)
    world.client.patch(where, json={"assistant": False}, headers=world.h)
    actions = world.db.scalars(select(AuditLog.action).where(AuditLog.target_type == "team"))
    assert sorted(actions) == ["ASSISTANT_TURNED_OFF", "ASSISTANT_TURNED_ON"]


def test_it_looks_thinks_looks_again_and_answers(world: World) -> None:
    world.release()
    world.aws.numbers = {
        "CPUUtilization": [(datetime.now(UTC) - timedelta(minutes=5), 97.0)],
    }
    asked = ask(world)
    # the first looks need no model, and the first answer of the API has them already
    assert asked["status"] == "QUEUED"
    assert [step["kind"] for step in asked["steps"]] == ["environment", "alerts", "deployments"]
    assert asked["about"] == f"environment dev of {world.project.name}"
    assert notes(world) == 3

    model = Model(
        {"looks": [{"kind": "metrics", "minutes": 60}, {"kind": "guide", "text": "slow"}]},
        {
            "answer": "The processor is full.",
            "certainty": "shown",
            "because": [4],
            "proposal": {
                "kind": "settings",
                "why": "One copy has too little processor time.",
                "changes": [{"setting": "copies_max", "to": "4"}],
            },
        },
    )
    done = answer(world, asked, model)
    assert done["status"] == "DONE"
    assert [step["text"] for step in done["steps"]][3] == "Looked at the metrics of the last hour"
    assert done["answer"]["text"] == "The processor is full."
    assert done["answer"]["because"] == [4]
    first, second = (user for _, user in model.told)
    assert "Why is it slow?" in first
    assert '"over_time"' in second
    assert "97.0" in second
    suggestion = done["answer"]["suggestion"]
    assert suggestion["changes"] == [
        {
            "setting": "Most copies under load",
            "service": None,
            "before": "1",
            "after": "4",
        }
    ]
    assert suggestion["monthly_before"] > 0
    assert suggestion["not_possible"] is None
    # what was found is gone; the words about it stay
    assert notes(world) == 0


def test_the_next_question_knows_the_one_before(world: World) -> None:
    first = answer(world, ask(world), Model({"answer": "It sleeps.", "certainty": "likely"}))
    asked = ask(world, "And why?", environment_id=str(world.environment.id), after=first["id"])
    model = Model({"answer": "Nobody visits.", "certainty": "likely"})
    answer(world, asked, model)
    assert "It sleeps." in model.told[0][1]
    thread = world.get(f"/assistant/questions/{first['id']}/thread")
    assert [one["question"] for one in thread] == ["Why is it slow?", "And why?"]
    gone = world.client.delete(f"/assistant/questions/{asked['id']}/thread", headers=world.h)
    assert gone.status_code == 204
    assert world.db.scalar(select(func.count()).select_from(AssistantQuestion)) == 0


def test_a_failed_deployment_is_read_with_its_last_lines(world: World) -> None:
    from tests.deploy_world import FakeWorkspace

    FakeWorkspace.fail = "apply"
    created = world.deploy()
    world.run("source")
    world.run("plan")
    world.approve(created["id"])
    world.run("apply")
    asked = ask(world, "What happened?", deployment_id=created["id"])
    assert asked["environment_id"] == str(world.environment.id)
    assert [step["kind"] for step in asked["steps"]][-1] == "deployment"
    model = Model({"answer": "A quota of RDS.", "certainty": "shown", "because": [4]})
    assert answer(world, asked, model)["answer"]["certainty"] == "shown"
    assert "quota exceeded" in model.told[0][1]


def test_a_question_about_no_environment(world: World) -> None:
    asked = ask(world, "How do I add a domain?", team_id=str(world.team.id))
    assert [step["kind"] for step in asked["steps"]] == ["overview"]
    model = Model(
        {"looks": [{"kind": "logs"}, {"kind": "guide", "text": "domain"}]},
        {"answer": "On the page of the environment.", "certainty": "shown", "because": [2]},
    )
    done = answer(world, asked, model)
    # there is nothing whose logs could be read, so that wish is dropped
    assert [step["kind"] for step in done["steps"]] == ["overview", "guide"]
    assert done["answer"]["suggestion"] is None
    assert "one environment" in str(looks.take(looks.Subject(world.db, world.owner, None), LOGS))
    ask(world, status=404, environment_id=None)


LOGS = looks.Look(kind="logs")


def test_a_log_is_read_only_where_that_is_allowed(world: World) -> None:
    world.release()
    world.aws.said = [(time.time() - 30, "web/app/a", "password=hunter2-and-more timeout")]
    wish = {"looks": [{"kind": "logs", "text": "timeout"}]}
    end = {"answer": "No.", "certainty": "unknown"}
    model = Model(wish, end)
    done = answer(world, ask(world), model)
    assert "logs" not in [step["kind"] for step in done["steps"]]
    assert "logs" not in model.told[0][0].split("What you can look at:")[1].split("\n")[0]

    where = f"/environments/{world.environment.id}"
    changed = world.client.patch(where, json={"assistant_logs": True}, headers=world.h).json()
    assert changed["assistant_logs"] is True
    model = Model(wish, end)
    done = answer(world, ask(world), model)
    assert done["steps"][-1]["text"] == "Read the logs of the last hour for “timeout”: 1 line"
    assert "web: password" in model.told[1][1]


def test_a_look_that_fails_is_an_answer_too(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.release()
    world.aws.fail["cloudwatch:GetMetricData"] = "Throttling"
    model = Model(
        {"looks": [{"kind": "metrics"}]},
        {"looks": [{"kind": "deployment", "deployment": "00000000"}]},
        {"looks": [{"kind": "application"}]},
        {"answer": "I do not see why.", "certainty": "shown", "because": [4]},
    )

    def breaks(*_: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setitem(looks._LOOKS, "application", breaks)
    done = answer(world, ask(world), model)
    assert [step["failed"] for step in done["steps"]] == [False] * 3 + [True] * 3
    assert "no such deployment" in done["steps"][4]["text"]
    assert "could not be read right now" in done["steps"][5]["text"]
    assert done["answer"]["certainty"] == "likely"  # a look that failed shows nothing


def test_the_look_at_the_code(world: World) -> None:
    subject = looks.Subject(world.db, world.owner, world.environment)
    found = looks.take(subject, looks.Look(kind="application"))
    assert isinstance(found, looks.Found)
    assert '"framework":"FastAPI"' in (found.text() or "")


# ───────────────────────── a customer's own server ─────────────────────────
def test_a_server_answers_when_it_calls(world: World) -> None:
    vps = join_server(world)
    vps.release()
    world.db.execute(update(Environment).values(assistant_logs=True))
    world.db.commit()
    asked = ask(world, environment_id=vps.environment_id)
    assert think(world, Model({"looks": [{"kind": "logs"}, {"kind": "alerts", "minutes": 5}]}))
    where = f"/assistant/questions/{asked['id']}"
    waits = world.post(f"{where}/go-on")
    assert waits["status"] == "LOOKING"
    assert world.post(f"{where}/go-on")["status"] == "LOOKING"
    [question] = vps.agent.ask()["questions"]
    path = f"/agent/v1/questions/{question['id']}/answer"
    vps.agent.call("POST", path, {"logs": {"lines": [], "more": False}}, 204)
    now = world.post(f"{where}/go-on")
    assert now["status"] == "QUEUED"
    assert now["steps"][3]["text"] == "Read the logs of the last hour: no line"
    model = Model({"answer": "It says nothing.", "certainty": "likely"})
    assert answer(world, asked, model)["answer"]["suggestion"] is None
    assert '"lines":[]' in model.told[0][1]


# ───────────────────────── who ─────────────────────────
def test_a_question_belongs_to_the_person_who_asked(world: World) -> None:
    asked = ask(world)
    _, other = join(world, "OWNER")
    where = f"/assistant/questions/{asked['id']}"
    for method, path in (
        ("GET", where),
        ("GET", f"{where}/thread"),
        ("POST", f"{where}/go-on"),
        ("POST", f"{where}/plan"),
        ("DELETE", f"{where}/thread"),
    ):
        assert world.client.request(method, path, headers=other).status_code == 404
    stranger = headers_for(make_user(world.db, "Somebody"))
    body = {"question": "Hello?", "environment_id": str(world.environment.id)}
    assert world.client.post("/assistant/questions", json=body, headers=stranger).status_code == 404


def test_it_sees_no_more_than_the_person(world: World) -> None:
    world.release()
    world.db.execute(update(Environment).values(restricted=True, assistant_logs=True))
    user, h = join(world, "VIEWER")
    body = {"question": "What is wrong?", "environment_id": str(world.environment.id)}
    asked = world.client.post("/assistant/questions", json=body, headers=h).json()
    assert [step["kind"] for step in asked["steps"]] == ["alerts", "deployments"]
    row = world.db.get(AssistantQuestion, uuid.UUID(asked["id"]))
    assert row is not None
    assert (row.may_propose, row.may_look_at) == (False, ["alerts", "deployments", "guide"])

    # somebody who left the team gets no answer any more
    world.db.query(TeamMember).filter_by(user_id=user.id).delete()
    world.db.commit()
    where = f"/assistant/questions/{asked['id']}"
    assert world.client.get(where, headers=h).status_code == 404


def test_the_rights_are_checked_at_the_moment_of_the_look(world: World) -> None:
    world.release()
    user, h = join(world, "ADMIN")
    body = {"question": "What is wrong?", "environment_id": str(world.environment.id)}
    asked = world.client.post("/assistant/questions", json=body, headers=h).json()
    assert think(world, Model({"looks": [{"kind": "metrics"}]}))
    world.db.query(TeamMember).filter_by(user_id=user.id).update({"role": "VIEWER"})
    world.db.execute(update(Environment).values(restricted=True))
    world.db.commit()
    world.aws.calls.clear()
    where = f"/assistant/questions/{asked['id']}/go-on"
    now = world.client.post(where, headers=h).json()
    assert now["steps"][-1]["failed"] is True
    assert not world.aws.called("cloudwatch:GetMetricData")


# ───────────────────────── limits and mishaps ─────────────────────────
def test_a_team_has_so_many_questions_a_day(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "assistant_questions_per_day", 2)
    one, two = ask(world), ask(world)
    # the first was left behind; nobody pays for an answer that nobody reads
    left = world.get(f"/assistant/questions/{one['id']}")
    assert (left["status"], left["error_message"]) == (
        "FAILED",
        "You asked something else before this was answered.",
    )
    world.client.delete(f"/assistant/questions/{two['id']}/thread", headers=world.h)
    assert "2 questions today" in ask(world, status=429)["error"]["message"]


def failure(code: ErrorCode) -> AgentError:
    return AgentError.of(code, "no")


def test_without_a_model_it_says_what_is_known(world: World) -> None:
    store.sync(world.db)
    done = answer(world, ask(world, "How do alerts work?"), Model(available=False))
    assert done["answer"]["by_rules"] is True
    assert "Nothing is reported as wrong" in done["answer"]["text"]
    assert "alerts" in {page["page"] for page in done["answer"]["pages"]}
    assert all(page["title"] for page in done["answer"]["pages"])
    # a provider that does not answer is the same as none
    broken = Model(*[failure(ErrorCode.LLM_UNAVAILABLE)] * 2)
    assert answer(world, ask(world, "Alerts?"), broken)["answer"]["by_rules"] is True


def test_an_answer_that_does_not_fit_ends_the_question(world: World) -> None:
    done = answer(world, ask(world), Model(failure(ErrorCode.LLM_INVALID_OUTPUT)))
    assert done["status"] == "FAILED"
    assert "Ask again" in done["error_message"]


def test_a_worker_that_died_is_followed_by_another(world: World) -> None:
    asked = ask(world)
    row = world.db.get(AssistantQuestion, uuid.UUID(asked["id"]))
    assert row is not None
    row.status, row.attempts = "THINKING", 1
    row.held_until = datetime.now(UTC) + timedelta(minutes=1)
    world.db.commit()
    assert think(world, Model()) is False
    row.held_until = datetime.now(UTC) - timedelta(seconds=1)
    world.db.commit()
    assert think(world, Model({"answer": "Here.", "certainty": "likely"}))
    assert world.get(f"/assistant/questions/{asked['id']}")["answer"]["text"] == "Here."

    asked = ask(world)
    this = update(AssistantQuestion).where(AssistantQuestion.id == uuid.UUID(asked["id"]))
    world.db.execute(this.values(status="THINKING", attempts=3))
    world.db.commit()
    assert think(world, Model())
    assert world.get(f"/assistant/questions/{asked['id']}")["status"] == "FAILED"


def test_what_was_thought_about_a_deleted_question_goes_nowhere(world: World) -> None:
    asked = ask(world)

    class Slow(Model):
        def complete_json(self, **told: Any) -> LLMResponse:
            world.client.delete(f"/assistant/questions/{asked['id']}/thread", headers=world.h)
            return super().complete_json(**told)

    assert think(world, Slow({"answer": "Too late.", "certainty": "likely"}))
    assert world.db.scalar(select(func.count()).select_from(AssistantQuestion)) == 0


def test_the_thread_goes_on_after_a_mistake(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    stop, calls = threading.Event(), []

    def once(_: Session) -> bool:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        stop.set()
        return True

    monkeypatch.setattr(thinker, "PAUSE_S", 0.01)
    monkeypatch.setattr(thinker, "think_once", once)
    thinker.start(stop).join(timeout=5)
    assert len(calls) == 2


def test_questions_are_deleted_after_a_month_and_with_the_account(world: World) -> None:
    asked = ask(world)
    old = datetime.now(UTC) - timedelta(days=31)
    world.db.execute(update(AssistantNote).values(created_at=old))
    world.db.execute(update(AssistantQuestion).values(created_at=old))
    world.db.commit()
    gone = housekeeping.tidy(world.db)
    assert (gone["assistant_notes"], gone["assistant_questions"]) == (3, 1)
    world.client.get(f"/assistant/questions/{asked['id']}", headers=world.h)

    user, h = join(world, "ADMIN")
    body = {"question": "Hello?", "environment_id": str(world.environment.id)}
    assert world.client.post("/assistant/questions", json=body, headers=h).status_code == 202
    from app.modules.auth.closing import close_account

    close_account(world.db, user)
    assert world.db.scalar(select(func.count()).select_from(AssistantQuestion)) == 0


# ───────────────────────── suggestions ─────────────────────────
def suggested(world: World, **proposal: Any) -> Any:
    said = {
        "answer": "Do this.",
        "certainty": "likely",
        "proposal": {"why": "Because.", **proposal},
    }
    return answer(world, ask(world), Model(said))


def plan(world: World, asked: Any, status: int = 201) -> Any:
    return world.post(f"/assistant/questions/{asked['id']}/plan", status=status)


def test_a_change_of_settings_becomes_a_plan(world: World) -> None:
    before = world.release()
    changes = [{"setting": "cpu", "to": "512"}, {"setting": "memory", "to": "2048"}]
    changes += [{"setting": "database_storage_max_gb", "to": "100"}]
    changes += [{"setting": "outgoing_port", "to": "587"}]
    asked = suggested(world, kind="settings", changes=changes)
    shown = [(c["before"], c["after"]) for c in asked["answer"]["suggestion"]["changes"]]
    assert shown == [
        ("0.25 vCPU", "0.5 vCPU"),
        ("0.5 GB", "2 GB"),
        ("50 GB", "100 GB"),
        ("closed", "587"),
    ]
    made = plan(world, asked)
    deployment = world.get(f"/deployments/{made['deployment_id']}")
    assert deployment["commit_sha"] == before["commit_sha"]
    assert world.run("plan") == "AWAITING_APPROVAL"  # a person decides, as always
    row = world.db.get_one(Environment, world.environment.id)
    assert (row.settings["cpu"], row.settings["egress_ports"]) == (512, [587])
    entry = world.db.scalar(select(AuditLog).where(AuditLog.action == "ASSISTANT_SUGGESTION_USED"))
    assert entry is not None
    assert entry.target_id == made["deployment_id"]

    again = world.get(f"/assistant/questions/{asked['id']}")["answer"]["suggestion"]
    assert again["used_deployment_id"] == made["deployment_id"]
    assert "already" in plan(world, asked, 409)["error"]["message"]


def test_going_back_and_doing_it_again(world: World) -> None:
    first, second = world.release(), world.release()
    asked = suggested(world, kind="go_back", deployment=first["id"].replace("-", "")[:8])
    assert asked["answer"]["suggestion"]["commit_sha"] == first["commit_sha"]
    made = world.db.get_one(Deployment, uuid.UUID(plan(world, asked)["deployment_id"]))
    assert made.rollback_target_id == uuid.UUID(first["id"])
    world.run("plan")

    # one that waits for a decision is not pushed aside by a suggestion
    asked = suggested(world, kind="deploy_again")
    assert "waits for approval" in asked["answer"]["suggestion"]["not_possible"]
    assert "waits for approval" in plan(world, asked, 409)["error"]["message"]
    world.post(f"/deployments/{made.id}/cancel")
    again = world.db.get_one(Deployment, uuid.UUID(plan(world, asked)["deployment_id"]))
    assert str(again.architecture_version_id) == second["architecture_version_id"]


@pytest.mark.parametrize(
    "proposal",
    [
        {"kind": "settings", "changes": [{"setting": "memory", "to": "lots"}]},
        {"kind": "settings", "changes": [{"setting": "memory", "to": "12345"}]},
        {"kind": "settings", "changes": [{"setting": "copies_max", "to": "1"}]},
        {"kind": "settings", "changes": [{"setting": "memory", "service": "x", "to": "1024"}]},
        {"kind": "settings", "changes": [{"setting": "database_size", "to": "db.x99.huge"}]},
    ],
)
def test_a_suggestion_that_makes_no_sense_is_left_out(world: World, proposal: Any) -> None:
    world.release()
    asked = suggested(world, **proposal)
    assert asked["answer"]["text"] == "Do this."
    assert asked["answer"]["suggestion"] is None
    assert plan(world, asked, 400)["error"]["message"]


def test_there_is_nothing_to_use(world: World) -> None:
    asked = answer(world, ask(world), Model({"answer": "Fine.", "certainty": "likely"}))
    assert "suggests nothing" in plan(world, asked, 404)["error"]["message"]
    asked = suggested(world, kind="deploy_again")
    assert "Nothing was deployed" in asked["answer"]["suggestion"]["not_possible"]


def test_somebody_whose_role_changed_cannot_use_it(world: World) -> None:
    world.release()
    user, h = join(world, "ADMIN")
    where = {"environment_id": str(world.environment.id)}
    mine: Callable[..., Any] = world.client.request
    asked = mine(
        "POST", "/assistant/questions", json={"question": "Slow?", **where}, headers=h
    ).json()
    said = {
        "answer": "Do this.",
        "certainty": "likely",
        "proposal": {
            "kind": "settings",
            "why": "x",
            "changes": [{"setting": "copies_max", "to": "4"}],
        },
    }
    think(world, Model(said))
    world.db.query(TeamMember).filter_by(user_id=user.id).update({"role": "VIEWER"})
    world.db.commit()
    now = mine("GET", f"/assistant/questions/{asked['id']}", headers=h).json()
    assert "Your role" in now["answer"]["suggestion"]["not_possible"]
    refused = mine("POST", f"/assistant/questions/{asked['id']}/plan", headers=h)
    assert refused.status_code in (403, 409)


def test_saved_settings_are_not_lost_when_no_plan_can_be_made(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.release()
    asked = suggested(world, kind="settings", changes=[{"setting": "copies_max", "to": "4"}])
    world.aws.fail["ecr:DescribeImages"] = "Throttling"
    message = plan(world, asked, 409)["error"]["message"]
    assert message.startswith("The settings are saved, but no plan was made:")
