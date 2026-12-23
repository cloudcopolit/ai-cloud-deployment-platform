#!/bin/sh
# release.sh against a stand-in for the AWS command line.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bin"
cat > "$work/bin/aws" <<'FAKE'
#!/bin/sh
# answers in turn with the lines of $ANSWERS/<command>; the last one stays
command=$2
echo "$*" >> "$ANSWERS/asked"
file="$ANSWERS/$command"
head -n 1 "$file" | sed 's/|/\t/'
if [ "$(wc -l < "$file")" -gt 1 ]; then sed -i 1d "$file"; fi
FAKE
chmod +x "$work/bin/aws"
cat > "$work/release.json" <<'JSON'
{"cluster": "c", "services": {"api": "api:2", "runner": "runner:2"}, "task": "release:2",
 "subnets": ["s1"], "security_groups": ["g1"], "log_group": "/log"}
JSON

# name, expected exit code, expected words, then the answers of run-task, describe-tasks and describe-services
check() {
  name=$1 code=$2 words=$3
  ANSWERS=$(mktemp -d "$work/case.XXXX")
  export ANSWERS
  printf '%s\n' "$4" > "$ANSWERS/run-task"
  printf '%b\n' "$5" > "$ANSWERS/describe-tasks"
  printf '%b\n' "$6" > "$ANSWERS/describe-services"
  got=0
  output=$(PATH="$work/bin:$PATH" POLL_S=1 LONGEST_S=3 sh "$here/release.sh" "$work/release.json" 2>&1) || got=$?
  if [ "$got" != "$code" ] || ! printf '%s' "$output" | grep -q "$words"; then
    echo "FAILED: $name (exit $got)"; echo "$output"; exit 1
  fi
  echo "ok: $name"
}

check "a good release" 0 "api runs the new version" t1 'RUNNING|None\nSTOPPED|0' \
  'api:2|IN_PROGRESS\napi:2|COMPLETED\nrunner:2|IN_PROGRESS'
check "the database could not be prepared" 1 "The old version still answers" t1 'STOPPED|10' 'api:2|COMPLETED'
check "no task was started" 1 "did not start" None 'STOPPED|0' 'api:2|COMPLETED'
check "ECS put the old version back" 1 "runs the version before" t1 'STOPPED|0' 'api:2|IN_PROGRESS\napi:1|COMPLETED'
check "it takes too long" 1 "not ready after" t1 'STOPPED|0' 'api:2|IN_PROGRESS'
grep -q 'assignPublicIp":"DISABLED"' "$ANSWERS/asked"
