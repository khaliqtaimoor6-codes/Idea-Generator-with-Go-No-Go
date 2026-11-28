#!/bin/sh
# Build every image, tagged by commit SHA (never only "latest").
# Usage: scripts/build_images.sh <tag> <registry>      e.g. scripts/build_images.sh 1a2b3c4 localhost:5000
set -eu
TAG="${1:?tag (commit SHA) required}"
REGISTRY="${2:?registry required}"
. "$(dirname "$0")/images.sh"
for name in $IMAGES; do
  # shellcheck disable=SC2046  # split "dockerfile context" into $1 and $2 on purpose
  set -- $(build_args "$name")
  echo "==> building $REGISTRY/$name:$TAG"
  docker build -f "$1" -t "$REGISTRY/$name:$TAG" "$2"
done
