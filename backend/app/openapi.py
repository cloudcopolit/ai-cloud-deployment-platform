"""Print the API's OpenAPI document: `python -m app.openapi`. With `--outline`: only the routes and
the fields of every answer and body, which the Go programs are tested against. With `--ops`: the
document of the operations console's API.
scripts/dev/api-types.sh writes both, and CI fails when they are stale."""

from __future__ import annotations

import importlib
import json
import sys
from typing import Any



def outline(document: dict[str, Any]) -> dict[str, Any]:
    routes = [
        f"{method.upper()} {path}"
        for path, operations in document["paths"].items()
        for method in operations
    ]
    schemas = {
        # true: the field can be null
        name: {
            field: any(option.get("type") == "null" for option in shape.get("anyOf", []))
            for field, shape in sorted(schema["properties"].items())
        }
        for name, schema in document["components"]["schemas"].items()
        if "properties" in schema
    }
    return {"routes": sorted(routes), "schemas": schemas}


if __name__ == "__main__":
    # two processes in production; each of these brings its own settings
    module = "app.ops.main" if "--ops" in sys.argv else "app.main"
    found = importlib.import_module(module).app.openapi()
    print(
        json.dumps(outline(found) if "--outline" in sys.argv else found, indent=1, sort_keys=True)
    )
