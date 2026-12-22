#!/bin/sh
# Inner loop: checks only what changed, without Docker, in seconds.
#
#   scripts/dev/quick-check.sh              files changed since the last commit
#   scripts/dev/quick-check.sh origin/dev   files changed since a base
#
# Python tools come from $PY_BACKEND / $PY_AI (default: the active python). The backend tests
# need TEST_DATABASE_URL (a database whose name ends in _test).
# The full gate is scripts/dev/gate.sh; CI and scripts/check.sh stay the reference.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
BASE=${1:-HEAD}
PY_BACKEND=${PY_BACKEND:-python3}
PY_AI=${PY_AI:-$PY_BACKEND}

changed=$( (git diff --name-only --diff-filter=ACMR "$BASE"; git ls-files --others --exclude-standard) | sort -u)
pick() { echo "$changed" | grep -E "$1" || true; }

py=$(pick '^(backend|ai)/.*\.py$')
if [ -n "$py" ]; then
    echo "==> ruff"
    # shellcheck disable=SC2086
    "$PY_BACKEND" -m ruff check --fix $py
    # shellcheck disable=SC2086
    "$PY_BACKEND" -m ruff format $py
fi
if [ -n "$(pick '^ai/src/')" ]; then
    echo "==> mypy (ai)"; (cd ai && "$PY_AI" -m mypy .)
fi
if [ -n "$(pick '^backend/app/')" ]; then
    echo "==> mypy (backend)"; (cd backend && "$PY_BACKEND" -m mypy)
fi
ai_tests=$(pick '^ai/tests/test_.*\.py$' | sed 's#^ai/##')
if [ -n "$ai_tests" ]; then
    echo "==> pytest (changed ai tests)"
    # shellcheck disable=SC2086
    (cd ai && "$PY_AI" -m pytest -x -q -p no:cacheprovider $ai_tests)
fi
backend_tests=$(pick '^backend/tests/test_.*\.py$' | sed 's#^backend/##')
if [ -n "$backend_tests" ]; then
    echo "==> pytest (changed backend tests)"
    # shellcheck disable=SC2086
    (cd backend && "$PY_BACKEND" -m pytest -x -q -p no:cacheprovider $backend_tests)
fi
fe=$(pick '^frontend/(src|e2e)/.*\.(ts|tsx)$' | sed 's#^frontend/##')
if [ -n "$fe" ]; then
    echo "==> eslint, tsc, related unit tests"
    # shellcheck disable=SC2086
    (cd frontend && pnpm exec eslint $fe && pnpm exec tsc --noEmit && pnpm exec vitest related --run --passWithNoTests $fe)
fi
echo "==> quick check passed"
