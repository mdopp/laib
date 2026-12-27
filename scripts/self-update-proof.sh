#!/usr/bin/env bash
# self-update-proof.sh <tag> (#1268): runs scripts/self-update.sh against a
# published release as a box would, with the real podman and cosign, up to
# the checked signature: nothing is installed. Exit 0 only when it says
# „verified“. The laib it stands beside is a stub of version v0.0.1.
set -euo pipefail
tag="${1:?usage: self-update-proof.sh <tag>}"
box="$(mktemp -d)"; trap 'rm -rf "$box"' EXIT
mkdir "$box/bin" "$box/home"
printf '#!/bin/sh\necho \047{"version": "v0.0.1"}\047\n' >"$box/bin/laib"; chmod +x "$box/bin/laib"
echo '{"state": "bereit", "red": 0, "version": "v0.0.1"}' >"$box/ready.json"
LAIB_HOME="$box/home" LAIB_BIN_DIR="$box/bin" LAIB_READY_URL="file://$box/ready.json" LAIB_UPDATE="$tag" LAIB_SELF_UPDATE_STOP=signature \
  bash "$(dirname "$0")/self-update.sh"
[ "$(jq -r .result "$box/home/self-update.json")" = verified ]
