#!/bin/sh
# Called after the smoke test passed: remember this exact release in the cluster as the one to return to.
# The rendered manifests hold no secrets (those are separate Secret objects).
set -eu
NS=idea-validator
kubectl -n "$NS" create configmap last-good-release --from-file=release.yaml=.release.yaml \
  --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f -
