#!/bin/sh
# Connects this machine to a CloudPilot under test, as the install command would, but without
# touching its systemd: the service is a process that ends with this script.
# Needs root and Docker. Usage: agent.sh <cloudpilot-agent> <address of the API> <one-time key>
set -eu
AGENT=$1 API=$2 KEY=$3
folder=$(mktemp -d)
trap 'rm -rf "$folder" /etc/cloudpilot/agent.json /etc/systemd/system/cloudpilot-agent.service' EXIT
mkdir -p "$folder/bin"
printf '#!/bin/sh\nexit 0\n' >"$folder/bin/systemctl"
chmod +x "$folder/bin/systemctl"
printf %s "$KEY" | PATH="$folder/bin:$PATH" "$AGENT" join --api "$API"
"$AGENT" run
