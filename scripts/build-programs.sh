#!/bin/sh
# Build the programs for other people's machines into go/dist, with one list of their fingerprints.
# The same source, version and key give the same bytes. The release workflow signs the list; the
# installer and `cloudpilot-agent update` read it (go/internal/release).
#
#   scripts/build-programs.sh 0.1.0
#   CLOUDPILOT_API_URL=https://… scripts/build-programs.sh 0.1.0     address the program knows by itself
#   PROGRAMS_PUBLIC_KEY=… scripts/build-programs.sh 0.1.0            key the agent expects its next version to be signed with
set -eu
VERSION=${1:?Name the version, for example 0.1.0}
API=${CLOUDPILOT_API_URL:-}
cd "$(dirname "$0")/../go"
rm -rf dist
mkdir dist

build() { # program, system, processor, name of the archive
    suffix=""
    [ "$2" = windows ] && suffix=.exe
    CGO_ENABLED=0 GOOS=$2 GOARCH=$3 go build -trimpath -buildvcs=false \
        -ldflags "-s -w -buildid= -X main.version=$VERSION $LINKED" \
        -o "dist/$4/$1$suffix" "./cmd/$1"
    tar --sort=name --mtime='1970-01-01 00:00:00Z' --owner=0 --group=0 --numeric-owner \
        -C "dist/$4" -cf - "$1$suffix" | gzip -n >"dist/$4.tar.gz"
    rm -r "dist/$4"
}

LINKED="-X main.defaultAPI=$API"
for system in linux darwin windows; do
    for processor in amd64 arm64; do
        build cloudpilot $system $processor "cloudpilot_${VERSION}_${system}_$processor"
    done
done
# the agent: no version in the name, because the install script asks for the same name every time
LINKED="-X main.releaseKey=${PROGRAMS_PUBLIC_KEY:-}"
for processor in amd64 arm64; do
    build cloudpilot-agent linux $processor "cloudpilot-agent_linux_$processor"
done
cd dist
{
    echo "# CloudPilot programs $VERSION"
    sha256sum ./*.tar.gz | sed 's# \./# #'
} >checksums.txt
cat checksums.txt
