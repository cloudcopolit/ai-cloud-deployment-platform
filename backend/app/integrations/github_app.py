"""GitHub REST client for repository access (ADR-004, ADR-021).

Signing in uses the OAuth App in `github.py` (identity only). Reading repositories uses this
client. Credentials are resolved per repository, most privileged first:

1. GitHub App installation token: private and public repositories the App is installed on. Only
   through ``with_app``: the App opens every repository that somebody installed it on, so whoever
   asks for one has to show first that they may read it (ADR-082).
2. ``GITHUB_TOKEN``: a personal/fine-grained token, public repositories, 5000 requests/hour.
3. The App at home (``GITHUB_APP_HOME``): a token for one public repository of ours, which may
   also read what is public anywhere, 5000 requests/hour. It sees nothing that anybody could not
   see, so it counts as anonymous.
4. Anonymous: public repositories only, 60 requests/hour.

Tokens live in memory only, are never logged, and never leave this module. File contents of
public repositories are read from the raw content host, which does not use the API quota.
Nothing here executes repository content.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import jwt

from app.core.config import settings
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
    AccessMode,
    BranchInfo,
    CheckInfo,
    CommitInfo,
    May,
    PullRequestInfo,
    RepoInfo,
    Tree,
    TreeEntry,
)

_NAME = r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9_])?"
_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?"
_URL_PATTERNS = (
    re.compile(rf"^https?://(?:www\.)?github\.com/(?P<owner>{_OWNER})/(?P<name>{_NAME})$"),
    re.compile(rf"^git@github\.com:(?P<owner>{_OWNER})/(?P<name>{_NAME})$"),
    re.compile(rf"^(?P<owner>{_OWNER})/(?P<name>{_NAME})$"),
)
_SHA = re.compile(r"^[0-9a-f]{40}$")

MAX_BRANCH_PAGES = 3  # 300 branches is plenty for a picker; more are reported as truncated
HOME = "@home"  # no name of a repository looks like this
CLOSED = "@closed/"  # in front of an owner who turns our token away
CLOSED_TTL = 3600
NOT_INSTALLED_TTL = 300  # seconds before re-checking whether the App was installed on a repo
DEFAULT_TIMEOUT = httpx.Timeout(15.0, connect=5.0)


@dataclass(frozen=True)
class AccessStatus:
    """What this deployment can reach. Safe to show: contains no secrets."""

    app_configured: bool
    app_installations: int | None
    # installations that grant the App any repository permission; one with none reads nothing
    app_installations_usable: int | None
    token_configured: bool
    rate_limit_remaining: int | None
    rate_limit_limit: int | None
    mode_for_public_repos: AccessMode


def parse_repository_url(value: str) -> tuple[str, str]:
    """Accept https://github.com/o/r(.git), git@github.com:o/r.git or o/r. Raises BadRequest."""
    candidate = value.strip().rstrip("/").removesuffix(".git")
    for pattern in _URL_PATTERNS:
        match = pattern.match(candidate)
        if match and match.group("name") not in {"", ".", ".."}:
            return match.group("owner"), match.group("name")
    raise BadRequest(
        "Not a GitHub repository URL. Use https://github.com/<owner>/<repository>.",
        details={"field": "url"},
    )


def verify_webhook_signature(secret: str, body: bytes, signature_header: str | None) -> bool:
    """Constant-time check of ``X-Hub-Signature-256`` (``sha256=<hex>``)."""
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.removeprefix("sha256="))


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


class GitHubClient:
    """Thin, synchronous GitHub client. Returns DTOs, raises domain errors, holds no state
    except short-lived installation tokens cached in memory."""

    def __init__(
        self,
        *,
        api_url: str,
        raw_url: str,
        token: str | None = None,
        app_id: str | None = None,
        app_private_key: str | None = None,
        home: str | None = None,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        mirror: GitHubClient | None = None,
        mirror_owner: str | None = None,
    ) -> None:
        # dev only: one owner's repositories are served by a local mirror (see get_github_client)
        self._mirror = mirror if mirror_owner else None
        self._mirror_owner = (mirror_owner or "").lower()
        self._api_url = api_url.rstrip("/")
        self._raw_url = raw_url.rstrip("/")
        self._token = token or None
        self._app_id = app_id or None
        self._app_key = app_private_key or None
        self._home = home or None
        self._clock = clock
        self._sleep = sleep
        self._http = httpx.Client(
            transport=transport,
            timeout=DEFAULT_TIMEOUT,
            headers={"User-Agent": "CloudPilot", "X-GitHub-Api-Version": "2022-11-28"},
            follow_redirects=False,
        )
        self._lock = threading.Lock()
        self._installation_tokens: dict[str, tuple[str, float]] = {}
        self._may: May | None = None

    def close(self) -> None:
        self._http.close()
        if self._mirror is not None:
            self._mirror.close()

    def _route(self, owner: str) -> GitHubClient | None:
        return (
            self._mirror
            if self._mirror is not None and owner.lower() == self._mirror_owner
            else None
        )

    # ───────────────────────── credentials ─────────────────────────
    def with_app(self, may: May | None) -> GitHubClient:
        """This client for a repository in which somebody showed that they may read, or write.
        Without that it reads what everybody can read."""
        client = copy.copy(self)  # the same connections and the same short-lived tokens
        client._may = may
        return client

    def permission_of(
        self, owner: str, name: str, *, login: str | None, github_id: str
    ) -> May | None:
        """What a person may do in a repository on which the App is installed. Asked with the App's
        own key, which is allowed to know. The number has to fit as well: names change hands."""
        installation = self._installation_token(owner, name)
        if installation is None or not login:
            return None
        response = self._send(
            "GET",
            f"/repos/{owner}/{name}/collaborators/{quote(login, safe='')}/permission",
            headers={"Authorization": f"Bearer {installation}"},
        )
        if response.status_code in {403, 404}:
            return None
        self._raise_for_status(response, owner, name)
        data = response.json()
        if str((data.get("user") or {}).get("id")) != github_id:
            return None
        found: dict[str, May] = {"admin": "WRITE", "write": "WRITE", "read": "READ"}
        return found.get(str(data.get("permission")))

    @property
    def app_configured(self) -> bool:
        return bool(self._app_id and self._app_key)

    def _app_jwt(self) -> str:
        now = int(self._clock())
        payload = {"iat": now - 60, "exp": now + 540, "iss": self._app_id}
        return jwt.encode(payload, self._app_key or "", algorithm="RS256")

    def connect_webhook(self, url: str, secret: str) -> tuple[int, int]:
        """Have GitHub sign what it sends with our secret, and send it here. Only the App itself may
        do this, so the secret goes from our own store to GitHub and nobody types it. Returns how
        many of the newest deliveries GitHub knows arrived, and of how many."""
        headers = {"Authorization": f"Bearer {self._app_jwt()}"}
        config = {"url": url, "content_type": "json", "insecure_ssl": "0", "secret": secret}
        answer = self._send("PATCH", "/app/hook/config", headers=headers, json=config)
        if answer.status_code != 200:
            raise UpstreamError(f"GitHub returned HTTP {answer.status_code} for the webhook.")
        sent = self._send("GET", "/app/hook/deliveries?per_page=20", headers=headers)
        if sent.status_code != 200:
            return 0, 0
        codes = [int(item.get("status_code") or 0) for item in sent.json()]
        return sum(200 <= code < 300 for code in codes), len(codes)

    def _installation_token(self, owner: str, name: str) -> str | None:
        """Installation token for this repository, or None when the App is not installed on it."""
        if not self.app_configured:
            return None
        key = f"{owner}/{name}".lower()
        with self._lock:
            cached = self._installation_tokens.get(key)
            if cached and cached[1] - 60 > self._clock():
                return cached[0] or None  # "" = known not installed (negative cache)
        app_headers = {"Authorization": f"Bearer {self._app_jwt()}"}
        lookup = self._send("GET", f"/repos/{owner}/{name}/installation", headers=app_headers)
        if lookup.status_code == 404:
            with self._lock:
                self._installation_tokens[key] = ("", self._clock() + NOT_INSTALLED_TTL)
            return None
        self._raise_for_status(lookup, owner, name)
        installation_id = lookup.json()["id"]
        minted = self._send(
            "POST", f"/app/installations/{installation_id}/access_tokens", headers=app_headers
        )
        self._raise_for_status(minted, owner, name)
        data = minted.json()
        expires = _parse_time(data["expires_at"]).timestamp()
        with self._lock:
            self._installation_tokens[key] = (data["token"], expires)
        return str(data["token"])

    def _auth(self, owner: str, name: str) -> tuple[AccessMode, dict[str, str]]:
        installation = self._installation_token(owner, name) if self._may else None
        if installation:
            return "GITHUB_APP", {"Authorization": f"Bearer {installation}"}
        if self._token:
            return "TOKEN", {"Authorization": f"Bearer {self._token}"}
        home = None if self._is_closed_to_us(owner) else self._home_token()
        return "ANONYMOUS", {"Authorization": f"Bearer {home}"} if home else {}

    def _is_closed_to_us(self, owner: str) -> bool:
        with self._lock:
            return (
                self._installation_tokens.get(f"{CLOSED}{owner}".lower(), ("", 0.0))[1]
                > self._clock()
            )

    def _refused(self, mode: AccessMode, auth: dict[str, str], answer: httpx.Response) -> bool:
        """Some organizations let only listed addresses in, and turn away every token from
        elsewhere, also for what everybody may read. Asked without one, GitHub answers."""
        limited = answer.headers.get("x-ratelimit-remaining") == "0"
        return (
            mode == "ANONYMOUS" and bool(auth) and answer.status_code in {401, 403} and not limited
        )

    def _ask_without_us(self, owner: str) -> None:
        with self._lock:
            until = self._clock() + CLOSED_TTL
            self._installation_tokens[f"{CLOSED}{owner}".lower()] = ("", until)

    def _home_token(self) -> str | None:
        """Without it public repositories can still be read, so no failure here is one there."""
        if not (self.app_configured and self._home):
            return None
        with self._lock:
            token, until = self._installation_tokens.get(HOME, ("", 0.0))
        if until - 60 > self._clock():
            return token or None
        app_headers = {"Authorization": f"Bearer {self._app_jwt()}"}
        token, until = "", self._clock() + NOT_INSTALLED_TTL
        try:
            found = self._send("GET", f"/repos/{self._home}/installation", headers=app_headers)
            if found.status_code == 200:
                made = self._send(
                    "POST",
                    f"/app/installations/{found.json()['id']}/access_tokens",
                    headers=app_headers,
                    # never what else the App may see at home: private repositories are there too
                    json={
                        "repositories": [self._home.partition("/")[2]],
                        "permissions": {"metadata": "read", "contents": "read"},
                    },
                )
                if made.status_code == 201:
                    token = str(made.json()["token"])
                    until = _parse_time(made.json()["expires_at"]).timestamp()
        except UpstreamError:
            pass
        with self._lock:
            self._installation_tokens[HOME] = (token, until)
        return token or None

    # ───────────────────────── transport ─────────────────────────
    def _send(
        self,
        method: str,
        path_or_url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        url = path_or_url if path_or_url.startswith("http") else f"{self._api_url}{path_or_url}"
        merged = {"Accept": "application/vnd.github+json", **(headers or {})}
        last_error: Exception | None = None
        redirects = 0
        attempt = 0
        while attempt < 3:
            try:
                response = self._http.request(method, url, headers=merged, params=params, json=json)
            except httpx.TransportError as exc:  # network trouble: retry with back-off
                last_error = exc
            else:
                if response.status_code in {301, 302, 307, 308} and redirects < 3:
                    # Renamed/transferred repositories redirect. Follow only on the same host,
                    # so credentials are never sent anywhere else.
                    target = response.next_request.url if response.next_request else None
                    if target is None or target.host != httpx.URL(url).host:
                        raise UpstreamError("GitHub redirected to an unexpected host.")
                    url, params, redirects = str(target), None, redirects + 1
                    continue
                if response.status_code < 500:
                    return response
                last_error = UpstreamError(f"GitHub returned HTTP {response.status_code}.")
            self._sleep(0.25 * (2**attempt))
            attempt += 1
        raise UpstreamError(
            "GitHub is not reachable right now. Try again later.",
            details={"reason": type(last_error).__name__ if last_error else "unknown"},
        )

    def _raise_for_status(self, response: httpx.Response, owner: str, name: str) -> None:
        status = response.status_code
        if status < 400:
            return
        remaining = response.headers.get("x-ratelimit-remaining")
        if status == 429 or (status == 403 and remaining == "0"):
            reset = response.headers.get("x-ratelimit-reset")
            reset_at = (
                datetime.fromtimestamp(int(reset), UTC).isoformat()
                if reset and reset.isdigit()
                else None
            )
            raise HostRateLimited(
                "GitHub API rate limit reached. Add GITHUB_TOKEN or install the CloudPilot "
                "GitHub App for a higher limit.",
                details={"reset_at": reset_at},
            )
        if status == 404:
            raise RepositoryNotFound(
                f"Repository {owner}/{name} was not found, or you may not read it. For a private "
                "one, install the CloudPilot GitHub App on it and sign in with a GitHub account "
                "that can read it.",
            )
        if status == 403 and "IP allow list" in response.text:
            raise HostUnauthorized(
                f"{owner} lets only listed addresses in on GitHub. One of its owners has to allow "
                "installed GitHub Apps there, or put CloudPilot's address on the list."
            )
        if status in {401, 403}:
            raise HostUnauthorized("GitHub rejected CloudPilot's credentials for this request.")
        if status == 422:  # GitHub's answer for a SHA or ref it does not know
            raise NotFound(f"Commit or branch not found in {owner}/{name}.")
        if status == 409:  # e.g. an empty repository has no commits
            raise BadRequest(f"Repository {owner}/{name} has no commits yet.")
        raise UpstreamError(f"GitHub returned HTTP {status}.")

    def _get_json(
        self, owner: str, name: str, path: str, params: dict[str, Any] | None = None
    ) -> tuple[Any, AccessMode, httpx.Response]:
        mode, auth = self._auth(owner, name)
        response = self._send("GET", path, headers=auth, params=params)
        if self._refused(mode, auth, response):
            self._ask_without_us(owner)
            response = self._send("GET", path, params=params)
        self._raise_for_status(response, owner, name)
        return response.json(), mode, response

    # ───────────────────────── repository API ─────────────────────────
    def get_repository(self, owner: str, name: str) -> RepoInfo:
        if mirror := self._route(owner):
            return mirror.get_repository(owner, name)
        data, mode, _ = self._get_json(owner, name, f"/repos/{owner}/{name}")
        return RepoInfo(
            host_id=str(data["id"]),
            owner=data["owner"]["login"],
            name=data["name"],
            html_url=data["html_url"],
            default_branch=data.get("default_branch") or "main",
            private=bool(data.get("private")),
            size_kb=int(data.get("size") or 0),
            access_mode=mode,
        )

    def list_branches(self, owner: str, name: str) -> tuple[list[BranchInfo], bool]:
        if mirror := self._route(owner):
            return mirror.list_branches(owner, name)
        """Branches (up to 300) and whether the list was cut off."""
        branches: list[BranchInfo] = []
        for page in range(1, MAX_BRANCH_PAGES + 1):
            data, _, response = self._get_json(
                owner, name, f"/repos/{owner}/{name}/branches", {"per_page": 100, "page": page}
            )
            branches.extend(BranchInfo(name=b["name"], head_sha=b["commit"]["sha"]) for b in data)
            if 'rel="next"' not in response.headers.get("link", ""):
                return branches, False
        return branches, True

    def list_commits(self, owner: str, name: str, branch: str, limit: int = 20) -> list[CommitInfo]:
        if mirror := self._route(owner):
            return mirror.list_commits(owner, name, branch, limit)
        data, _, _ = self._get_json(
            owner,
            name,
            f"/repos/{owner}/{name}/commits",
            {"sha": branch, "per_page": max(1, min(limit, 100))},
        )
        return [self._commit_info(c) for c in data]

    def open_pull_requests(self, owner: str, name: str) -> list[PullRequestInfo]:
        """The hundred that changed last, the newest first."""
        if mirror := self._route(owner):
            return mirror.open_pull_requests(owner, name)
        data, _, _ = self._get_json(
            owner,
            name,
            f"/repos/{owner}/{name}/pulls",
            {"state": "open", "sort": "updated", "direction": "desc", "per_page": 100},
        )
        return [
            PullRequestInfo(
                number=int(pull["number"]),
                title=str(pull.get("title") or ""),
                author=(pull.get("user") or {}).get("login"),
                branch=str(pull["head"]["ref"]),
                head=str(pull["head"]["sha"]).lower(),
                into=str(pull["base"]["ref"]),
                labels=tuple(str(label["name"]) for label in pull.get("labels") or []),
                # the repository of a deleted fork is null
                same_repository=(pull["head"].get("repo") or {}).get("id")
                == pull["base"]["repo"]["id"],
            )
            for pull in data
        ]

    def get_commit(self, owner: str, name: str, ref: str) -> CommitInfo:
        if mirror := self._route(owner):
            return mirror.get_commit(owner, name, ref)
        data, _, _ = self._get_json(owner, name, f"/repos/{owner}/{name}/commits/{ref}")
        return self._commit_info(data)

    def on_branch(self, owner: str, name: str, branch: str, sha: str) -> bool:
        """Whether the branch holds this commit. GitHub answers for commits of every fork as if
        they were the repository's own, so a commit somebody names has to be looked for here."""
        if mirror := self._route(owner):
            return mirror.on_branch(owner, name, branch, sha)
        pair = f"{quote(branch, safe='/')}...{sha}"
        data, _, _ = self._get_json(owner, name, f"/repos/{owner}/{name}/compare/{pair}")
        return data["status"] in {"identical", "behind"}

    @staticmethod
    def _commit_info(c: dict[str, Any]) -> CommitInfo:
        commit = c["commit"]
        author = commit.get("author") or {}
        committer = commit.get("committer") or {}
        when = committer.get("date") or author.get("date")
        return CommitInfo(
            sha=c["sha"],
            message=(commit.get("message") or "")[:4000],
            author_name=(author.get("name") or None),
            committed_at=_parse_time(when) if when else datetime.now(UTC),
        )

    def get_tree(self, owner: str, name: str, sha: str) -> Tree:
        if mirror := self._route(owner):
            return mirror.get_tree(owner, name, sha)
        """Recursive file listing at a commit (blobs only; symlinks and submodules skipped)."""
        if not _SHA.match(sha):
            raise BadRequest("A full 40-character commit SHA is required.")
        data, _, _ = self._get_json(
            owner, name, f"/repos/{owner}/{name}/git/trees/{sha}", {"recursive": "1"}
        )
        entries = [
            TreeEntry(path=e["path"], size=int(e.get("size") or 0), sha=e["sha"])
            for e in data.get("tree", [])
            # 100644/100755 are regular files; 120000 = symlink, 160000 = submodule
            if e.get("type") == "blob" and e.get("mode") in {"100644", "100755"}
        ]
        submodules = {e["path"]: e["sha"] for e in data.get("tree", []) if e["type"] == "commit"}
        return Tree(entries, bool(data.get("truncated")), submodules)

    def read_file(self, owner: str, name: str, sha: str, path: str, max_bytes: int) -> bytes:
        if mirror := self._route(owner):
            return mirror.read_file(owner, name, sha, path, max_bytes)
        """File content at a commit, at most ``max_bytes`` (RepositoryTooLarge beyond)."""
        if not _SHA.match(sha) or path.startswith("/") or ".." in path.split("/"):
            raise BadRequest("Invalid file reference.")
        mode, auth = self._auth(owner, name)
        if mode == "GITHUB_APP":
            url = f"{self._api_url}/repos/{owner}/{name}/contents/{path}"
            headers = {**auth, "Accept": "application/vnd.github.raw+json"}
            params: dict[str, Any] | None = {"ref": sha}
        else:  # public content host: no API quota used
            url = f"{self._raw_url}/{owner}/{name}/{sha}/{path}"
            headers, params = {}, None
        with self._http.stream("GET", url, headers=headers, params=params) as response:
            if response.status_code >= 400:
                response.read()
                self._raise_for_status(response, owner, name)
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise RepositoryTooLarge(f"{path} is larger than {max_bytes} bytes.")
                chunks.append(chunk)
        return b"".join(chunks)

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
        """Save the repository at one commit as a .tar.gz. Returns its size. ``public_only`` asks
        without any credential: for a repository that another repository names, because the App
        may be installed on it by somebody else."""
        if mirror := self._route(owner):
            return mirror.download_archive(owner, name, sha, destination, max_bytes)
        if not _SHA.match(sha):
            raise BadRequest("A full 40-character commit SHA is required.")
        mode, auth = ("ANONYMOUS", {}) if public_only else self._auth(owner, name)
        url = f"{self._api_url}/repos/{owner}/{name}/tarball/{sha}"
        # GitHub answers with a redirect to a short-lived address on codeload.github.com, which
        # must not receive our token: httpx drops it when the host changes
        with (
            self._http.stream("GET", url, headers=auth, follow_redirects=True) as response,
            destination.open("wb") as out,
        ):
            if response.status_code >= 400:
                response.read()
                if self._refused(mode, auth, response):
                    self._ask_without_us(owner)
                    return self.download_archive(
                        owner, name, sha, destination, max_bytes, public_only=True
                    )
                self._raise_for_status(response, owner, name)
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise RepositoryTooLarge(
                        f"The repository is larger than {max_bytes // 1_000_000} MB."
                    )
                out.write(chunk)
        return total

    # ───────────────────────── checks and deployments ─────────────────────────
    def checks(self, owner: str, name: str, sha: str) -> list[CheckInfo]:
        """What the repository's own tools say about a commit: check runs (GitHub Actions and
        apps) and commit statuses (older tools). One name, one answer."""
        if mirror := self._route(owner):
            return mirror.checks(owner, name, sha)
        base = f"/repos/{owner}/{name}/commits/{sha}"
        runs, _, _ = self._get_json(
            owner, name, f"{base}/check-runs", {"per_page": 100, "filter": "latest"}
        )
        statuses, _, _ = self._get_json(owner, name, f"{base}/status", {"per_page": 100})
        found = {
            str(run["name"]): (
                "pending"
                if run.get("status") != "completed"
                else "passed"
                if run.get("conclusion") in {"success", "neutral", "skipped"}
                else "failed"
            )
            for run in runs.get("check_runs", [])
        } | {
            str(status["context"]): {"pending": "pending", "success": "passed"}.get(
                status.get("state"), "failed"
            )
            for status in statuses.get("statuses", [])
        }
        return [CheckInfo(name, found[name]) for name in sorted(found)]  # type: ignore[arg-type]

    def _write(self, owner: str, name: str, path: str, body: dict[str, Any]) -> Any:
        """Answer of a write to the repository, or None when CloudPilot may not do it. Only the
        App writes: its owner gave it that right, a token for reading did not. And only where
        somebody who may write connected the repository."""
        installation = self._installation_token(owner, name) if self._may == "WRITE" else None
        if installation is None:
            return None
        response = self._send(
            "POST",
            f"/repos/{owner}/{name}{path}",
            headers={"Authorization": f"Bearer {installation}"},
            json=body,
        )
        return response.json() if response.status_code < 300 else None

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
        """Show a deployment on GitHub's page of the repository. Returns its id there."""
        if mirror := self._route(owner):
            return mirror.open_deployment(
                owner,
                name,
                sha,
                branch=branch,
                environment=environment,
                production=production,
                temporary=temporary,
            )
        made = self._write(
            owner,
            name,
            "/deployments",
            {
                "ref": sha,
                "environment": environment,
                "description": "CloudPilot",
                "auto_merge": False,
                "required_contexts": [],  # CloudPilot looked at the checks itself
                "production_environment": production,
                # GitHub shows it on the pull request, and hides it when it is gone
                "transient_environment": temporary,
            },
        )
        return str(made["id"]) if made and "id" in made else None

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
        if mirror := self._route(owner):
            return mirror.set_deployment_state(
                owner,
                name,
                deployment_id,
                state=state,
                description=description,
                log_url=log_url,
                url=url,
            )
        body = {"state": state, "description": description[:140], "log_url": log_url}
        if url:
            body["environment_url"] = url
        made = self._write(owner, name, f"/deployments/{deployment_id}/statuses", body)
        return made is not None

    # ───────────────────────── pull requests of ours ─────────────────────────
    def may_propose(self) -> bool:
        """Whether the App was given the rights a pull request needs. Its page at GitHub decides
        that, not we."""
        if not self.app_configured or self._may != "WRITE":
            return False
        answer = self._send("GET", "/app", headers={"Authorization": f"Bearer {self._app_jwt()}"})
        rights = answer.json().get("permissions", {}) if answer.status_code == 200 else {}
        return bool({rights.get("contents"), rights.get("pull_requests")} == {"write"})

    def propose(
        self,
        owner: str,
        name: str,
        *,
        sha: str,
        into: str,
        branch: str,
        files: dict[str, str],
        title: str,
        body: str,
    ) -> str | None:
        """Files on a new branch and a pull request for them; nothing that exists is changed until
        a person merges it. Its address, or None when GitHub does not let us."""
        if mirror := self._route(owner):
            return mirror.propose(
                owner,
                name,
                sha=sha,
                into=into,
                branch=branch,
                files=files,
                title=title,
                body=body,
            )
        blobs = [
            {"path": path, "mode": "100644", "type": "blob", "content": content}
            for path, content in files.items()
        ]
        tree = self._write(owner, name, "/git/trees", {"base_tree": sha, "tree": blobs})
        commit = tree and self._write(
            owner,
            name,
            "/git/commits",
            {"message": title, "tree": tree["sha"], "parents": [sha]},
        )
        ref = commit and self._write(
            owner, name, "/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit["sha"]}
        )
        made = ref and self._write(
            owner, name, "/pulls", {"title": title, "head": branch, "base": into, "body": body}
        )
        return str(made["html_url"]) if made else None

    # ───────────────────────── status ─────────────────────────
    def access_status(self) -> AccessStatus:
        installations: int | None = None
        usable: int | None = None
        if self.app_configured:
            response = self._send(
                "GET", "/app/installations", headers={"Authorization": f"Bearer {self._app_jwt()}"}
            )
            if response.status_code == 200:
                rows = response.json()
                installations = len(rows)
                usable = sum(1 for row in rows if row.get("permissions"))
        token = self._token or self._home_token()
        auth = {"Authorization": f"Bearer {token}"} if token else {}
        rate = self._send("GET", "/rate_limit", headers=auth)
        core = rate.json().get("resources", {}).get("core", {}) if rate.status_code == 200 else {}
        return AccessStatus(
            app_configured=self.app_configured,
            app_installations=installations,
            app_installations_usable=usable,
            token_configured=bool(self._token),
            rate_limit_remaining=core.get("remaining"),
            rate_limit_limit=core.get("limit"),
            mode_for_public_repos="TOKEN" if self._token else "ANONYMOUS",
        )


def _read_private_key(path: str | None) -> str | None:
    if not path:
        return None
    key_file = Path(path)
    return key_file.read_text(encoding="utf-8") if key_file.is_file() else None


_client: GitHubClient | None = None
_client_lock = threading.Lock()


def get_github_client() -> GitHubClient:
    """FastAPI dependency / shared instance. Tests override it with a fake transport."""
    global _client
    with _client_lock:
        if _client is None:
            mirror = None
            # dev only (never in production): CloudPilot's own example apps, served locally
            if settings.github_dev_mirror_url and settings.environment != "production":
                url = settings.github_dev_mirror_url.rstrip("/")
                mirror = GitHubClient(api_url=url, raw_url=f"{url}/raw")
            _client = GitHubClient(
                api_url=settings.github_api_url,
                raw_url=settings.github_raw_url,
                token=settings.github_token,
                app_id=settings.github_app_id,
                app_private_key=settings.github_app_private_key
                or _read_private_key(settings.github_app_private_key_path),
                home=settings.github_app_home,
                mirror=mirror,
                mirror_owner=settings.github_dev_mirror_owner if mirror else None,
            )
        return _client
