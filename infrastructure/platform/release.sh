#!/bin/sh
# Finish a release after `tofu apply`: prepare the database once, then wait until every service runs
# the new version. The new tasks are already there and wait for the database (app.db.wait).
#
#   release.sh release.json      # the output "release" of this stack: tofu output -json release
set -eu

release=$1
POLL_S=${POLL_S:-15}
LONGEST_S=${LONGEST_S:-1800}
get() { jq -r "$1" "$release"; }
cluster=$(get .cluster)

echo "Preparing the database..."
network=$(jq -c '{awsvpcConfiguration: {subnets, securityGroups: .security_groups, assignPublicIp: "DISABLED"}}' "$release")
task=$(aws ecs run-task --cluster "$cluster" --task-definition "$(get .task)" --launch-type FARGATE \
  --network-configuration "$network" --started-by release --query 'tasks[0].taskArn' --output text)
if [ -z "$task" ] || [ "$task" = None ]; then
  echo "::error::AWS did not start the release task."
  exit 1
fi

waited=0
while :; do
  state=$(aws ecs describe-tasks --cluster "$cluster" --tasks "$task" \
    --query 'tasks[0].[lastStatus, containers[0].exitCode]' --output text | tr '\t' ' ')
  case $state in
    "STOPPED 0") break ;;
    STOPPED*)
      echo "::error::The release task failed; its output is in the log group $(get .log_group). The old version still answers."
      exit 1 ;;
  esac
  if [ "$waited" -ge "$LONGEST_S" ]; then
    echo "::error::The release task has not ended in $LONGEST_S seconds."
    exit 1
  fi
  sleep "$POLL_S"
  waited=$((waited + POLL_S))
done
echo "The database is ready."

# ECS puts the old version back when the new one never becomes healthy, and then calls the service
# stable. So look for the task definition of this release, not for stability.
for service in $(get '.services | keys[]'); do
  wanted=$(get ".services[\"$service\"]")
  while :; do
    now=$(aws ecs describe-services --cluster "$cluster" --services "$service" \
      --query "services[0].deployments[?status=='PRIMARY'] | [0].[taskDefinition, rolloutState]" --output text | tr '\t' ' ')
    case $now in
      "$wanted COMPLETED") echo "$service runs the new version."; break ;;
      "$wanted FAILED" | *COMPLETED)
        echo "::error::$service did not become healthy and runs the version before."
        exit 1 ;;
    esac
    # a runner that works on a customer's deployment is left to finish
    if [ "$service" = runner ] && [ "${now%% *}" = "$wanted" ]; then
      echo "runner: new ones take over as the old ones finish."
      break
    fi
    if [ "$waited" -ge "$LONGEST_S" ]; then
      echo "::error::$service is not ready after $LONGEST_S seconds."
      exit 1
    fi
    sleep "$POLL_S"
    waited=$((waited + POLL_S))
  done
done
