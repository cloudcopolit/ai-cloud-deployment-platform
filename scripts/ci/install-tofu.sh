#!/bin/sh
# The OpenTofu release that the deploy runner uses (ADR-026), checked against its SHA-256.
set -eu
version=1.10.9
sha256=40c9743977873a6d0ca4f273914588a20fb923c015deb6c4fe36f65575ee2b1c
archive=$RUNNER_TEMP/tofu.tgz

curl -fsSL -o "$archive" "https://github.com/opentofu/opentofu/releases/download/v$version/tofu_${version}_linux_amd64.tar.gz"
echo "$sha256  $archive" | sha256sum -c -
mkdir -p "$RUNNER_TEMP/bin"
tar -xzf "$archive" -C "$RUNNER_TEMP/bin" tofu
echo "$RUNNER_TEMP/bin" >> "$GITHUB_PATH"
