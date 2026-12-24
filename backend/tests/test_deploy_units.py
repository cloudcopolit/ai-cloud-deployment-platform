"""Pure parts of a deployment: the source archive, the build recipe, the onboarding permissions,
the health check, and what is removed from logs."""

from __future__ import annotations

import io
import json
import tarfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from cloudpilot_ai.contracts import AnalysisReport
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest, RateLimited
from app.core.ratelimit import hit
from app.db.session import SessionLocal
from app.deploy import arrange_site, source, verify
from app.deploy.arrange_site import arrange
from app.deploy.onboarding import BUILDSPEC, OnboardingNames, render_template
from app.deploy.recipe import recipe_for, recipes_for, release_commands
from app.deploy.tofu import sanitize
from app.models import RateLimitBucket
from tests.factories import headers_for, make_team, make_user, plan_with
from tests.fakes import tar_gz

SHA = "c" * 40


# ───────────────────────── source archive ─────────────────────────
def write(path: Path, members: list[tarfile.TarInfo | tuple[str, str]]) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for member in members:
            if isinstance(member, tarfile.TarInfo):
                archive.addfile(member)
            else:
                info = tarfile.TarInfo(member[0])
                info.size = len(member[1])
                archive.addfile(info, io.BytesIO(member[1].encode()))
    return path


def link(name: str, target: str, kind: bytes = tarfile.SYMTYPE) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type, info.linkname = kind, target
    return info


def names(path: Path) -> list[str]:
    with tarfile.open(path) as archive:
        return archive.getnames()


def test_generated_files_replace_the_repositorys_own(tmp_path: Path) -> None:
    upstream = tmp_path / "in.tar.gz"
    upstream.write_bytes(tar_gz({"app.py": "x", "Dockerfile": "FROM old"}, "acme-app-1"))
    packed = source.pack(upstream, tmp_path / "out.tar.gz", {"Dockerfile": "FROM new"})
    with tarfile.open(tmp_path / "out.tar.gz") as archive:
        assert sorted(archive.getnames()) == ["Dockerfile", "app.py"]
        dockerfile = archive.extractfile("Dockerfile")
        assert dockerfile is not None
        assert dockerfile.read() == b"FROM new"
    assert packed.files == 2
    again = source.pack(upstream, tmp_path / "again.tar.gz", {"Dockerfile": "FROM new"})
    assert again.sha256 == packed.sha256  # the same input gives the same bytes


def test_links_and_devices_cannot_leave_the_archive(tmp_path: Path) -> None:
    upstream = write(
        tmp_path / "in.tar.gz",
        [
            ("top/ok.txt", "ok"),
            link("top/inside", "ok.txt"),
            link("top/a/up", "../ok.txt"),
            link("top/absolute", "/etc/passwd"),
            link("top/outside", "../../etc/passwd"),
            link("top/hard", "top/ok.txt", tarfile.LNKTYPE),
            link("top/device", "", tarfile.CHRTYPE),
        ],
    )
    source.pack(upstream, tmp_path / "out.tar.gz", {})
    assert names(tmp_path / "out.tar.gz") == ["ok.txt", "inside", "a/up"]


@pytest.mark.parametrize("name", ["top/../../evil", "top//etc/cron.d/x"])
def test_a_path_that_leaves_its_folder_stops_everything(tmp_path: Path, name: str) -> None:
    upstream = write(tmp_path / "in.tar.gz", [(name, "x")])
    with pytest.raises(source.UnsafeArchive):
        source.pack(upstream, tmp_path / "out.tar.gz", {})


def test_a_generated_file_stays_inside_too(tmp_path: Path) -> None:
    upstream = write(tmp_path / "in.tar.gz", [("top/a", "x")])
    with pytest.raises(source.UnsafeArchive):
        source.pack(upstream, tmp_path / "out.tar.gz", {"../Dockerfile": "FROM x"})


def test_there_is_a_limit_to_the_number_of_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(source, "MAX_FILES", 2)
    upstream = write(tmp_path / "in.tar.gz", [(f"top/{i}", "x") for i in range(3)])
    with pytest.raises(source.UnsafeArchive, match="more than 2 files"):
        source.pack(upstream, tmp_path / "out.tar.gz", {})


# ───────────────────────── build recipe ─────────────────────────
def report(**service: Any) -> AnalysisReport:
    values = {
        "name": "web",
        "path": "apps/web",
        "service_type": "web",
        "port": 3000,
        "has_dockerfile": False,
        "confidence": 0.9,
        "evidence": [],
    } | service
    generated = {
        "service": "web",
        "path": "apps/web/Dockerfile",
        "dockerfile": "FROM node\n",
        "dockerignore": ".git\n",
        "build_args": ["NEXT_PUBLIC_API", "NEXT_PUBLIC_X"],
        "release_command": "npm run migrate",
    }
    return _report(services=[_service(values)], dockerfiles=[_generated(generated)])


def _report(**values: Any) -> AnalysisReport:
    return AnalysisReport.model_construct(**values)


def _service(values: dict[str, Any]) -> Any:
    from cloudpilot_ai.contracts import DetectedService

    fields = {k: v for k, v in values.items() if k in DetectedService.model_fields}
    return DetectedService.model_construct(
        **{**{"metadata": {}, "health_endpoint": None}, **fields}
    )


def _generated(values: dict[str, Any]) -> Any:
    from cloudpilot_ai.contracts import GeneratedDockerfile

    return GeneratedDockerfile.model_construct(**values)


def test_a_generated_dockerfile_travels_with_the_source() -> None:
    values = {"NEXT_PUBLIC_API": "https://api.example.com", "SECRET_LOOKING": "no"}
    recipe = recipe_for(report(), "web", commit_sha=SHA, variables=values)
    assert recipe["context"] == "apps/web"
    assert recipe["dockerfile"] == "apps/web/Dockerfile"
    assert set(recipe["files"]) == {"apps/web/Dockerfile", "apps/web/.dockerignore"}
    assert recipe["build_args"] == {"NEXT_PUBLIC_API": "https://api.example.com"}
    assert recipe["tag"].startswith("c" * 12 + "-")


def test_the_tag_changes_with_what_goes_into_the_image() -> None:
    def tag(**variables: str) -> str:
        return str(recipe_for(report(), "web", commit_sha=SHA, variables=variables)["tag"])

    assert tag() == tag(UNRELATED="1")
    assert tag() != tag(NEXT_PUBLIC_API="https://other.example.com")


def test_the_repositorys_own_dockerfile_is_used_as_it_is() -> None:
    own = report(has_dockerfile=True, metadata={"dockerfile": "apps/web/Dockerfile"})
    recipe = recipe_for(own, "web", commit_sha=SHA, variables={})
    assert (recipe["context"], recipe["files"]) == ("apps/web", {})
    shared = report(has_dockerfile=True, metadata={"dockerfile": "docker/web.Dockerfile"})
    assert recipe_for(shared, "web", commit_sha=SHA, variables={})["context"] == "docker"
    root = report(has_dockerfile=True, path=".", metadata={})
    recipe = recipe_for(root, "web", commit_sha=SHA, variables={})
    assert (recipe["context"], recipe["dockerfile"]) == (".", "Dockerfile")


def test_a_member_of_a_monorepo_is_built_from_the_top() -> None:
    whole = report()
    whole.dockerfiles[0].context = "."
    recipe = recipe_for(whole, "web", commit_sha=SHA, variables={})
    assert (recipe["context"], recipe["dockerfile"]) == (".", "apps/web/Dockerfile")
    # Docker reads this one for a Dockerfile that is not at the top of what it gets
    assert set(recipe["files"]) == {"apps/web/Dockerfile", "apps/web/Dockerfile.dockerignore"}
    said = {"dockerfile": "apps/web/Dockerfile", "build_context": "."}
    own = report(has_dockerfile=True, metadata=said)
    assert recipe_for(own, "web", commit_sha=SHA, variables={})["context"] == "."


def test_a_recipe_needs_a_service_and_a_dockerfile() -> None:
    with pytest.raises(BadRequest, match="no service named"):
        recipe_for(report(), "api", commit_sha=SHA, variables={})
    nothing = _report(services=report().services, dockerfiles=[])
    with pytest.raises(BadRequest, match="no Dockerfile"):
        recipe_for(nothing, "web", commit_sha=SHA, variables={})


def test_one_image_serves_every_container_that_runs_it() -> None:
    plan = plan_with(
        ("web", "ecs_service", {"image_of": "web", "release_command": "npm run migrate"}),
        ("jobs", "ecs_service", {"image_of": "web", "path": None, "command": "node jobs.js"}),
    )
    recipes = recipes_for(report(), plan, commit_sha=SHA, variables={})
    assert [(r["service"], r["output"]) for r in recipes] == [("web", "image")]
    assert release_commands(plan) == [{"service": "web", "command": "npm run migrate"}]


def test_a_site_is_built_into_files() -> None:
    site = plan_with(("site", "s3", {}), serves="web")
    [recipe] = recipes_for(report(), site, commit_sha=SHA, variables={})
    image = recipe_for(report(), "web", commit_sha=SHA, variables={})
    assert recipe["output"] == "site"
    assert recipe["tag"] != image["tag"]


# ───────────────────────── files of a site ─────────────────────────
def arranged(tmp_path: Path, files: dict[str, str]) -> tuple[dict[str, Any], Path]:
    site, release = tmp_path / "site", tmp_path / "release"
    for name, text in files.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(text)
    return arrange(site, release), release


def test_pages_answer_without_their_ending(tmp_path: Path) -> None:
    files = {"index.html": "home", "about.html": "about", "docs/index.html": "docs"}
    manifest, release = arranged(tmp_path, files)
    assert manifest["spa"] is False
    assert (release / "named/about/index.html").read_text() == "about"
    assert (release / "named/404.html").exists()  # a site without one gets a plain one


def test_only_files_with_a_changing_name_are_kept_by_browsers(tmp_path: Path) -> None:
    files = dict.fromkeys(
        ["index.html", "assets/index-4f2a1b3c.js", "main.9a8b7c6d5e.chunk.css"], ""
    ) | dict.fromkeys(["hero-background.png", "photo-20240101.png", "jquery-3.7.1.min.js"], "")
    manifest, release = arranged(tmp_path, files)
    hashed = {p.name for p in (release / "hashed").rglob("*") if p.is_file()}
    assert hashed == {"index-4f2a1b3c.js", "main.9a8b7c6d5e.chunk.css"}
    assert manifest["spa"] is True


def test_an_error_page_does_not_make_an_application_a_site_of_pages(tmp_path: Path) -> None:
    """Otherwise /settings of an application asks for a file that is not there."""
    files = dict.fromkeys(["index.html", "50x.html", "404.html", "google1a2b3c4d5e.html"], "")
    manifest, release = arranged(tmp_path / "a", {**files, "silent-renew.html": ""})
    assert manifest["spa"] is True
    assert not (release / "named/50x").exists()
    assert arranged(tmp_path / "b", {**files, "docs/index.html": ""})[0]["spa"] is False


def test_what_is_hidden_is_not_published(tmp_path: Path) -> None:
    files = {"index.html": "", ".env": "KEY=1", ".git/config": "", ".well-known/security.txt": ""}
    manifest, release = arranged(tmp_path, files)
    names = {p.relative_to(release / "named").as_posix() for p in (release / "named").rglob("*")}
    assert ".well-known/security.txt" in names
    assert not {".env", ".git/config"} & names
    assert manifest["files"] == 2


def test_the_folder_changes_with_the_content(tmp_path: Path) -> None:
    first, _ = arranged(tmp_path / "a", {"index.html": "1"})
    same, _ = arranged(tmp_path / "b", {"index.html": "1"})
    other, _ = arranged(tmp_path / "c", {"index.html": "2"})
    assert first["folder"] == same["folder"] != other["folder"]


# ───────────────────────── onboarding ─────────────────────────
def template() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(render_template())
    return document


def statements() -> dict[str, dict[str, Any]]:
    policy = template()["Resources"]["DeployBoundary"]["Properties"]["PolicyDocument"]
    return {s["Sid"]: s for s in policy["Statement"]}


def test_the_permissions_fit_in_one_managed_policy() -> None:
    policy = template()["Resources"]["DeployBoundary"]["Properties"]["PolicyDocument"]

    def filled(value: Any) -> Any:
        """As AWS keeps it: with the names in place of the references."""
        if isinstance(value, list):
            return [filled(item) for item in value]
        if not isinstance(value, dict):
            return value
        if value.keys() == {"Ref"}:
            return "ap-southeast-1"
        if value.keys() == {"Fn::Sub"}:
            text = value["Fn::Sub"].replace("${AWS::AccountId}", "111122223333")
            return text.replace("${AWS::Region}", "ap-southeast-1").replace("${Suffix}", "0b8f7f0e")
        return {key: filled(item) for key, item in value.items()}

    text = json.dumps(filled(policy), separators=(",", ":"))
    assert len(text) < 5_900  # AWS allows 6,144


def test_the_deploy_role_cannot_give_itself_more() -> None:
    by_sid = statements()
    role = by_sid["RolesWithBoundary"]
    assert "iam:PermissionsBoundary" in role["Condition"]["StringEquals"]
    for sid in ("RolesWithBoundary", "Roles", "OnlyTheEcsManagedPolicy", "PassRolesToEcsOnly"):
        assert by_sid[sid]["Resource"]["Fn::Sub"].endswith(":role/cloudpilot/*")
    names_ = OnboardingNames("333888905249", "ab12cd34")
    # its own role, the build role and the boundary live where it has no permission
    assert ":role/cloudpilot-onboarding/" in names_.role_arn
    resources = template()["Resources"]
    for name in ("DeployRole", "BuildRole", "DeployBoundary"):
        assert resources[name]["Properties"]["Path"] == "/cloudpilot-onboarding/"
    for statement in by_sid.values():
        actions = statement["Action"]
        actions = [actions] if isinstance(actions, str) else actions
        assert not {"*", "iam:*"} & set(actions)
        assert not any("Policy" in a and "Version" in a for a in actions)
    assert by_sid["PassRolesToEcsOnly"]["Condition"] == {
        "StringEquals": {"iam:PassedToService": "ecs-tasks.amazonaws.com"}
    }


def test_other_resources_of_the_account_are_out_of_reach() -> None:
    deny = statements()["NeverTouchOtherResources"]
    assert deny["Effect"] == "Deny"
    assert deny["Condition"] == {
        "StringNotEquals": {"aws:ResourceTag/cloudpilot:managed-by": "cloudpilot"}
    }


def test_the_role_answers_only_to_cloudpilot_with_the_external_id() -> None:
    trust = template()["Resources"]["DeployRole"]["Properties"]["AssumeRolePolicyDocument"]
    (statement,) = trust["Statement"]
    assert statement["Principal"] == {"AWS": {"Ref": "PlatformPrincipal"}}
    assert statement["Condition"] == {"StringEquals": {"sts:ExternalId": {"Ref": "ExternalId"}}}


def test_the_build_checks_the_archive_before_it_uses_it() -> None:
    check, unpack = BUILDSPEC.index("sha256sum -c"), BUILDSPEC.index("tar -xzf")
    assert check < unpack
    bucket = template()["Resources"]["StateBucket"]["Properties"]
    assert bucket["VersioningConfiguration"] == {"Status": "Enabled"}
    assert all(bucket["PublicAccessBlockConfiguration"].values())


def test_sites_are_read_by_this_accounts_distributions_only() -> None:
    resources = template()["Resources"]
    assert all(resources["SitesBucket"]["Properties"]["PublicAccessBlockConfiguration"].values())
    policy = resources["SitesBucketReaders"]["Properties"]["PolicyDocument"]["Statement"]
    [readers] = [s for s in policy if s["Effect"] == "Allow"]
    assert readers["Principal"] == {"Service": "cloudfront.amazonaws.com"}
    assert readers["Action"] == "s3:GetObject"
    source = readers["Condition"]["ArnLike"]["aws:SourceArn"]["Fn::Sub"]
    assert source == "arn:aws:cloudfront::${AWS::AccountId}:distribution/*"


def test_the_publisher_arrives_in_the_build_as_it_is() -> None:
    commands = yaml.safe_load(BUILDSPEC)["phases"]["post_build"]["commands"][-1]
    script = Path(arrange_site.__file__).read_text(encoding="utf-8")
    assert script in commands


# ───────────────────────── health check ─────────────────────────
def test_health_check_retries_until_the_application_answers() -> None:
    answers = iter([502, None, 302])

    def handler(request: httpx.Request) -> httpx.Response:
        status = next(answers)
        if status is None:
            raise httpx.ConnectError("not yet")
        return httpx.Response(status, text='{"status":"ok"}')

    result = verify.http_health(
        "https://x/health",
        timeout_s=60,
        interval_s=1,
        sleep=lambda s: None,
        transport=httpx.MockTransport(handler),
    )
    assert (result.passed, result.attempts, result.status_code) == (True, 3, 302)
    assert result.log[1] == "#2 ConnectError"


@pytest.mark.parametrize(
    ("status", "known", "passed"), [(404, False, True), (404, True, False), (500, False, False)]
)
def test_no_home_page_is_only_wrong_when_somebody_promised_one(
    status: int, known: bool, passed: bool
) -> None:
    result = verify.http_health(
        "https://x/",
        known=known,
        timeout_s=0,
        transport=httpx.MockTransport(lambda r: httpx.Response(status)),
    )
    assert result.passed is passed


def test_health_check_gives_up_honestly() -> None:
    result = verify.http_health(
        "https://x/health",
        timeout_s=0,
        interval_s=1,
        sleep=lambda s: None,
        transport=httpx.MockTransport(lambda r: httpx.Response(503)),
    )
    assert (result.passed, result.status_code) == (False, 503)


def test_tofu_output_is_sanitised() -> None:
    line = "aws_access_key AKIAABCDEFGHIJKLMNOP password=hunter2hunter2 token: abcdefghijkl"
    clean = sanitize(line)
    for part in ("AKIAABCDEFGHIJKLMNOP", "hunter2hunter2", "abcdefghijkl"):
        assert part not in clean


# ───────────────────────── rate limits ─────────────────────────
def test_rate_limit_counts_per_window_and_says_when_to_retry(db_session: Session) -> None:
    key = f"test:{uuid.uuid4()}"
    now = datetime(2026, 10, 26, 12, 0, 30, tzinfo=UTC)
    for _ in range(3):
        hit(db_session, key, 3, 60, now=now)
    with pytest.raises(RateLimited) as exc:
        hit(db_session, key, 3, 60, now=now)
    assert exc.value.retry_after == 30


def test_ip_rate_limit_answers_429_with_retry_after(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_ip_per_minute", 2)
    with SessionLocal() as db:  # the middleware counts in its own session
        db.execute(delete(RateLimitBucket).where(RateLimitBucket.key == "ip:testclient"))
        db.commit()
    owner = make_user(db_session)
    team = make_team(db_session, {owner: "OWNER"})
    url = f"/teams/{team.id}/projects"
    codes = [
        client.post(url, json={"name": f"p{i}"}, headers=headers_for(owner)).status_code
        for i in range(3)
    ]
    assert codes[2] == 429
    res = client.post(url, json={"name": "again"}, headers=headers_for(owner))
    assert res.headers["Retry-After"].isdigit()
    with SessionLocal() as db:
        db.execute(delete(RateLimitBucket).where(RateLimitBucket.key == "ip:testclient"))
        db.commit()
