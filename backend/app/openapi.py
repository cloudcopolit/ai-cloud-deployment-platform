"""Print the API's OpenAPI document: `python -m app.openapi`.
scripts/dev/api-types.sh turns it into the frontend's types, and CI fails when they are stale."""

from __future__ import annotations

import json

from app.main import app


def document() -> str:
    return json.dumps(app.openapi(), indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    print(document(), end="")
