#!/bin/sh
# Batch gate without Docker: every suite once, then one PASS/FAIL table.
# GitHub-only jobs (E2E stack, image builds, dockerfile bench, scanners) run on the pull request.
# Same variables as quick-check.sh.
set -u
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
PY_BACKEND=${PY_BACKEND:-python3}
PY_AI=${PY_AI:-$PY_BACKEND}
LOGS=$(mktemp -d)
failed=0
table=""

run() {
    name=$1; shift
    if sh -c "$*" >"$LOGS/$name.log" 2>&1; then
        table="$table\n  PASS  $name"
    else
        failed=1
        table="$table\n  FAIL  $name   ($LOGS/$name.log)"
        tail -n 25 "$LOGS/$name.log"
    fi
}

run ruff-check      "$PY_BACKEND -m ruff check backend ai"
run ruff-format     "$PY_BACKEND -m ruff format --check backend ai"
run mypy-backend    "cd backend && $PY_BACKEND -m mypy"
run mypy-ai         "cd ai && $PY_AI -m mypy ."
run pytest-backend  "cd backend && $PY_BACKEND -m pytest -q -p no:cacheprovider --cov"
run pytest-ai       "cd ai && $PY_AI -m pytest -q -p no:cacheprovider -m 'not live_llm' --cov"
run api-types       "scripts/dev/api-types.sh --check"
run edge-function   "node --test infrastructure/opentofu/modules/edge/request.test.mjs"
run go              "cd go && test -z \"\$(gofmt -l .)\" && go vet ./... && go test ./..."
run frontend-lint   "cd frontend && pnpm lint"
run frontend-types  "cd frontend && pnpm typecheck"
run frontend-tests  "cd frontend && pnpm test"
run frontend-build  "cd frontend && pnpm build"
run audit-frontend  "cd frontend && pnpm audit --audit-level high"
run audit-backend   "$PY_BACKEND -m pip_audit -r backend/requirements.txt --no-deps --disable-pip"

printf "\nBatch gate$table\n"
exit $failed
