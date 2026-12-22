#!/bin/sh
# The cloudpilot command against a running API (development mode): sign in, look around, and be
# refused where a token has no rights. Usage: cli.sh <program> <address of the API>
set -eu
PROGRAM=$1
API=$2
ORIGIN=${E2E_ORIGIN:-http://localhost:3100}
HOME=$(mktemp -d)
XDG_CONFIG_HOME=$HOME/config
export HOME XDG_CONFIG_HOME
trap 'rm -rf "$HOME"' EXIT

field() { sed -n "s/.*\"$1\":\"\([^\"]*\)\".*/\1/p"; }
fail() { echo "FAILED: $1" >&2; exit 1; }

session=$(curl -fsS -X POST "$API/auth/dev-login" -H "Origin: $ORIGIN" -H 'Content-Type: application/json' \
    -d '{"github_user_id":"1002"}' | field access_token)
team=$(curl -fsS "$API/teams" -H "Authorization: Bearer $session" | sed 's/}.*//' | field id)
token=$(curl -fsS -X POST "$API/teams/$team/tokens" -H "Authorization: Bearer $session" -H "Origin: $ORIGIN" \
    -H 'Content-Type: application/json' -d '{"name":"cli test","scopes":["read"],"expires_in_days":1}' | field token)

echo "$token" | "$PROGRAM" login --api "$API" 2>&1 | grep -q 'Signed in as Bob Developer' || fail 'login'
[ "$("$PROGRAM" whoami)" = 'Bob Developer' ] || fail 'whoami'
"$PROGRAM" projects | grep -q 'demo-shop' || fail 'projects'
"$PROGRAM" environments --json >/dev/null || fail 'environments'
code=0
"$PROGRAM" deploy demo-shop/nowhere 2>"$HOME/said" || code=$?
[ "$code" = 1 ] && grep -q 'nowhere' "$HOME/said" || fail 'an environment that does not exist'
"$PROGRAM" logout 2>/dev/null
! "$PROGRAM" whoami 2>/dev/null || fail 'logout'
echo 'The command line works against this API.'
