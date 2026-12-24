"""A folder that stands on its own: the code of one environment, the blocks it uses, the values that
differ from release to release, and how to run it without CloudPilot."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from cloudpilot_ai.deployment.terraform.hcl import Value, write_values
from cloudpilot_ai.deployment.terraform.root import Environment, modules_used, root_module

IMAGE_TO_FILL_IN = "<registry>/<image>@sha256:<digest>"
VALUES = "terraform.auto.tfvars"
# CloudPilot starts releases itself; whoever runs this code alone wants "apply" to do it
_ON_THEIR_OWN = {
    "services/main.tf": (
        ("  desired_count   = 0\n", "  desired_count   = each.value.min_tasks\n"),
        (
            "ignore_changes = [task_definition, desired_count, load_balancer]",
            "ignore_changes = [desired_count]",
        ),
        (
            "CloudPilot's runner starts each release itself: first the\n"
            "# release commands (migrations) as one-off tasks, then a rolling update. That is why "
            "the revision,\n# the task count and the container behind the balancer are not managed "
            "here: ECS refuses a container\n# that the running revision does not have.\n",
            'A new image or a new setting is rolled out by "apply".\n'
            "# The number of copies follows the load, so it is not managed after the start.\n",
        ),
        ("# The stack creates every service empty. ", "# "),
    )
}
_VERSION = ('required_version = "~> 1.10.0"', 'required_version = ">= 1.10.0"')


def module_files(modules: Path, names: list[str]) -> dict[str, str]:
    found = {}
    for name in names:
        for file in sorted((modules / name).iterdir()):
            if not file.is_file() or ".test." in file.name:
                continue
            body, where = file.read_text(encoding="utf-8").replace(*_VERSION), f"{name}/{file.name}"
            for old, new in _ON_THEIR_OWN.get(where, ()):
                if body.count(old) != 1:
                    raise ValueError(f"{where} no longer says {old!r}")
                body = body.replace(old, new)
            found[f"modules/{where}"] = body
    return found


def _values(environment: Environment) -> str:
    secret = environment.given.get("app_secret") or {}
    values: dict[str, Value] = {}
    if environment.services:
        values["images"] = {
            name: service.get("image") or IMAGE_TO_FILL_IN
            for name, service in environment.services.items()
        }
    if environment.secret_names:
        values["app_secret"] = {
            "arn": secret.get("arn") or "<ARN of the secret>",
            "version_id": secret.get("version_id") or "<id of its version>",
        }
    if environment.settings:
        values["settings"] = dict.fromkeys(environment.settings, "")
    return write_values(values)


def _table(environment: Environment) -> str:
    rows = [
        ("`network.tf`", "Network, firewalls and the internal load balancer", environment.services),
        (
            "`services.tf`",
            f"{len(environment.services)} container"
            f"{'' if len(environment.services) == 1 else 's'} on ECS Fargate",
            environment.services,
        ),
        ("`edge.tf`", "CloudFront: the public address, HTTPS and who may come in", True),
        (
            "`data.tf`",
            "Database, cache, buckets and shared folders",
            environment.database or environment.cache or environment.buckets or environment.folders,
        ),
        (
            "`secrets.tf`",
            "Passwords made here, and texts that hold one",
            environment.random or environment.hidden_texts(),
        ),
        ("`alarms.tf`", "What raises an alarm", environment.alarms),
        (f"`{VALUES}`", "The values of one release: images and the version of the secret", True),
        ("`moved.tf`", "Lets this code take over an environment that CloudPilot made", True),
        ("`modules/`", "The blocks. CloudPilot applies the same ones", True),
    ]
    return "\n".join(f"| {name} | {what} |" for name, what, there in rows if there)


def readme(environment: Environment, order: Mapping[str, list[str]]) -> str:
    region, name = environment.given["region"], environment.given["name_prefix"]
    fill = []
    if any(not s.get("image") for s in environment.services.values()):
        fill.append("`images`: build each container, push it to a registry, and write its digest.")
    if environment.secret_names and not (environment.given.get("app_secret") or {}).get("arn"):
        names = ", ".join(f"`{n}`" for n in environment.secret_names)
        fill.append(
            f"`app_secret`: make one secret in Secrets Manager with a key for each: {names}."
        )
    if environment.settings:
        names = ", ".join(f"`{n}`" for n in environment.settings)
        fill.append(f"`settings`: {names}. Leave out what you do not use.")
    if environment.site and str(environment.site["bucket"]).startswith("<"):
        fill.append("`site` in `edge.tf`: the bucket and the folder with the built files.")
    jobs = [n for n, s in environment.services.items() if s.get("job")]
    parts = [
        f"# Infrastructure of {name}",
        "Written by CloudPilot from the design of this application. No language model wrote any of "
        "it: the same design always gives the same code, and its plan is compared with the one "
        "CloudPilot applies.",
        f"| File | What it is |\n|---|---|\n{_table(environment)}",
    ]
    if fill:
        parts.append(f"## Fill in first\n\nIn `{VALUES}`:\n\n" + "\n".join(f"- {f}" for f in fill))
    parts.append(
        "## Run it\n\nOpenTofu 1.10 or newer, and an AWS profile of yours.\n\n"
        "```sh\n"
        "tofu init -backend-config=bucket=<bucket for the state> \\\n"
        f"  -backend-config=key={name}.tfstate -backend-config=region={region}\n"
        "tofu plan -out=plan.tfplan\n"
        "tofu apply plan.tfplan\n"
        "```\n\n"
        "A new release is a new digest in the values and another `apply`."
    )
    if jobs:
        listed = "\n".join(
            f"- `{job}`" + (f", before {_those_after(job, order)}" if order else "") for job in jobs
        )
        parts.append(
            "## Tasks that run once\n\n"
            f"{listed}\n\nStart each at the first release, and again when it changes:\n\n"
            "```sh\n"
            f"aws ecs run-task --region {region} --launch-type FARGATE \\\n"
            '  --cluster "$(tofu output -raw cluster_name)" \\\n'
            f"  --task-definition {name}-{jobs[0]} \\\n"
            "  --network-configuration \"$(tofu output -json | jq -c '{awsvpcConfiguration: "
            "{subnets: .subnet_ids.value, securityGroups: [.security_group_id.value], "
            'assignPublicIp: (if .public_ip.value then "ENABLED" else "DISABLED" end)}}\')"\n'
            "```\n\nContainers that need it start again by themselves until it is done."
        )
    parts.append(
        "## Take over an environment that runs\n\n"
        "Detach the environment in CloudPilot, then use its state: the bucket is in your account, "
        "and the key is on the page of the environment. `tofu plan` then changes only how the "
        "services are released; nothing is made again."
    )
    return "\n\n".join(parts) + "\n"


def _those_after(job: str, order: Mapping[str, list[str]]) -> str:
    after = [name for name, needs in order.items() if job in needs]
    if not after:
        return "the others"
    return ", ".join(f"`{n}`" for n in after[:4]) + (" and others" if len(after) > 4 else "")


def write_project(
    given: Mapping[str, Any],
    modules: Path,
    *,
    order: Mapping[str, list[str]] | None = None,
) -> dict[str, str]:
    """``given`` is the input of the stack `web-app`; ``settings`` in it names the values that a
    design leaves open. Paths and contents, the readable files first."""
    environment, root = Environment(given), root_module(given)
    return {
        "README.md": readme(environment, order or {}),
        **root,
        VALUES: _values(environment),
        ".gitignore": ".terraform/\n*.tfplan\n*.tfstate*\n",
        **module_files(modules, list(modules_used(root))),
    }
