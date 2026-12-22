#!/bin/sh
# Regenerate what is derived from the backend: the frontend's API types, the outline of the API the
# Go programs are tested against, and the reference pages in project_context/generated.
# With --check: fail when any of them is stale.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
PY_BACKEND=${PY_BACKEND:-python3}
TYPES="$ROOT/frontend/src/lib/api/openapi.d.ts"
OUTLINE="$ROOT/go/internal/api/testdata/outline.json"
fresh=$(mktemp -d)
trap 'rm -rf "$fresh"' EXIT

# Placeholders: reading the application's structure needs settings, not services.
backend() {
    (
        cd "$ROOT/backend"
        PYTHONPATH=".:../ai/src" DATABASE_URL="postgresql+psycopg://x:x@localhost/x" \
            JWT_SECRET_KEY="openapi-export-only-openapi-export-only-openapi" \
            GITHUB_CLIENT_ID=x GITHUB_CLIENT_SECRET=x "$PY_BACKEND" "$@"
    )
}

backend -m app.reference_docs "$ROOT/project_context/generated" "$@"
backend -m app.openapi >"$fresh/openapi.json"
backend -m app.openapi --outline >"$fresh/outline.json"
(cd "$ROOT/frontend" && pnpm exec openapi-typescript "$fresh/openapi.json" -o "$fresh/openapi.d.ts" >/dev/null)

if [ "${1:-}" = "--check" ]; then
    if ! diff -q "$fresh/openapi.d.ts" "$TYPES" || ! diff -q "$fresh/outline.json" "$OUTLINE"; then
        echo "The API types are stale: run scripts/dev/api-types.sh and commit the result." >&2
        exit 1
    fi
else
    cp "$fresh/openapi.d.ts" "$TYPES"
    cp "$fresh/outline.json" "$OUTLINE"
fi
