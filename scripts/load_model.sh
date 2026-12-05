#!/bin/sh
# One-time step before the first deploy: put the fine-tuned scorer (release asset, never in git)
# on the k3d node at /models, where the model-server pod mounts it read-only.
# Usage: scripts/load_model.sh [path-to-gguf]   (downloads the release asset when no path is given)
set -eu
NODE="${K3D_NODE:-k3d-idea-validator-server-0}"
GGUF="${1:-}"
if [ -z "$GGUF" ]; then
  GGUF="$(mktemp -d)/scorer-q8_0.gguf"
  gh release download m10-scorer-v1 -p scorer-q8_0.gguf -O "$GGUF"
fi
if docker exec "$NODE" sh -c 'test -s /models/scorer-q8_0.gguf'; then
  echo "model already on $NODE"; exit 0
fi
docker exec "$NODE" mkdir -p /models
docker cp "$GGUF" "$NODE:/models/scorer-q8_0.gguf"
docker exec "$NODE" sh -c 'chmod 755 /models && chmod 644 /models/scorer-q8_0.gguf && ls -l /models'
