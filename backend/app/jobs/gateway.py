"""RepositoryGateway for the AI layer, backed by GitHub or GitLab (06 §6 Communication Module).

The AI layer sees paths and bytes only. Credentials stay inside the client and never
cross this boundary; backend errors become contract ErrorInfo codes.
"""

from __future__ import annotations

from cloudpilot_ai.contracts import ErrorCode, Stage
from cloudpilot_ai.errors import AgentError
from cloudpilot_ai.ports import FileEntry, FileListing

from app.core.errors import (
    CloudPilotError,
    HostRateLimited,
    HostUnauthorized,
    NotFound,
    RepositoryNotFound,
    RepositoryTooLarge,
)
from app.integrations.code import CodeClient

_CODES: list[tuple[type[CloudPilotError], ErrorCode, bool]] = [
    (HostRateLimited, ErrorCode.GITHUB_RATE_LIMITED, True),
    (HostUnauthorized, ErrorCode.GITHUB_UNAUTHORIZED, False),
    (RepositoryNotFound, ErrorCode.REPOSITORY_NOT_FOUND, False),
    (NotFound, ErrorCode.REPOSITORY_NOT_FOUND, False),
    (RepositoryTooLarge, ErrorCode.REPOSITORY_TOO_LARGE, False),
]


def _as_agent_error(exc: CloudPilotError) -> AgentError:
    for cls, code, retryable in _CODES:
        if isinstance(exc, cls):
            return AgentError.of(
                code, exc.message, stage=Stage.FETCH_REPOSITORY, retryable=retryable
            )
    return AgentError.of(
        ErrorCode.INTERNAL_ERROR,
        "The repository could not be reached.",
        stage=Stage.FETCH_REPOSITORY,
        retryable=True,
    )


class HostGateway:
    def __init__(self, client: CodeClient, *, owner: str, name: str, sha: str) -> None:
        self._client = client
        self._owner, self._name, self._sha = owner, name, sha

    def list_files(self) -> FileListing:
        try:
            tree = self._client.get_tree(self._owner, self._name, self._sha)
        except CloudPilotError as exc:
            raise _as_agent_error(exc) from None
        return FileListing(
            entries=[FileEntry(path=e.path, size=e.size) for e in tree.entries],
            truncated=tree.truncated,
        )

    def read_file(self, path: str, max_bytes: int) -> bytes:
        try:
            return self._client.read_file(self._owner, self._name, self._sha, path, max_bytes)
        except CloudPilotError as exc:
            raise _as_agent_error(exc) from None
