"""Turns the stack's own offline tests into plan files for the policy and runner tests:

    python backend/tests/data/refresh_plans.py            write them again
    python backend/tests/data/refresh_plans.py --check    only say whether they are still true

The tests then check the resources the stack really plans, not a hand-written imitation. Mocked
providers leave ``tags_all`` empty; it is filled with what the provider's default tags give.

CI runs the check. A resource got another address once, the recorded plans kept the old one, every
test was green, and the rules refused each deployment on the live platform.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any

RUNS = {
    "smallest_public_app_without_a_database": "public_no_database",
    "postgres_with_every_production_choice": "private_postgres",
    "mysql": "public_mysql",
    "a_site_on_its_own_needs_no_network": "site_only",
    "site_api_worker_and_cache": "site_api_worker",
    "many_containers": "many_containers",
    "one_that_lets_others_in": "host",
    "one_that_lives_with_another": "guest",
}
HERE = Path(__file__).with_name("plans")
STACK = Path(__file__).parents[3] / "infrastructure/opentofu/stacks/web-app"


def _is_mocked(text: str) -> bool:
    """Mocked providers fill unknown texts with a few random letters and digits, which read like
    secrets. Unlike words they change between small, large and digits all the time."""
    kinds = ["0" if c.isdigit() else "A" if c.isupper() else "a" for c in text]
    changes = sum(a != b for a, b in pairwise(kinds))
    return re.fullmatch(r"[A-Za-z0-9]{8,15}", text) is not None and changes >= 4


def _without_mocked_values(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _without_mocked_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_mocked_values(item) for item in value]
    return "mocked-value" if isinstance(value, str) and _is_mocked(value) else value


def trimmed(plan: dict) -> dict:
    tags = {
        "cloudpilot:environment-id": plan["variables"]["environment_id"]["value"],
        "cloudpilot:managed-by": "cloudpilot",
    }
    changes = []
    for change in plan["resource_changes"]:
        after = _without_mocked_values(change["change"].get("after") or {})
        if "tags_all" in after:
            after["tags_all"] = tags
        changes.append(
            {
                "address": change["address"],
                "mode": change["mode"],
                "type": change["type"],
                "change": {
                    "actions": change["change"]["actions"],
                    "before": change["change"].get("before"),
                    "after": after,
                },
            }
        )
    return {
        "terraform_version": plan["terraform_version"],
        "variables": plan["variables"],
        "resource_changes": changes,
    }


def planned() -> dict[str, dict]:
    """Every run as a first deployment. Runs of one file see what an earlier one applied, so here
    all of them only plan; what they claim about it is checked by the tests of the stack."""
    copy = STACK / "tests/recording.tftest.hcl"
    text = (STACK / "tests/plan.tftest.hcl").read_text(encoding="utf-8")
    copy.write_text(re.sub(r"(command\s*=\s*)apply", r"\1plan", text), encoding="utf-8")
    command = ["tofu", "test", f"-filter=tests/{copy.name}", "-verbose", "-json"]
    try:
        done = subprocess.run(command, cwd=STACK, capture_output=True, text=True, check=False)  # noqa: S603
    finally:
        copy.unlink()
    found = {}
    for line in done.stdout.splitlines():
        message = json.loads(line)
        name = RUNS.get(message.get("@testrun", ""))
        if message.get("type") == "test_plan" and name:
            found[name] = trimmed(message["test_plan"])
    if missing := RUNS.values() - found.keys():
        raise SystemExit(f"no plan of {', '.join(sorted(missing))}\n{done.stderr[-2000:]}")
    return found


def outline(plan: dict) -> set[tuple[str, ...]]:
    return {(c["address"], c["type"], *c["change"]["actions"]) for c in plan["resource_changes"]}


def main(check: bool) -> None:
    stale = []
    for name, plan in planned().items():
        path = HERE / f"{name}.json"
        if not check:
            path.write_text(json.dumps(plan, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        elif outline(plan) != outline(json.loads(path.read_text(encoding="utf-8"))):
            stale.append(name)
    if stale:
        raise SystemExit(
            f"The stack plans something else than the recorded {', '.join(stale)}. Run "
            "backend/tests/data/refresh_plans.py and look at what the rules say about it."
        )


if __name__ == "__main__":
    main("--check" in sys.argv)
