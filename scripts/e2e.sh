#!/bin/sh
# End-to-end suite: builds and starts an isolated stack (fake GitHub and GitLab, throwaway database,
# ports 3100/8100), runs Playwright against it, and always tears it down.
#
#   scripts/e2e.sh            run every spec
#   scripts/e2e.sh --keep     leave the stack running afterwards (for debugging)
#   scripts/e2e.sh -g blocked any extra arguments go to `playwright test`
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

KEEP=false
if [ "${1:-}" = "--keep" ]; then
    KEEP=true
    shift
fi

E2E="docker compose -p cloudpilot-e2e --profile ops -f docker-compose.yml -f docker-compose.e2e.yml --env-file .env.example"

cleanup() {
    if [ "$KEEP" = false ]; then
        echo "==> tearing down the e2e stack"
        $E2E down --volumes --remove-orphans >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

echo "==> starting the e2e stack (fake GitHub and GitLab, isolated database)"
$E2E build backend
# throwaway keys: the runner signs orders for the server journey with them
eval "$($E2E run --rm --no-deps --entrypoint python backend -m app.servers.signing | sed 's/^/export /')"
# and this one seals the addresses of channels
CHANNEL_KEY=$(openssl rand -base64 32)
export CHANNEL_KEY
$E2E up -d --build --wait db fake-github fake-gitlab backend worker deploy-runner frontend ops
# the first staff are added on the server
for person in mona hubot; do $E2E exec -T ops-api python -m app.ops.staff add $person SUPERADMIN; done

if command -v go >/dev/null; then
    echo "==> the cloudpilot command against the same API"
    (cd go && go build -o "${TMPDIR:-/tmp}/" ./cmd/cloudpilot ./cmd/cloudpilot-agent)
    sh e2e/cli.sh "${TMPDIR:-/tmp}/cloudpilot" http://localhost:8100
    # the journey on a server changes this machine (/opt/cloudpilot): only where that is meant
    if [ "${CI:-}" = true ] && sudo -n true 2>/dev/null; then
        export E2E_AGENT="${TMPDIR:-/tmp}/cloudpilot-agent"
    fi
fi

echo "==> running Playwright"
cd frontend
E2E_BASE_URL=http://localhost:3100 E2E_API_URL=http://localhost:8100 \
    E2E_OPS_URL=http://localhost:3210 pnpm exec playwright test "$@"
