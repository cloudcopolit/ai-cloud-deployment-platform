"""The code of an environment for people. That it makes the same resources as the stack is checked
with OpenTofu itself, in scripts/ci/check_generated_code.py."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from cloudpilot_ai.architecture import design_architecture
from cloudpilot_ai.deployment.stack_inputs import start_order
from cloudpilot_ai.deployment.terraform import VALUES, input_of_design, write_project
from cloudpilot_ai.deployment.terraform.hcl import Block, Call, Ref, spell, text, write
from cloudpilot_ai.deployment.terraform.project import module_files

from tests.test_topology import BASE, NODE, PRODUCTION, analyze

ROOT = Path(__file__).resolve().parents[2] / "infrastructure" / "opentofu"
MODULES = ROOT / "modules"


# ───────────────────────── writing ─────────────────────────
@pytest.mark.parametrize(
    ("value", "spelled"),
    [
        ('${file("/etc/passwd")}', '"$${file(\\"/etc/passwd\\")}"'),
        ("%{ if true }", '"%%{ if true }"'),
        ("a\nb\tc\\d", '"a\\nb\\tc\\\\d"'),
        ("nul\x00", '"nul\\U00000000"'),
        ("مرحبا ✓", '"مرحبا ✓"'),
        (True, "true"),
        (None, "null"),
        (0.05, "0.05"),
        ({}, "{}"),
        ({"a b": 1}, '{ "a b" = 1 }'),
        (Ref("module.db.url"), "module.db.url"),
        (text("http://", Ref("a.b"), ":80${x}"), '"http://${a.b}:80$${x}"'),
        (text(Ref("a.b")), "a.b"),
        (text("no ", "gap"), '"no gap"'),
        (Call("toset", (["x"],)), 'toset(["x"])'),
    ],
)
def test_a_text_of_a_customer_never_becomes_code(value: Any, spelled: str) -> None:
    assert spell(value) == spelled


@pytest.mark.parametrize("path", ["a b", "a.b}", 'a["b c"]', "", "a..b", "file('x')"])
def test_a_reference_is_only_a_reference(path: str) -> None:
    with pytest.raises(ValueError, match="not a reference"):
        Ref(path)


def test_a_block_with_blocks() -> None:
    inner = Block("default_tags", values={"tags": Ref("local.tags")})
    block = Block("provider", ("aws",), {"region": "eu-west-1"}, [inner], remark="one\ntwo")
    assert write(block, Block("empty")) == (
        "# one\n# two\n"
        'provider "aws" {\n  region = "eu-west-1"\n\n  default_tags {\n    tags = local.tags\n'
        "  }\n}\n\nempty {}\n"
    )


# ───────────────────────── a design ─────────────────────────
FILES = {
    "docker-compose.yml": BASE,
    "docker-compose.prod.yml": PRODUCTION,
    "Dockerfile": NODE,
    "package.json": json.dumps({"name": "shop", "scripts": {"start": "node main.js"}}),
}


def test_a_design_of_many_containers_is_a_folder_that_says_what_is_open() -> None:
    report = analyze(FILES)
    plan = design_architecture(report, source_analysis_id=UUID(int=1), region="eu-west-1")
    given = input_of_design(plan, secrets={"JWT_SECRET"})
    files = write_project(given, MODULES, order=start_order(plan))
    services = files["services.tf"]
    assert "http://orders:3006" in services
    assert "JWT_SECRET" in services
    assert "${var.app_secret.arn}:JWT_SECRET::" in services
    # a password is put together where nobody reads it
    assert "module.database.password" not in services
    assert "module.database.password" in files["secrets.tf"]
    # what only a person knows is asked for once
    assert "MAIL_FROM" not in files[VALUES]
    assert "STRIPE_API_KEY" in files[VALUES]
    assert "<registry>/<image>" in files[VALUES]
    readme = files["README.md"]
    assert "Fill in first" in readme
    assert "a key for each: `JWT_SECRET`." in readme
    assert "aws ecs run-task" in readme
    assert files == write_project(given, MODULES, order=start_order(plan))


def test_only_the_blocks_that_are_used_come_along() -> None:
    given = json.loads((ROOT / "stacks/web-app/cases/site.json").read_text())
    files = write_project(given, MODULES)
    assert {path.split("/")[1] for path in files if path.startswith("modules/")} == {"edge"}
    assert not {"network.tf", "services.tf", "data.tf", "secrets.tf"} & files.keys()


def test_the_blocks_have_to_say_what_we_change_in_them(tmp_path: Path) -> None:
    (tmp_path / "services").mkdir()
    (tmp_path / "services" / "main.tf").write_text("desired_count = 1\n")
    with pytest.raises(ValueError, match="no longer says"):
        module_files(tmp_path, ["services"])
