#!/bin/sh
# Build the programs for other people's machines into go/dist, with one file of checksums.
# The same source and version give the same bytes.
#
#   scripts/build-cli.sh 0.1.0
#   CLOUDPILOT_API_URL=https://… scripts/build-cli.sh 0.1.0     address the program knows by itself
set -eu
VERSION=${1:?Name the version, for example 0.1.0}
API=${CLOUDPILOT_API_URL:-}
cd "$(dirname "$0")/../go"
rm -rf dist
mkdir dist

build() { # system, processor
    name="cloudpilot_${VERSION}_$1_$2"
    suffix=""
    [ "$1" = windows ] && suffix=.exe
    CGO_ENABLED=0 GOOS=$1 GOARCH=$2 go build -trimpath -buildvcs=false \
        -ldflags "-s -w -buildid= -X main.version=$VERSION -X main.defaultAPI=$API" \
        -o "dist/$name/cloudpilot$suffix" ./cmd/cloudpilot
    tar --sort=name --mtime='1970-01-01 00:00:00Z' --owner=0 --group=0 --numeric-owner \
        -C "dist/$name" -cf - "cloudpilot$suffix" | gzip -n >"dist/$name.tar.gz"
    rm -r "dist/$name"
}

for system in linux darwin windows; do
    for processor in amd64 arm64; do
        build $system $processor
    done
done
cd dist
sha256sum ./*.tar.gz | sed 's# \./# #' >checksums.txt
cat checksums.txt
