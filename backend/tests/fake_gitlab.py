"""GitLab as CloudPilot sees it: signing in, projects, and what CloudPilot writes back. Answers have
the shapes of docs.gitlab.com; nobody at GitLab was asked."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

from tests.fakes import sha_of, tar_gz

SITE = "https://gitlab.test"
LEVELS = {"guest": 10, "reporter": 20, "developer": 30, "maintainer": 40}


@dataclass
class FakeProject:
    number: int
    path: str
    visibility: str = "private"
    default_branch: str | None = "main"
    people: dict[str, str] = field(default_factory=dict)  # user name -> level
    commits: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # newest first
    files: dict[str, dict[str, str]] = field(default_factory=dict)
    submodules: dict[str, str] = field(default_factory=dict)
    statuses: list[dict[str, Any]] = field(default_factory=list)
    merge_requests: list[dict[str, Any]] = field(default_factory=list)
    hooks: dict[int, dict[str, Any]] = field(default_factory=dict)
    environments: list[dict[str, Any]] = field(default_factory=list)
    deployments: list[dict[str, Any]] = field(default_factory=list)

    def add_commit(self, branch: str, message: str, files: dict[str, str] | None = None) -> str:
        history = self.commits.setdefault(branch, [])
        sha = sha_of(f"{self.path}/{branch}/{len(history)}/{message}")
        when = datetime(2026, 10, 1, tzinfo=UTC) + timedelta(hours=len(history))
        history.insert(
            0,
            {
                "id": sha,
                "message": message,
                "author_name": "Dev",
                "committed_date": when.isoformat(),
            },
        )
        parent = history[1]["id"] if len(history) > 1 else None
        self.files[sha] = {**(self.files.get(parent, {}) if parent else {}), **(files or {})}
        return sha

    def open_request(self, number: int, branch: str, **more: Any) -> None:
        self.merge_requests.insert(
            0,
            {
                "iid": number,
                "title": f"Change {number}",
                "author": {"username": "sara"},
                "source_branch": branch,
                "sha": self.commits[branch][0]["id"],
                "target_branch": "main",
                "labels": [],
                "source_project_id": self.number,
                "target_project_id": self.number,
            }
            | more,
        )


class FakeGitLab:
    def __init__(self, site: str = SITE) -> None:
        self.site = site
        self.people: dict[str, dict[str, Any]] = {}
        self.projects: dict[str, FakeProject] = {}
        self.used: set[str] = set()
        self.access: dict[str, tuple[str, str]] = {}  # token -> person, scope
        self.refresh: dict[str, tuple[str, str]] = {}
        self.requests: list[httpx.Request] = []
        self.renewed = 0
        self.answer_with: int | None = None

    def add_person(self, name: str, **more: Any) -> dict[str, Any]:
        self.people[name] = {
            "id": 500 + len(self.people),
            "username": name,
            "name": name.title(),
            "email": f"{name}@example.com",
            "confirmed_at": "2026-01-01T00:00:00Z",
            "avatar_url": None,
            "two_factor_enabled": False,
        } | more
        return self.people[name]

    def add_project(self, path: str, **more: Any) -> FakeProject:
        project = FakeProject(number=9000 + len(self.projects), path=path, **more)
        self.projects[path] = project
        return project

    def allow(self, address: str, person: str) -> dict[str, str]:
        """The person presses "Authorize" on GitLab's page. What the browser brings back."""
        url = urlsplit(address)
        assert f"{url.scheme}://{url.netloc}{url.path}" == f"{self.site}/oauth/authorize"
        asked = {key: values[0] for key, values in parse_qs(url.query).items()}
        assert asked["response_type"] == "code"
        assert asked["code_challenge_method"] == "S256"
        # the code says it all, so that a browser test can play the page as well
        known = {key: asked[key] for key in ("redirect_uri", "scope", "code_challenge")}
        code = base64.urlsafe_b64encode(json.dumps(known | {"person": person}).encode()).decode()
        return {"code": code, "state": asked["state"]}

    # ───────────────────────── answering ─────────────────────────
    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.answer_with:
            return httpx.Response(self.answer_with, json={"message": "no"})
        url = urlsplit(str(request.url))
        assert f"{url.scheme}://{url.netloc}" == self.site
        if url.path == "/oauth/token":
            return self._token(dict(parse_qsl(request)))
        if url.path == "/oauth/revoke":
            self.refresh.pop(dict(parse_qsl(request))["token"], None)
            return httpx.Response(200, json={})
        path = str(request.url.raw_path.decode()).split("?")[0].removeprefix("/api/v4")
        query = {key: values for key, values in parse_qs(url.query).items()}
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        if key and key not in self.access:
            return httpx.Response(401, json={"message": "401 Unauthorized"})
        person, scope = self.access.get(key, ("", ""))
        if path == "/user":
            return httpx.Response(200, json=self.people[person])
        if path == "/projects":
            wanted = query.get("search", [""])[0]
            rows = [
                self._read(p, person)
                for p in self.projects.values()
                if wanted in p.path and LEVELS.get(p.people.get(person, ""), 0) >= 20
            ]
            return httpx.Response(200, json=rows)
        found = re.fullmatch(r"/projects/([^/]+)(/.*)?", path)
        project = self.projects.get(unquote(found[1])) if found else None
        level = LEVELS.get(project.people.get(person, ""), 0) if project else 0
        if project is None or not (project.visibility == "public" or level):
            return httpx.Response(404, json={"message": "404 Project Not Found"})
        assert found
        rest = found[2] or ""
        if request.method != "GET":
            if scope != "api" or level < (40 if rest.startswith("/hooks") else 30):
                return httpx.Response(403, json={"message": "403 Forbidden"})
            body = json.loads(request.content) if request.content else {}
            return self._write(project, request.method, rest, body)
        if rest and project.visibility != "public" and level < 20:
            return httpx.Response(403, json={"message": "403 Forbidden"})
        return self._look(project, rest, {k: v for k, v in query.items()}, person)

    def _token(self, asked: dict[str, str]) -> httpx.Response:
        refused = httpx.Response(400, json={"error": "invalid_grant"})
        if (asked["client_id"], asked["client_secret"]) != ("gitlab-app", "gitlab-secret"):
            return httpx.Response(401, json={"error": "invalid_client"})
        if asked["grant_type"] == "refresh_token":
            who = self.refresh.pop(asked["refresh_token"], None)
            if who is None:
                return refused
            self.renewed += 1
            self.access = {k: v for k, v in self.access.items() if v[0] != who[0]}
            return self._give(*who)
        if asked["code"] in self.used or not asked["code"].startswith("ey"):
            return refused
        self.used.add(asked["code"])
        code = json.loads(base64.urlsafe_b64decode(asked["code"]))
        if code["redirect_uri"] != asked["redirect_uri"]:
            return refused
        digest = hashlib.sha256(asked["code_verifier"].encode()).digest()
        if base64.urlsafe_b64encode(digest).decode().rstrip("=") != code["code_challenge"]:
            return refused
        return self._give(code["person"], code["scope"])

    def _give(self, person: str, scope: str) -> httpx.Response:
        number = len(self.access) + len(self.refresh) + self.renewed * 100
        access, refresh = f"glat-{person}-{number}", f"glrt-{person}-{number}"
        self.access[access], self.refresh[refresh] = (person, scope), (person, scope)
        body = {"access_token": access, "refresh_token": refresh, "expires_in": 7200}
        return httpx.Response(200, json=body | {"scope": scope, "token_type": "Bearer"})

    def _read(self, project: FakeProject, person: str) -> dict[str, Any]:
        level = LEVELS.get(project.people.get(person, ""), 0)
        rights = {"project_access": {"access_level": level} if level else None}
        return {
            "id": project.number,
            "path_with_namespace": project.path,
            "web_url": f"{self.site}/{project.path}",
            "default_branch": project.default_branch,
            "visibility": project.visibility,
            "permissions": rights | {"group_access": None},
        }

    def _look(
        self, project: FakeProject, rest: str, query: dict[str, list[str]], person: str
    ) -> httpx.Response:
        def one(name: str) -> str:
            return query.get(name, [""])[0]

        def ok(body: Any) -> httpx.Response:
            return httpx.Response(200, json=body)

        everything = {c["id"]: c for history in project.commits.values() for c in history}
        if rest == "":
            return ok(self._read(project, person))
        if rest == "/repository/branches":
            return ok(
                [{"name": n, "commit": {"id": h[0]["id"]}} for n, h in project.commits.items()]
            )
        if rest == "/repository/commits":
            return ok(project.commits.get(one("ref_name"), [])[: int(one("per_page"))])
        if match := re.fullmatch(r"/repository/commits/([0-9a-f]{40})(/statuses)?", rest):
            if match[2]:
                return ok(project.statuses)
            commit = everything.get(match[1])
            return ok(commit) if commit else httpx.Response(404, json={"message": "404"})
        if rest == "/repository/merge_base":
            branch, sha = query["refs[]"]
            if sha not in everything:
                return httpx.Response(400, json={"message": "Could not find ref"})
            there = sha in {c["id"] for c in project.commits.get(branch, [])}
            return ok({"id": sha if there else "0" * 40})
        if rest == "/merge_requests":
            return ok(project.merge_requests)
        if rest == "/repository/archive.tar.gz":
            files = project.files.get(one("sha"))
            if files is None:
                return httpx.Response(404, json={"message": "404 File Not Found"})
            name = project.path.rsplit("/", 1)[-1]
            return httpx.Response(200, content=tar_gz(files, f"{name}-{one('sha')}"))
        if rest == "/repository/tree":
            return ok(
                [
                    {"path": path, "id": commit, "type": "commit"}
                    for path, commit in project.submodules.items()
                ]
            )
        if match := re.fullmatch(r"/repository/files/([^/]+)/raw", rest):
            text = project.files.get(one("ref"), {}).get(unquote(match[1]))
            if text is None:
                return httpx.Response(404, json={"message": "404 File Not Found"})
            return httpx.Response(200, content=text.encode())
        raise AssertionError(f"GitLab was asked for {rest}")

    def _write(
        self, project: FakeProject, method: str, rest: str, body: dict[str, Any]
    ) -> httpx.Response:
        if rest == "/hooks":
            number = 70 + len(project.hooks)
            project.hooks[number] = body
            return httpx.Response(201, json={"id": number})
        if match := re.fullmatch(r"/hooks/(\d+)", rest):
            project.hooks.pop(int(match[1]))
            return httpx.Response(204)
        if rest == "/deployments":
            names = [e["name"] for e in project.environments]
            if body["environment"] not in names:
                project.environments.append({"id": 30 + len(names), "name": body["environment"]})
            [place] = [e for e in project.environments if e["name"] == body["environment"]]
            project.deployments.append(body)
            made = {"id": len(project.deployments), "environment": place}
            return httpx.Response(201, json=made)
        if match := re.fullmatch(r"/deployments/(\d+)", rest):
            project.deployments[int(match[1]) - 1] |= body
            return httpx.Response(200, json={"id": int(match[1])})
        match = re.fullmatch(r"/environments/(\d+)(/stop)?", rest)
        assert match, rest
        [place] = [e for e in project.environments if e["id"] == int(match[1])]
        place |= {"state": "stopped"} if match[2] else body
        return httpx.Response(200, json=place)


def parse_qsl(request: httpx.Request) -> list[tuple[str, str]]:
    return [(k, v[0]) for k, v in parse_qs(request.content.decode()).items()]


def push_of(project: FakeProject, branch: str, shas: list[str]) -> dict[str, Any]:
    return {
        "object_kind": "push",
        "ref": f"refs/heads/{branch}",
        "after": shas[-1] if shas else "0" * 40,
        "project": {"id": project.number},
        "commits": [
            {
                "id": sha,
                "message": f"commit {sha[:7]}",
                "timestamp": "2026-10-20T10:00:00+00:00",
                "author": {"name": "Dev", "email": "dev@example.com"},
            }
            for sha in shas
        ],
    }
