"""What a repository says about its submodules is only a list of names to try."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.core.config import settings
from app.jobs import submodules
from app.models import Repository
from app.modules.code import service as code
from tests.fake_gitlab import SITE, FakeGitLab
from tests.fakes import FakeGitHub

SHOP = Repository(host="GITHUB", owner="acme", name="shop")


def fetch(fake: FakeGitHub, listed: str, commits: dict[str, str], folder: Path):
    repo = fake.add_repo("acme", "shop")
    sha = repo.add_commit("main", "init", {".gitmodules": listed, "a": "1"})
    repo.submodules = commits
    return submodules.fetch(fake.client(), fake.client(), SHOP, sha, folder, 1_000_000)


def test_a_broken_list_has_no_submodules(fake_github: FakeGitHub, tmp_path: Path) -> None:
    found = fetch(fake_github, "path = nowhere\n", {}, tmp_path)
    assert (found.archives, found.missing) == ({}, {})


def test_a_long_list_is_cut(fake_github: FakeGitHub, tmp_path: Path) -> None:
    theirs = fake_github.add_repo("other", "part")
    commit = theirs.add_commit("main", "init", {"x": "1"})
    paths = [f"part-{n:02}" for n in range(12)]
    listed = "".join(
        f'[submodule "{p}"]\n\tpath = {p}\n\turl = git@github.com:other/part.git\n' for p in paths
    )
    found = fetch(fake_github, listed, dict.fromkeys(paths, commit), tmp_path)
    assert sorted(found.archives) == paths[:10]
    assert set(found.missing) == set(paths[10:])


def test_credentials_are_never_used_for_them(fake_github: FakeGitHub, tmp_path: Path) -> None:
    theirs = fake_github.add_repo("other", "part")
    commit = theirs.add_commit("main", "init", {"x": "1"})
    listed = '[submodule "p"]\n\tpath = p\n\turl = https://github.com/other/part\n'
    repo = fake_github.add_repo("acme", "shop")
    sha = repo.add_commit("main", "init", {".gitmodules": listed})
    repo.submodules = {"p": commit}
    client = fake_github.client(token="platform-token")
    assert submodules.fetch(client, client, SHOP, sha, tmp_path, 1_000_000).archives
    asked = [r for r in fake_github.requests if "/other/part/" in r.url.path]
    assert asked
    assert not any("authorization" in r.headers for r in asked)


def test_a_project_at_gitlab_brings_its_neighbours(
    fake_github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An address that is relative stays at the same host, and is read as by a stranger."""
    gitlab = FakeGitLab()
    monkeypatch.setattr(settings, "gitlab_url", SITE)
    monkeypatch.setattr(code, "transport", httpx.MockTransport(gitlab.handle))
    ui = gitlab.add_project("nile/ui", visibility="public")
    hidden = gitlab.add_project("nile/keys", people={"nour": "maintainer"})
    commits = {"ui": ui.add_commit("main", "x", {"a": "1"}), "keys": hidden.add_commit("main", "y")}
    listed = "".join(f'[submodule "{n}"]\n\tpath = {n}\n\turl = ../{n}.git\n' for n in commits)
    shop = gitlab.add_project("nile/shop", visibility="public")
    sha = shop.add_commit("main", "init", {".gitmodules": listed})
    shop.submodules = commits
    repository = Repository(host="GITLAB", owner="nile", name="shop")
    client = code.client_with(None)
    found = submodules.fetch(client, fake_github.client(), repository, sha, tmp_path, 1_000_000)
    assert set(found.archives) == {"ui"}
    assert found.missing == {"keys": "it is not a public repository"}
