"""Is the code CloudPilot writes for people the code CloudPilot applies?

For each case in infrastructure/opentofu/stacks/web-app/cases, OpenTofu plans the stack and the
generated code with the real provider and no account, and both plans have to hold the same resources
with the same values. Needs `tofu` and the packages of ai/; run by infrastructure.yml.

    PYTHONPATH=ai/src python scripts/ci/check_generated_code.py [--keep <folder>]
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from cloudpilot_ai.deployment.terraform import write_project

ROOT = Path(__file__).resolve().parents[2] / "infrastructure" / "opentofu"
STACK = ROOT / "stacks" / "web-app"
NO_ACCOUNT = """
  access_key                  = "none"
  secret_key                  = "none"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  skip_region_validation      = true
}
"""
REAL_PROVIDER = f"""
provider "aws" {{
  region                      = "eu-west-1"{NO_ACCOUNT}
provider "aws" {{
  alias                       = "edge"
  region                      = "us-east-1"{NO_ACCOUNT}
run "plan" {{
  command = plan
}}
"""
IN_A_NETWORK = """
override_data {
  target = module.network.data.aws_availability_zones.available
  values = { names = ["eu-west-1a", "eu-west-1b", "eu-west-1c"] }
}

override_data {
  target = module.network.data.aws_ec2_managed_prefix_list.cloudfront
  values = { id = "pl-0000000000000000a" }
}
"""
# What AWS tells only after something was made, so that texts put together from it can be compared
ARN = "arn:aws:{}:eu-west-1:111122223333:{}"
TOLD = {
    "aws_lb": {
        "arn": ARN.format("elasticloadbalancing", "loadbalancer/net/app/0"),
        "dns_name": "app.elb.aws",
    },
    "aws_lb_target_group": {"arn": ARN.format("elasticloadbalancing", "targetgroup/app/0")},
    "aws_iam_role": {"arn": "arn:aws:iam::111122223333:role/cloudpilot/app"},
    "aws_sns_topic": {"arn": ARN.format("sns", "alarms")},
    "aws_cloudfront_function": {"arn": "arn:aws:cloudfront::111122223333:function/access"},
    "aws_cloudfront_distribution": {
        "id": "E1",
        "arn": "arn:aws:cloudfront::111122223333:distribution/E1",
        "domain_name": "d111111abcdef8.cloudfront.net",
    },
    "aws_db_instance": {"address": "db.internal"},
    "aws_elasticache_replication_group": {"primary_endpoint_address": "cache.internal"},
    "aws_secretsmanager_secret": {"id": "secret", "arn": ARN.format("secretsmanager", "secret:s")},
    "aws_secretsmanager_secret_version": {
        "arn": ARN.format("secretsmanager", "secret:s"),
        "version_id": "v1",
    },
    "aws_s3_bucket": {"arn": "arn:aws:s3:::files", "bucket_regional_domain_name": "files.s3.aws"},
    "aws_efs_file_system": {"id": "fs-1"},
    "aws_efs_access_point": {"id": "ap-1"},
    "aws_ecs_task_definition": {"arn": ARN.format("ecs", "task-definition/app:1")},
    "aws_service_discovery_http_namespace": {"arn": ARN.format("servicediscovery", "namespace/n")},
}
MOCKS = "".join(
    f'  mock_resource "{kind}" {{\n    defaults = {json.dumps(values)}\n  }}\n'
    for kind, values in TOLD.items()
)
AS_IF_MADE = f"""
mock_provider "aws" {{
{MOCKS}}}
mock_provider "aws" {{
  alias = "edge"
{MOCKS}}}
mock_provider "random" {{
  mock_resource "random_password" {{
    defaults = {{ result = "made-up" }}
  }}
}}
run "apply" {{
}}
"""
# texts for machines whose values are known only then
PUT_TOGETHER = {
    "aws_ecs_task_definition": "container_definitions",
    "aws_secretsmanager_secret_version": "secret_string",
    "aws_iam_role_policy": "policy",
    "aws_s3_bucket_policy": "policy",
}
# the runner of CloudPilot starts the copies; the code for people does it with "apply"
OF_THE_RUNNER = {("aws_ecs_service", "desired_count")}
# the provider's own tags are the same words in both, but only a real provider adds them
Planned = dict[str, tuple[Any, Any]]


def tofu(folder: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["tofu", *arguments],
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        sys.exit(
            f"tofu {' '.join(arguments)} in {folder}:\n{done.stdout[-4000:]}{done.stderr[-4000:]}"
        )
    return done.stdout


def run(folder: Path, test: str, message: str) -> dict[str, Any]:
    if any('module "network"' in file.read_text() for file in folder.glob("*.tf")):
        test += IN_A_NETWORK
    (folder / "tests").mkdir(exist_ok=True)
    (folder / "tests" / "same.tftest.hcl").write_text(test)
    out = tofu(folder, "test", "-json", "-verbose", "-filter=tests/same.tftest.hcl")
    [told] = [m[message] for m in map(json.loads, out.splitlines()) if m["type"] == message]
    return dict(told)


def planned(folder: Path) -> Planned:
    tofu(folder, "init", "-backend=false", "-input=false", "-no-color")
    found: Planned = {}
    for change in run(folder, REAL_PROVIDER, "test_plan")["resource_changes"]:
        if change["mode"] != "managed":
            continue
        after = {
            k: v
            for k, v in (change["change"]["after"] or {}).items()
            if (change["type"], k) not in OF_THE_RUNNER
        }
        found[same_name(change["address"])] = (after, change["change"].get("after_unknown"))
    return found


def made(folder: Path) -> Planned:
    """Texts of the resources as they would be, from an apply that makes nothing."""
    found: Planned = {}

    def walk(module: dict[str, Any]) -> None:
        for one in module.get("resources", []):
            if name := PUT_TOGETHER.get(one["type"]):
                text = json.loads(one["values"][name])
                found[same_name(one["address"])] = ({name: text}, {})
        for inner in module.get("child_modules", []):
            walk(inner)

    walk(run(folder, AS_IF_MADE, "test_state")["values"]["root_module"])
    return found


def same_name(address: str) -> str:
    """The stack counts its blocks; the code for people names them (moved.tf says the same)."""
    address = re.sub(r"^(module\.\w+)\[0\]", r"\1", address)
    address = re.sub(r"^(aws_secretsmanager_secret(?:_version)?\.wiring)\[0\]", r"\1", address)
    address = re.sub(r'^module\.address\["([a-z0-9-]+)"\]', _under("module.address_{}"), address)
    return re.sub(
        r'^aws_s3_bucket_policy\.read_by_cloudfront\["([a-z0-9-]+)"\]',
        _under("aws_s3_bucket_policy.{}_read_by_cloudfront"),
        address,
    )


def _under(form: str) -> Any:
    return lambda found: form.format(found[1].replace("-", "_"))


def differences(ours: Planned, theirs: Planned) -> list[str]:
    said = [f"only in the stack: {a}" for a in sorted(ours.keys() - theirs.keys())]
    said += [f"only in the code: {a}" for a in sorted(theirs.keys() - ours.keys())]
    for address in sorted(ours.keys() & theirs.keys()):
        for mine, other in zip(ours[address], theirs[address], strict=True):
            if mine != other:
                names = {k for k in {*mine, *other} if mine.get(k) != other.get(k)}
                said += [
                    f"{address}.{k}: {mine.get(k)} | {other.get(k)}"[:600] for k in sorted(names)
                ]
    return said


def main() -> None:
    keep = Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv else None
    bad = 0
    for case in sorted((STACK / "cases").glob("*.json")):
        given = json.loads(case.read_text())
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            shutil.copytree(
                ROOT, work / "ours", ignore=shutil.ignore_patterns(".terraform", "tests")
            )
            stack = work / "ours" / "stacks" / "web-app"
            (stack / "case.auto.tfvars.json").write_text(json.dumps(given))
            code = work / "code"
            for name, body in write_project(given, ROOT / "modules").items():
                (code / name).parent.mkdir(parents=True, exist_ok=True)
                (code / name).write_text(body)
            if keep:
                shutil.copytree(code, keep / case.stem, dirs_exist_ok=True)
            shape = tofu(code, "fmt", "-check", "-recursive", "-diff", "-no-color")
            said = differences(planned(stack), theirs := planned(code)) + shape.splitlines()
            said += differences(made(stack), made(code))
        bad += bool(said)
        print(f"{case.stem}: {'the same ' + str(len(theirs)) + ' resources' if not said else ''}")
        print("".join(f"  {line}\n" for line in said), end="")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
