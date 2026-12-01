#!/bin/sh
# Render the manifests, point every image at <registry>/<name>:<tag>, apply, and wait for rollouts.
# Fails if any rollout fails; the caller (Jenkinsfile) then runs rollback.sh.
# Usage: scripts/deploy.sh <tag> <registry-as-seen-by-the-cluster>
set -eu
TAG="${1:?tag required}"
REGISTRY="${2:?registry required}"
NS=idea-validator
OUT="$(mktemp)"
trap 'rm -f "$OUT"' EXIT

. "$(dirname "$0")/images.sh"
{
  kubectl kustomize --load-restrictor LoadRestrictionsNone k8s
  if has_stubs; then echo "---"; kubectl kustomize k8s/stubs; fi
} | sed -e "s#image: idea-validator/\([a-z0-9-]*\):dev#image: $REGISTRY/\1:$TAG#" > "$OUT"
if grep -q "image: idea-validator/" "$OUT"; then
  echo "unreplaced image placeholder" >&2; exit 1
fi
cp "$OUT" .release.yaml  # mark_good.sh stores it once the smoke test has passed
kubectl apply -f "$OUT"

failed=""
for d in $(kubectl -n "$NS" get deploy -o jsonpath='{.items[*].metadata.name}'); do
  if ! kubectl -n "$NS" rollout status "deploy/$d" --timeout=180s; then
    failed="$failed $d"
  fi
done
if [ -n "$failed" ]; then
  echo "rollout failed for:$failed" >&2
  exit 1
fi
echo "deployed $TAG"
