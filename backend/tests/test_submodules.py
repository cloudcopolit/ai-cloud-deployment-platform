"""What a repository says about its submodules is only a list of names to try."""

from __future__ import annotations

from pathlib import Path

from app.jobs import submodules
from tests.fakes import FakeGitHub


def fetch(fake: FakeGitHub, listed: str, commits: dict[str, str], folder: Path):
    repo = fake.add_repo("acme", "shop")
    sha = repo.add_commit("main", "init", {".gitmodules": listed, "a": "1"})
    repo.submodules = commits
    return submodules.fetch(fake.client(), "acme", "shop", sha, folder, 1_000_000)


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
    assert submodules.fetch(client, "acme", "shop", sha, tmp_path, 1_000_000).archives
    asked = [r for r in fake_github.requests if "/other/part/" in r.url.path]
    assert asked
    assert not any("authorization" in r.headers for r in asked)
