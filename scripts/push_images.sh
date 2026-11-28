#!/bin/sh
# Usage: scripts/push_images.sh <tag> <registry>
set -eu
TAG="${1:?tag required}"
REGISTRY="${2:?registry required}"
. "$(dirname "$0")/images.sh"
for name in $IMAGES; do
  docker push "$REGISTRY/$name:$TAG"
done
