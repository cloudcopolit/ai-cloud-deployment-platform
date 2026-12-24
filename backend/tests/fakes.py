"""Test doubles. No test talks to the network: GitHub is an in-memory fake behind
httpx.MockTransport, so the real GitHubClient code (auth, paging, errors) still runs."""

from __future__ import annotations

import hashlib
import io
import json
import re
import tarfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx

from app.integrations.github_app import GitHubClient

API = "https://api.github.test"
RAW = "https://raw.github.test"


def sha_of(text: str) -> str:
    return hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest()


def tar_gz(files: dict[str, str], folder: str) -> bytes:
    """An archive like GitHub's: everything below one folder."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, text in files.items():
            member = tarfile.TarInfo(f"{folder}/{path}")
            member.size = len(text.encode())
            archive.addfile(member, io.BytesIO(text.encode()))
    return buffer.getvalue()


@dataclass
class FakeRepo:
    owner: str
    name: str
    github_id: int
    default_branch: str = "main"
    private: bool = False
    # branch -> list of commit dicts, newest first
    commits: dict[str, list[dict]] = field(default_factory=dict)
    # sha -> {path: content}
    files: dict[str, dict[str, str]] = field(default_factory=dict)
    submodules: dict[str, str] = field(default_factory=dict)  # path -> commit
    # the repository's own checks: name -> (status, conclusion) and context -> state
    check_runs: dict[str, tuple[str, str | None]] = field(default_factory=dict)
    statuses: dict[str, str] = field(default_factory=dict)
    app_installed: bool = False
    app_may_write: bool = True
    people: dict[str, tuple[int, str]] = field(default_factory=dict)  # login -> id, permission
    pulls: list[dict] = field(default_factory=list)  # open ones, the newest first
    deployments: list[dict] = field(default_factory=list)
    deployment_states: list[dict] = field(default_factory=list)
    proposed: dict[str, dict] = field(
        default_factory=dict
    )  # what a pull request of ours is made of

    def open_pull(
        self, number: int, branch: str, *, into: str = "main", labels: tuple[str, ...] = (), **more
    ) -> dict:
        """Or bring one that is open up to date with its branch."""
        self.pulls = [pull for pull in self.pulls if pull["number"] != number]
        pull = {
            "number": number,
            "title": more.get("title", f"Change {number}"),
            "user": {"login": "sara"},
            "head": {
                "ref": branch,
                "sha": self.commits[branch][0]["sha"],
                "repo": more.get("head_repo", {"id": self.github_id}),
            },
            "base": {"ref": into, "repo": {"id": self.github_id}},
            "labels": [{"name": name} for name in labels],
        }
        self.pulls.insert(0, pull)
        return pull

    def add_commit(self, branch: str, message: str, files: dict[str, str] | None = None) -> str:
        history = self.commits.setdefault(branch, [])
        sha = sha_of(f"{self.owner}/{self.name}/{branch}/{len(history)}/{message}")
        when = datetime(2026, 10, 1, tzinfo=UTC) + timedelta(hours=len(history))
        history.insert(
            0,
            {
                "sha": sha,
                "commit": {
                    "message": message,
                    "author": {"name": "Dev", "email": "dev@example.com", "date": when.isoformat()},
                    "committer": {"date": when.isoformat().replace("+00:00", "Z")},
                },
            },
        )
        parent = history[1]["sha"] if len(history) > 1 else None
        self.files[sha] = {**(self.files.get(parent, {}) if parent else {}), **(files or {})}
        return sha


class FakeGitHub:
    """Serves the subset of the GitHub REST API and raw host that GitHubClient uses."""

    def __init__(self) -> None:
        self.repos: dict[str, FakeRepo] = {}
        self.requests: list[httpx.Request] = []
        self.rate_limited = False
        self.may_propose = True  # the App's own rights, not those in one repository
        self.fail_with: int | None = None
        self.raw_delay = 0.0  # seconds per file read, to simulate a slow repository

    def add_repo(self, owner: str, name: str, **kwargs) -> FakeRepo:
        repo = FakeRepo(owner=owner, name=name, github_id=100_000 + len(self.repos), **kwargs)
        self.repos[f"{owner}/{name}".lower()] = repo
        return repo

    def client(self, **kwargs) -> GitHubClient:
        return GitHubClient(
            api_url=API,
            raw_url=RAW,
            transport=httpx.MockTransport(self.handle),
            sleep=lambda _: None,
            **kwargs,
        )

    # ───────────────────────── routing ─────────────────────────
    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_with:
            return httpx.Response(self.fail_with)
        if self.rate_limited:
            return httpx.Response(
                403,
                headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1893456000"},
                json={"message": "API rate limit exceeded"},
            )
        url = urlsplit(str(request.url))
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if f"{url.scheme}://{url.netloc}" == RAW:
            if self.raw_delay:
                time.sleep(self.raw_delay)
            return self._raw(url.path)
        path = url.path
        if path == "/rate_limit":
            return httpx.Response(200, json={"resources": {"core": {"limit": 60, "remaining": 57}}})
        if path == "/app":
            write = {"contents": "write", "pull_requests": "write"}
            read = {"contents": "read", "pull_requests": "read"}
            return httpx.Response(200, json={"permissions": write if self.may_propose else read})
        if path == "/app/installations":
            return httpx.Response(200, json=[])
        if re.fullmatch(r"/app/installations/\d+/access_tokens", path):
            return httpx.Response(
                201, json={"token": "ghs_fake", "expires_at": "2099-01-01T00:00:00Z"}
            )
        match = re.match(r"^/repos/([^/]+)/([^/]+)(/.*)?$", path)
        if not match:
            return httpx.Response(404, json={"message": "Not Found"})
        repo = self.repos.get(f"{match.group(1)}/{match.group(2)}".lower())
        if repo is None:
            return httpx.Response(404, json={"message": "Not Found"})
        rest = match.group(3) or ""
        if repo.private and "authorization" not in request.headers:
            return httpx.Response(404, json={"message": "Not Found"})
        if request.method == "POST":
            return self._write(repo, rest, json.loads(request.content))
        return self._repo_route(repo, rest, query)

    def _write(self, repo: FakeRepo, rest: str, body: dict) -> httpx.Response:
        if not repo.app_may_write:
            return httpx.Response(403, json={"message": "Resource not accessible by integration"})
        if rest == "/deployments":
            repo.deployments.append(body)
            return httpx.Response(201, json={"id": len(repo.deployments)})
        if rest in {"/git/trees", "/git/commits", "/git/refs", "/pulls"}:
            repo.proposed[rest] = body
            made = {"sha": sha_of(rest), "html_url": f"https://github.com/{repo.name}/pull/1"}
            return httpx.Response(201, json=made)
        assert re.fullmatch(r"/deployments/\d+/statuses", rest)
        repo.deployment_states.append(body)
        return httpx.Response(201, json={"id": 1})

    def _repo_route(self, repo: FakeRepo, rest: str, query: dict[str, str]) -> httpx.Response:
        if rest == "":
            return httpx.Response(
                200,
                json={
                    "id": repo.github_id,
                    "name": repo.name,
                    "owner": {"login": repo.owner},
                    "html_url": f"https://github.com/{repo.owner}/{repo.name}",
                    "default_branch": repo.default_branch,
                    "private": repo.private,
                    "size": 120,
                },
            )
        if asked := re.fullmatch(r"/collaborators/([^/]+)/permission", rest):
            person = repo.people.get(asked[1])
            if person is None:
                return httpx.Response(404, json={"message": "Not Found"})
            user = {"login": asked[1], "id": person[0]}
            return httpx.Response(200, json={"permission": person[1], "user": user})
        if rest == "/installation":
            if repo.app_installed:
                return httpx.Response(200, json={"id": 7})
            return httpx.Response(404, json={"message": "Not Found"})
        if re.fullmatch(r"/commits/[0-9a-f]{40}/check-runs", rest):
            runs = [
                {"name": name, "status": status, "conclusion": conclusion}
                for name, (status, conclusion) in repo.check_runs.items()
            ]
            return httpx.Response(200, json={"check_runs": runs})
        if re.fullmatch(r"/commits/[0-9a-f]{40}/status", rest):
            states = [{"context": c, "state": s} for c, s in repo.statuses.items()]
            return httpx.Response(200, json={"statuses": states})
        if rest == "/branches":
            page = int(query.get("page", "1"))
            names = sorted(repo.commits)
            chunk = names[(page - 1) * 100 : page * 100]
            more = len(names) > page * 100
            headers = {"link": f'<{API}/x?page={page + 1}>; rel="next"'} if more else {}
            body = [{"name": n, "commit": {"sha": repo.commits[n][0]["sha"]}} for n in chunk]
            return httpx.Response(200, json=body, headers=headers)
        if rest == "/pulls":
            return httpx.Response(200, json=repo.pulls)
        if rest == "/commits":
            branch = query.get("sha", repo.default_branch)
            if branch not in repo.commits:
                return httpx.Response(404, json={"message": "No commit found"})
            limit = int(query.get("per_page", "30"))
            return httpx.Response(200, json=repo.commits[branch][:limit])
        commit_match = re.match(r"^/commits/([0-9a-f]{40})$", rest)
        if commit_match:
            for history in repo.commits.values():
                for c in history:
                    if c["sha"] == commit_match.group(1):
                        return httpx.Response(200, json=c)
            return httpx.Response(422, json={"message": "No commit found for SHA"})
        compare = re.match(r"^/compare/(.+)\.\.\.([0-9a-f]{40})$", rest)
        if compare:
            shas = [c["sha"] for c in repo.commits.get(compare.group(1), [])]
            status = "behind" if compare.group(2) in shas else "diverged"
            return httpx.Response(200, json={"status": status})
        contents_match = re.match(r"^/contents/(.+)$", rest)
        if contents_match:
            content = repo.files.get(query.get("ref", ""), {}).get(contents_match.group(1))
            if content is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, content=content.encode())
        archive_match = re.match(r"^/tarball/([0-9a-f]{40})$", rest)
        if archive_match:
            files = repo.files.get(archive_match.group(1))
            if files is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, content=tar_gz(files, f"{repo.owner}-{repo.name}-x"))
        tree_match = re.match(r"^/git/trees/([0-9a-f]{40})$", rest)
        if tree_match:
            files = repo.files.get(tree_match.group(1))
            if files is None:
                return httpx.Response(404, json={"message": "Not Found"})
            tree = [
                {
                    "path": p,
                    "mode": "100644",
                    "type": "blob",
                    "sha": sha_of(c),
                    "size": len(c.encode()),
                }
                for p, c in sorted(files.items())
            ] + [
                {"path": p, "mode": "160000", "type": "commit", "sha": commit}
                for p, commit in repo.submodules.items()
            ]
            return httpx.Response(200, json={"tree": tree, "truncated": False})
        return httpx.Response(404, json={"message": "Not Found"})

    def _raw(self, path: str) -> httpx.Response:
        parts = path.lstrip("/").split("/", 3)
        if len(parts) < 4:
            return httpx.Response(404)
        owner, name, sha, file_path = parts
        repo = self.repos.get(f"{owner}/{name}".lower())
        content = repo.files.get(sha, {}).get(file_path) if repo else None
        if content is None:
            return httpx.Response(404)
        return httpx.Response(200, content=content.encode())


def push_payload(repo: FakeRepo, branch: str, shas: list[str]) -> bytes:
    commits = [
        {
            "id": sha,
            "message": f"commit {sha[:7]}",
            "timestamp": "2026-10-20T10:00:00+00:00",
            "author": {"name": "Dev", "email": "dev@example.com"},
        }
        for sha in shas
    ]
    return json.dumps(
        {
            "ref": f"refs/heads/{branch}",
            "after": shas[-1] if shas else "0" * 40,
            "repository": {"id": repo.github_id, "private": repo.private},
            "commits": commits,
        }
    ).encode()
