"""GitLab's REST API as a host of code (ADR-083): gitlab.com, or the installation in GITLAB_URL.
There is no app that is installed on a repository, as at GitHub. CloudPilot acts with the account
somebody connected, so it sees what that person sees and nothing else; without a connection it
reads public projects only. Tokens come from the caller and are never kept or logged here."""

from __future__ import annotations

import tarfile
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import httpx

from app.core.errors import (
    BadRequest,
    HostRateLimited,
    HostUnauthorized,
    NotFound,
    RepositoryNotFound,
    RepositoryTooLarge,
    UpstreamError,
)
from app.integrations.code import (
    BranchInfo,
    CheckInfo,
    CommitInfo,
    May,
    PullRequestInfo,
    RepoInfo,
    Tree,
    TreeEntry,
)

DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
MAX_BRANCH_PAGES = 3
MAX_TREE_PAGES = 30  # only to find the commits of submodules
READS_CODE, WRITES_CODE = 20, 30  # Reporter, Developer
_WAITS = ("created", "waiting_for_resource", "preparing", "pending", "running")
_STATES: dict[str, Literal["pending", "passed"]] = {
    **dict.fromkeys(_WAITS, "pending"),
    "success": "passed",
    "skipped": "passed",
}
# what CloudPilot says about a deployment, in GitLab's words
_DEPLOYMENT = {"success": "success", "failure": "failed", "error": "failed"}


def _sha(value: str) -> str:
    if len(value) != 40 or any(c not in "0123456789abcdef" for c in value):
        raise BadRequest("A full 40-character commit SHA is required.")
    return value


def _when(value: object) -> datetime:
    return datetime.fromisoformat(str(value)).astimezone(UTC) if value else datetime.now(UTC)


def _commit(raw: dict[str, Any]) -> CommitInfo:
    return CommitInfo(
        sha=str(raw["id"]).lower(),
        message=str(raw.get("message") or "")[:4000],
        author_name=raw.get("author_name") or None,
        committed_at=_when(raw.get("committed_date") or raw.get("created_at")),
    )


class GitLabClient:
    """One person's view of GitLab, or everybody's when there is no token."""

    def __init__(
        self,
        *,
        url: str,
        token: Callable[[], str] | None = None,
        writes: bool = False,
        max_archive: int = 250_000_000,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = url.rstrip("/")
        self._token = token
        self._writes = writes  # the person allowed CloudPilot to write back
        self._max_archive = max_archive
        self._sleep = sleep
        self._http = httpx.Client(
            transport=transport,
            timeout=DEFAULT_TIMEOUT,
            headers={"User-Agent": "CloudPilot"},
            follow_redirects=False,  # a token goes to this address and nowhere else
        )

    # ───────────────────────── transport ─────────────────────────
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token()}"} if self._token else {}

    def _send(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        why = "unknown"
        for attempt in range(3):
            try:
                answer = self._http.request(
                    method,
                    f"{self._url}/api/v4{path}",
                    params=params,
                    json=json,
                    headers=self._headers(),
                )
            except httpx.TransportError as exc:
                why = type(exc).__name__
            else:
                if answer.status_code < 500:
                    return answer
                why = f"HTTP {answer.status_code}"
            self._sleep(0.25 * (2**attempt))
        raise UpstreamError(
            "GitLab is not reachable right now. Try again later.", details={"reason": why}
        )

    def _check(self, answer: httpx.Response, project: str) -> httpx.Response:
        status = answer.status_code
        if status < 300:
            return answer
        if status == 429:
            raise HostRateLimited("GitLab asks us to wait. Try again in a minute.")
        if status == 401:
            raise HostUnauthorized("GitLab no longer accepts this connection. Connect it again.")
        if status in {301, 302, 307, 308}:
            raise RepositoryNotFound(f"{project} moved. Connect it with its new address.")
        if status in {403, 404}:
            raise not_found(project)
        if status == 400:
            raise NotFound(f"Commit or branch not found in {project}.")
        raise UpstreamError(f"GitLab returned HTTP {status}.")

    def _get(self, owner: str, name: str, path: str = "", **params: Any) -> httpx.Response:
        project = f"{owner}/{name}"
        address = f"/projects/{quote(project, safe='')}{path}"
        return self._check(self._send("GET", address, params=params), project)

    def _write(
        self, method: str, owner: str, name: str, path: str, body: dict[str, Any]
    ) -> dict[str, Any] | None:
        """None when CloudPilot may not write there."""
        if not self._writes:
            return None
        address = f"/projects/{quote(f'{owner}/{name}', safe='')}{path}"
        answer = self._send(method, address, json=body)
        if answer.status_code >= 300:
            return None
        return dict(answer.json()) if answer.content else {}

    # ───────────────────────── who and what ─────────────────────────
    def me(self) -> dict[str, Any]:
        return dict(self._check(self._send("GET", "/user"), "your account").json())

    def my_projects(self, search: str) -> list[RepoInfo]:
        """Projects this person works on, the ones that changed last first."""
        params = {
            "membership": "true",
            "min_access_level": READS_CODE,
            "archived": "false",
            "order_by": "last_activity_at",
            "per_page": 30,
        } | ({"search": search, "search_namespaces": "true"} if search else {})
        answer = self._check(self._send("GET", "/projects", params=params), "your projects")
        return [self._info(row) for row in answer.json() if row.get("default_branch")]

    def _info(self, row: dict[str, Any]) -> RepoInfo:
        owner, _, name = str(row["path_with_namespace"]).rpartition("/")
        return RepoInfo(
            host_id=str(row["id"]),
            owner=owner,
            name=name,
            html_url=str(row["web_url"]),
            default_branch=row.get("default_branch") or "main",
            # "internal" means everybody who has an account there: not the public
            private=row.get("visibility") != "public",
            size_kb=0,
            access_mode="CONNECTION" if self._token else "ANONYMOUS",
        )

    def permission_of(self, owner: str, name: str) -> May | None:
        """What the person of this connection may do there."""
        rights = self._get(owner, name).json().get("permissions") or {}
        level = max(
            (int((rights.get(kind) or {}).get("access_level") or 0) for kind in rights), default=0
        )
        if level >= WRITES_CODE and self._writes:
            return "WRITE"
        return "READ" if level >= READS_CODE else None

    def get_repository(self, owner: str, name: str) -> RepoInfo:
        return self._info(self._get(owner, name).json())

    # ───────────────────────── branches and commits ─────────────────────────
    def list_branches(self, owner: str, name: str) -> tuple[list[BranchInfo], bool]:
        found: list[BranchInfo] = []
        for page in range(1, MAX_BRANCH_PAGES + 1):
            answer = self._get(owner, name, "/repository/branches", per_page=100, page=page)
            found += [BranchInfo(b["name"], b["commit"]["id"]) for b in answer.json()]
            if not answer.headers.get("x-next-page"):
                return found, False
        return found, True

    def list_commits(self, owner: str, name: str, branch: str, limit: int = 20) -> list[CommitInfo]:
        most = max(1, min(limit, 100))
        answer = self._get(owner, name, "/repository/commits", ref_name=branch, per_page=most)
        return [_commit(raw) for raw in answer.json()]

    def get_commit(self, owner: str, name: str, ref: str) -> CommitInfo:
        path = f"/repository/commits/{quote(ref, safe='')}"
        try:
            return _commit(self._get(owner, name, path).json())
        except RepositoryNotFound:
            raise NotFound(f"Commit or branch not found in {owner}/{name}.") from None

    def on_branch(self, owner: str, name: str, branch: str, sha: str) -> bool:
        """A commit is on a branch when the two have nothing older in common than the commit."""
        try:
            path = "/repository/merge_base"
            answer = self._get(owner, name, path, **{"refs[]": [branch, _sha(sha)]})
        except NotFound:
            return False
        return str((answer.json() or {}).get("id")).lower() == sha

    def open_pull_requests(self, owner: str, name: str) -> list[PullRequestInfo]:
        answer = self._get(
            owner,
            name,
            "/merge_requests",
            state="opened",
            order_by="updated_at",
            sort="desc",
            per_page=100,
        )
        return [
            PullRequestInfo(
                number=int(row["iid"]),
                title=str(row.get("title") or ""),
                author=(row.get("author") or {}).get("username"),
                branch=str(row["source_branch"]),
                head=str(row["sha"]).lower(),
                into=str(row["target_branch"]),
                labels=tuple(str(label) for label in row.get("labels") or []),
                same_repository=row.get("source_project_id") == row.get("target_project_id"),
            )
            for row in answer.json()
            if row.get("sha")  # one without commits has nothing to show
        ]

    # ───────────────────────── files ─────────────────────────
    def get_tree(self, owner: str, name: str, sha: str) -> Tree:
        """GitLab lists files without their sizes, which decide what is worth reading. So the list
        comes from the archive, which is one request instead of one for each hundred files."""
        with tempfile.NamedTemporaryFile(suffix=".tar.gz") as packed:
            self.download_archive(owner, name, sha, Path(packed.name), self._max_archive)
            with tarfile.open(packed.name, mode="r|gz") as archive:
                entries = [
                    TreeEntry(path=member.name.split("/", 1)[1], size=member.size, sha="")
                    for member in archive
                    if member.isreg() and "/" in member.name
                ]
        listed = any(entry.path == ".gitmodules" for entry in entries)
        return Tree(entries, False, self._submodules(owner, name, sha) if listed else {})

    def _submodules(self, owner: str, name: str, sha: str) -> dict[str, str]:
        found: dict[str, str] = {}
        for page in range(1, MAX_TREE_PAGES + 1):
            answer = self._get(
                owner, name, "/repository/tree", ref=sha, recursive="true", per_page=100, page=page
            )
            found |= {e["path"]: e["id"] for e in answer.json() if e["type"] == "commit"}
            if not answer.headers.get("x-next-page"):
                break
        return found

    def _save(self, path: str, params: dict[str, Any], most: int, project: str) -> list[bytes]:
        chunks: list[bytes] = []
        total = 0
        with self._http.stream(
            "GET", f"{self._url}/api/v4{path}", params=params, headers=self._headers()
        ) as answer:
            if answer.status_code >= 300:
                answer.read()
                self._check(answer, project)
            for chunk in answer.iter_bytes():
                total += len(chunk)
                if total > most:
                    raise RepositoryTooLarge(f"{project} has more than {most:,} bytes here.")
                chunks.append(chunk)
        return chunks

    def read_file(self, owner: str, name: str, sha: str, path: str, max_bytes: int) -> bytes:
        if path.startswith("/") or ".." in path.split("/"):
            raise BadRequest("Invalid file reference.")
        project = f"{owner}/{name}"
        file = quote(path, safe="")
        address = f"/projects/{quote(project, safe='')}/repository/files/{file}/raw"
        return b"".join(self._save(address, {"ref": _sha(sha)}, max_bytes, project))

    def download_archive(
        self,
        owner: str,
        name: str,
        sha: str,
        destination: Path,
        max_bytes: int,
        *,
        public_only: bool = False,
    ) -> int:
        project = f"{owner}/{name}"
        address = f"/projects/{quote(project, safe='')}/repository/archive.tar.gz"
        total = 0
        with (
            self._http.stream(
                "GET",
                f"{self._url}/api/v4{address}",
                params={"sha": _sha(sha)},
                headers={} if public_only else self._headers(),
            ) as answer,
            destination.open("wb") as out,
        ):
            if answer.status_code >= 300:
                answer.read()
                self._check(answer, project)
            for chunk in answer.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise RepositoryTooLarge(
                        f"The repository is larger than {max_bytes // 1_000_000} MB."
                    )
                out.write(chunk)
        return total

    # ───────────────────────── checks and deployments ─────────────────────────
    def checks(self, owner: str, name: str, sha: str) -> list[CheckInfo]:
        """The jobs of the commit's pipelines, the last try of each, and statuses of other tools.
        A job that may fail or waits for somebody to start it stops nothing."""
        path = f"/repository/commits/{_sha(sha)}/statuses"
        found: dict[str, Literal["pending", "passed", "failed"]] = {}
        for row in self._get(owner, name, path, per_page=100).json():
            state = str(row.get("status"))
            if state == "manual" or (row.get("allow_failure") and state in {"failed", "canceled"}):
                continue
            found[str(row["name"])] = _STATES.get(state, "failed")
        return [CheckInfo(check, found[check]) for check in sorted(found)]

    def open_deployment(
        self,
        owner: str,
        name: str,
        sha: str,
        *,
        branch: str,
        environment: str,
        production: bool,
        temporary: bool = False,
    ) -> str | None:
        made = self._write(
            "POST",
            owner,
            name,
            "/deployments",
            {
                "environment": environment,
                "sha": sha,
                "ref": branch,
                "tag": False,
                "status": "running",
            },
        )
        place = (made or {}).get("environment") or {}
        return f"{made['id']}/{place['id']}" if made and "id" in place else None

    def set_deployment_state(
        self,
        owner: str,
        name: str,
        deployment_id: str,
        *,
        state: str,
        description: str,
        log_url: str,
        url: str | None,
    ) -> bool:
        """GitLab shows the address of the environment on the merge request."""
        deployment, _, environment = deployment_id.partition("/")
        if state == "inactive":
            stop = f"/environments/{environment}/stop"
            return self._write("POST", owner, name, stop, {}) is not None
        if url:
            place = f"/environments/{environment}"
            self._write("PUT", owner, name, place, {"external_url": url})
        if state not in _DEPLOYMENT:
            return True  # it is "running" there since it was opened
        path = f"/deployments/{deployment}"
        return self._write("PUT", owner, name, path, {"status": _DEPLOYMENT[state]}) is not None

    # ───────────────────────── hearing of pushes ─────────────────────────
    def add_hook(self, owner: str, name: str, *, address: str, secret: str) -> str | None:
        """GitLab tells this address about pushes and merge requests. None: this person may not
        make one (it takes a maintainer), so CloudPilot looks by itself now and then."""
        made = self._write(
            "POST",
            owner,
            name,
            "/hooks",
            {
                "url": address,
                "token": secret,
                "push_events": True,
                "merge_requests_events": True,
                "enable_ssl_verification": True,
            },
        )
        return str(made["id"]) if made and "id" in made else None

    def remove_hook(self, owner: str, name: str, hook_id: str) -> None:
        self._write("DELETE", owner, name, f"/hooks/{hook_id}", {})


def not_found(project: str) -> RepositoryNotFound:
    return RepositoryNotFound(
        f"{project} was not found at GitLab, or you may not read it. For a private project, "
        "connect GitLab with an account that can read its code."
    )
