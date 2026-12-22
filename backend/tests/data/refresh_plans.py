"""Turns the stack's own offline tests into plan files for the policy and runner tests:

    cd infrastructure/opentofu/stacks/web-app
    tofu init -backend=false && tofu test -verbose -json > /tmp/plans.jsonl
    python backend/tests/data/refresh_plans.py /tmp/plans.jsonl

The tests then check the resources the stack really plans, not a hand-written imitation. Mocked
providers leave ``tags_all`` empty; it is filled with what the provider's default tags give.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

RUNS = {
    "smallest_public_app_without_a_database": "public_no_database",
    "postgres_with_every_production_choice": "private_postgres",
    "mysql": "public_mysql",
    "a_site_on_its_own_needs_no_network": "site_only",
    "site_api_worker_and_cache": "site_api_worker",
}
HERE = Path(__file__).with_name("plans")


def _without_mocked_values(value: Any) -> Any:
    """Mocked providers fill unknown strings with 15 random characters, which read like secrets."""
    if isinstance(value, dict):
        return {key: _without_mocked_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_mocked_values(item) for item in value]
    mocked = isinstance(value, str) and re.fullmatch(r"(?=.*\d)(?=.*[A-Z])[A-Za-z0-9]{15}", value)
    return "mocked-value" if mocked else value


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


def main(source: str) -> None:
    for line in Path(source).read_text(encoding="utf-8").splitlines():
        message = json.loads(line)
        name = RUNS.get(message.get("@testrun", ""))
        if message.get("type") == "test_plan" and name:
            text = json.dumps(trimmed(message["test_plan"]), indent=1, sort_keys=True)
            (HERE / f"{name}.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
