"""GitLab for the browser tests: the stand-in of the backend's own tests, behind an address.

Runs in the backend's image, with its tests beside it (docker-compose.e2e.yml). The page on which
GitLab asks somebody is played by the test (frontend/e2e/gitlab.spec.ts).
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from tests.fake_gitlab import FakeGitLab


def filled(site: str, fixtures: Path) -> FakeGitLab:
    """The repositories of the fake GitHub, below groups, as GitLab has them."""
    gitlab = FakeGitLab(site)
    gitlab.add_person("sara", two_factor_enabled=True)
    for full, spec in json.loads(fixtures.read_text(encoding="utf-8")).items():
        name = full.split("/")[1]
        project = gitlab.add_project(f"e2e/team/{name}", people={"sara": "maintainer"})
        for branch, commits in spec["branches"].items():
            for commit in commits:
                project.add_commit(branch, commit["message"], commit["files"])
    gitlab.add_project("e2e/open-source", visibility="public").add_commit("main", "First", {"README.md": "# Open"})
    return gitlab


class Handler(BaseHTTPRequestHandler):
    gitlab: FakeGitLab

    def _answer(self) -> None:
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        address = f"{self.gitlab.site}{self.path}"
        answer = self.gitlab.handle(httpx.Request(self.command, address, headers=dict(self.headers), content=body))
        self.send_response(answer.status_code)
        self.send_header("content-type", answer.headers.get("content-type", "application/octet-stream"))
        self.send_header("content-length", str(len(answer.content)))
        self.end_headers()
        self.wfile.write(answer.content)

    do_GET = do_POST = do_PUT = do_DELETE = _answer


if __name__ == "__main__":
    site, port, fixtures = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
    Handler.gitlab = filled(site, fixtures)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()  # noqa: S104 - tests only
